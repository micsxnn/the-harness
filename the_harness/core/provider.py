"""OpenAI-compatible chat client with streaming and tool calls, using only stdlib."""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

from .errors import Cancelled


class ProviderError(Exception):
    pass


class ContextLimitError(ProviderError):
    """The provider refused the request because it is too large for its context window."""


# Phrases providers use when a request is too long; matched case-insensitively.
CONTEXT_LIMIT_MARKERS = (
    "context length",
    "context_length",
    "context window",
    "maximum context",
    "too many tokens",
    "prompt is too long",
    "request too large",
    "reduce the length",
)


# Statuses that usually mean "try again later": rate limits and provider overload.
RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_RETRY_WAIT = 30.0


@dataclass
class Turn:
    content: str = ""
    reasoning: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    finish_reason: str = ""
    usage: dict[str, Any] = field(default_factory=dict)


def _text_of(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text") or item.get("content") or ""))
        return "".join(parts)
    return str(value)


class OpenAICompatibleProvider:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        extra_headers: dict[str, str] | None = None,
        timeout: int = 300,
        retries: int = 3,
        retry_delay: float = 1.0,
    ):
        self.base_url = (base_url or "").strip().rstrip("/")
        self.api_key = (api_key or "").strip()
        self.model = model
        self.extra_headers = extra_headers or {}
        self.timeout = timeout
        self.retries = retries
        self.retry_delay = retry_delay

    @property
    def endpoint(self) -> str:
        if not self.base_url:
            raise ProviderError("base URL do provedor está vazia")
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        if self.base_url.endswith("/v1"):
            return self.base_url + "/chat/completions"
        return self.base_url + "/v1/chat/completions"

    def list_models(self) -> list[str]:
        base = self.base_url
        url = base + "/models" if base.endswith("/v1") else base + "/v1/models"
        request = urllib.request.Request(url, headers=self._headers(json_body=False))
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            raise ProviderError(self._http_error(exc)) from exc
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise ProviderError(f"falha ao listar modelos: {exc}") from exc
        items = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            raise ProviderError("resposta inesperada ao listar modelos")
        result = []
        for item in items:
            if isinstance(item, dict) and item.get("id"):
                result.append(str(item["id"]))
        return sorted(result)

    def _headers(self, json_body: bool = True) -> dict[str, str]:
        headers = {
            "Accept": "text/event-stream, application/json",
            "User-Agent": "TheHarness/0.1",
        }
        if json_body:
            headers["Content-Type"] = "application/json"
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        headers.update({str(k): str(v) for k, v in self.extra_headers.items()})
        return headers

    @staticmethod
    def _http_error(exc: urllib.error.HTTPError) -> str:
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:
            body = ""
        body = body.strip().replace("\n", " ")[:600]
        hint = ""
        if exc.code == 401:
            hint = " — confira a API key nas configurações"
        elif exc.code == 404:
            hint = " — confira a base URL e o nome do modelo"
        elif exc.code == 429:
            hint = " — limite de requisições do provedor"
        return f"HTTP {exc.code} do provedor{hint}. {body}".strip()

    def _open(self, request: urllib.request.Request, cancel=None):
        """Open the connection, retrying transient HTTP errors with exponential backoff.

        Only the request is retried, before any streamed content is consumed, so a
        retry can never duplicate part of an answer.
        """
        for attempt in range(self.retries + 1):
            try:
                return urllib.request.urlopen(request, timeout=self.timeout)
            except urllib.error.HTTPError as exc:
                if exc.code not in RETRY_STATUSES or attempt == self.retries:
                    raise
                wait = self._retry_after(exc) or self.retry_delay * (2**attempt)
                exc.close()
            if cancel is not None:
                if cancel.wait(wait):
                    raise Cancelled()
            else:
                time.sleep(wait)
        raise AssertionError("unreachable")

    @staticmethod
    def _retry_after(exc: urllib.error.HTTPError) -> float | None:
        value = exc.headers.get("Retry-After") if exc.headers else None
        try:
            return min(float(value), MAX_RETRY_WAIT) if value else None
        except ValueError:
            return None

    @staticmethod
    def _wire_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        allowed = {"role", "content", "tool_calls", "tool_call_id", "name"}
        wire = []
        for message in messages:
            clean = {key: value for key, value in message.items() if key in allowed}
            if clean.get("content") is None:
                clean["content"] = ""
            if clean.get("role") == "tool" and not clean.get("tool_call_id"):
                continue
            wire.append(clean)
        return wire

    def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        on_text: Callable[[str], None] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
        cancel=None,
    ) -> Turn:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": self._wire_messages(messages),
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint, data=data, headers=self._headers(), method="POST"
        )

        turn = Turn()
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_acc: dict[int, dict[str, str]] = {}

        try:
            with self._open(request, cancel) as response:
                content_type = (response.headers.get("content-type") or "").lower()
                if "application/json" in content_type and "event-stream" not in content_type:
                    self._consume_json(
                        json.loads(response.read().decode("utf-8", "replace")),
                        turn,
                        content_parts,
                        reasoning_parts,
                        tool_acc,
                    )
                else:
                    for raw_line in response:
                        if cancel is not None and cancel.is_set():
                            raise Cancelled()
                        line = raw_line.decode("utf-8", "replace").strip()
                        if not line or line.startswith(":"):
                            continue
                        if not line.startswith("data:"):
                            continue
                        chunk = line[5:].strip()
                        if chunk == "[DONE]":
                            break
                        try:
                            obj = json.loads(chunk)
                        except json.JSONDecodeError:
                            continue
                        self._consume_chunk(obj, turn, content_parts, reasoning_parts, tool_acc,
                                            on_text, on_reasoning)
        except Cancelled:
            raise
        except urllib.error.HTTPError as exc:
            message = self._http_error(exc)
            if exc.code in (400, 413) and any(m in message.lower() for m in CONTEXT_LIMIT_MARKERS):
                raise ContextLimitError(message) from exc
            raise ProviderError(message) from exc
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
            detail = getattr(exc, "reason", None) or exc
            raise ProviderError(f"falha de conexão com o provedor: {detail}") from exc
        except json.JSONDecodeError as exc:
            raise ProviderError(f"resposta inválida do provedor: {exc}") from exc

        if cancel is not None and cancel.is_set():
            raise Cancelled()

        turn.content = "".join(content_parts)
        turn.reasoning = "".join(reasoning_parts)
        turn.tool_calls = self._finish_tool_calls(tool_acc)
        if not turn.content and not turn.tool_calls and not turn.finish_reason:
            turn.finish_reason = "empty"
        return turn

    # ------------------------------------------------------------ parsing
    def _consume_json(
        self,
        payload: dict[str, Any],
        turn: Turn,
        content_parts: list[str],
        reasoning_parts: list[str],
        tool_acc: dict[int, dict[str, str]],
    ) -> None:
        if isinstance(payload.get("error"), dict):
            message = payload["error"].get("message") or json.dumps(payload["error"])
            raise ProviderError(str(message)[:800])
        choices = payload.get("choices") or []
        if not choices:
            raise ProviderError("o provedor respondeu sem choices")
        choice = choices[0]
        message = choice.get("message") or {}
        content_parts.append(_text_of(message.get("content")))
        reasoning_parts.append(_text_of(message.get("reasoning") or message.get("reasoning_content")))
        turn.finish_reason = str(choice.get("finish_reason") or "")
        turn.usage = payload.get("usage") or {}
        for index, call in enumerate(message.get("tool_calls") or []):
            function = call.get("function") or {}
            tool_acc[index] = {
                "id": str(call.get("id") or f"call_{index}"),
                "name": str(function.get("name") or ""),
                "arguments": str(function.get("arguments") or ""),
            }

    def _consume_chunk(
        self,
        payload: dict[str, Any],
        turn: Turn,
        content_parts: list[str],
        reasoning_parts: list[str],
        tool_acc: dict[int, dict[str, str]],
        on_text: Callable[[str], None] | None,
        on_reasoning: Callable[[str], None] | None,
    ) -> None:
        if isinstance(payload.get("error"), dict):
            message = payload["error"].get("message") or json.dumps(payload["error"])
            raise ProviderError(str(message)[:800])
        usage = payload.get("usage")
        if isinstance(usage, dict) and usage:
            turn.usage.update(usage)
        choices = payload.get("choices") or []
        if not choices:
            return
        choice = choices[0]
        delta = choice.get("delta") or choice.get("message") or {}
        text = _text_of(delta.get("content"))
        if text:
            content_parts.append(text)
            if on_text:
                on_text(text)
        reasoning = _text_of(delta.get("reasoning") or delta.get("reasoning_content"))
        if reasoning:
            reasoning_parts.append(reasoning)
            if on_reasoning:
                on_reasoning(reasoning)
        for entry in delta.get("tool_calls") or []:
            index = int(entry.get("index") or 0)
            acc = tool_acc.setdefault(index, {"id": "", "name": "", "arguments": ""})
            if entry.get("id"):
                acc["id"] = str(entry["id"])
            function = entry.get("function") or {}
            if function.get("name"):
                acc["name"] += str(function["name"])
            if function.get("arguments"):
                acc["arguments"] += str(function["arguments"])
        if choice.get("finish_reason"):
            turn.finish_reason = str(choice["finish_reason"])

    @staticmethod
    def _finish_tool_calls(tool_acc: dict[int, dict[str, str]]) -> list[dict[str, Any]]:
        calls = []
        for index in sorted(tool_acc):
            acc = tool_acc[index]
            if not acc["name"]:
                continue
            calls.append(
                {
                    "id": acc["id"] or f"call_{index}",
                    "type": "function",
                    "function": {
                        "name": acc["name"],
                        "arguments": acc["arguments"] or "{}",
                    },
                }
            )
        return calls
