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


def http_error_message(exc: urllib.error.HTTPError) -> str:
    """Human-readable message for a failed HTTP call, with a hint when possible."""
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


def _retry_after_of(exc: urllib.error.HTTPError) -> float | None:
    value = exc.headers.get("Retry-After") if exc.headers else None
    try:
        return min(float(value), MAX_RETRY_WAIT) if value else None
    except ValueError:
        return None


def open_with_retry(
    request: urllib.request.Request,
    cancel,
    timeout: int,
    retries: int,
    retry_delay: float,
):
    """Open the connection, retrying transient HTTP errors with exponential backoff.

    Only the request is retried, before any streamed content is consumed, so a
    retry can never duplicate part of an answer.
    """
    for attempt in range(retries + 1):
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY_STATUSES or attempt == retries:
                raise
            wait = _retry_after_of(exc) or retry_delay * (2**attempt)
            exc.close()
        if cancel is not None:
            if cancel.wait(wait):
                raise Cancelled()
        else:
            time.sleep(wait)
    raise AssertionError("unreachable")


def is_context_limit_error(exc_code: int, message: str) -> bool:
    return exc_code in (400, 413) and any(m in message.lower() for m in CONTEXT_LIMIT_MARKERS)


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
        return http_error_message(exc)

    def _open(self, request: urllib.request.Request, cancel=None):
        return open_with_retry(request, cancel, self.timeout, self.retries, self.retry_delay)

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
            if is_context_limit_error(exc.code, message):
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


class AnthropicProvider:
    """Native Anthropic Messages API client, streaming and tools, stdlib only."""

    DEFAULT_BASE = "https://api.anthropic.com"
    VERSION = "2023-06-01"
    # Anthropic requires a max_tokens; 8k is safe across current models.
    MAX_TOKENS = 8192

    # Anthropic stop_reason → OpenAI-style finish reason.
    _STOP_REASONS = {
        "tool_use": "tool_calls",
        "end_turn": "stop",
        "stop_sequence": "stop",
        "max_tokens": "length",
    }

    def __init__(
        self,
        base_url: str = "",
        api_key: str = "",
        model: str = "",
        timeout: int = 300,
        retries: int = 3,
        retry_delay: float = 1.0,
    ):
        self.base_url = (base_url or self.DEFAULT_BASE).strip().rstrip("/") or self.DEFAULT_BASE
        self.api_key = (api_key or "").strip()
        self.model = model
        self.timeout = timeout
        self.retries = retries
        self.retry_delay = retry_delay

    @property
    def endpoint(self) -> str:
        if not self.base_url:
            raise ProviderError("base URL do provedor está vazia")
        if self.base_url.endswith("/messages"):
            return self.base_url
        if self.base_url.endswith("/v1"):
            return self.base_url + "/messages"
        return self.base_url + "/v1/messages"

    def _headers(self, json_body: bool = True) -> dict[str, str]:
        headers = {
            "Accept": "text/event-stream, application/json",
            "User-Agent": "TheHarness/0.1",
            "anthropic-version": self.VERSION,
        }
        if json_body:
            headers["Content-Type"] = "application/json"
        if self.api_key:
            headers["x-api-key"] = self.api_key
        return headers

    def list_models(self) -> list[str]:
        base = self.base_url
        url = base + "/models" if base.endswith("/v1") else base + "/v1/models"
        request = urllib.request.Request(url, headers=self._headers(json_body=False))
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            raise ProviderError(http_error_message(exc)) from exc
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise ProviderError(f"falha ao listar modelos: {exc}") from exc
        items = payload.get("data") if isinstance(payload, dict) else None
        result = []
        for item in items or []:
            if isinstance(item, dict) and item.get("id"):
                result.append(str(item["id"]))
        return sorted(result)

    # ------------------------------------------------------------ translation
    @staticmethod
    def _tool_schema(tool: dict[str, Any]) -> dict[str, Any]:
        function = tool.get("function") or tool
        return {
            "name": str(function.get("name") or ""),
            "description": str(function.get("description") or ""),
            "input_schema": function.get("parameters") or {"type": "object", "properties": {}},
        }

    @staticmethod
    def _merge_roles(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Collapse adjacent messages with the same role into one.

        Anthropic requires roles to alternate, but the wire represents every tool
        result as its own `user` message. Parallel tool calls therefore arrive as
        `user, user` and are rejected with HTTP 400 unless merged. A user prompt
        that follows the results (or a summary after the previous user message)
        merges the same way, with multiple content blocks.
        """
        merged: list[dict[str, Any]] = []
        for message in messages:
            blocks = message.get("content")
            if isinstance(blocks, str):
                blocks = [{"type": "text", "text": blocks}]
            blocks = list(blocks or [])
            if merged and merged[-1]["role"] == message["role"]:
                merged[-1]["content"].extend(blocks)
            else:
                merged.append({"role": message["role"], "content": blocks})
        return merged

    def _payload(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None
    ) -> dict[str, Any]:
        """OpenAI-style wire → Anthropic Messages payload."""
        system_parts: list[str] = []
        out: list[dict[str, Any]] = []
        for message in messages:
            role = str(message.get("role") or "user")
            if role == "system":
                system_parts.append(_text_of(message.get("content")))
            elif role == "tool":
                out.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": str(message.get("tool_call_id") or ""),
                                "content": _text_of(message.get("content")),
                            }
                        ],
                    }
                )
            elif role == "assistant":
                blocks: list[dict[str, Any]] = []
                text = _text_of(message.get("content"))
                if text:
                    blocks.append({"type": "text", "text": text})
                for call in message.get("tool_calls") or []:
                    function = call.get("function") or {}
                    try:
                        call_input = json.loads(str(function.get("arguments") or "{}"))
                    except json.JSONDecodeError:
                        call_input = {}
                    if not isinstance(call_input, dict):
                        call_input = {}
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": str(call.get("id") or ""),
                            "name": str(function.get("name") or ""),
                            "input": call_input,
                        }
                    )
                if blocks:
                    out.append({"role": "assistant", "content": blocks})
            else:
                out.append({"role": role, "content": [{"type": "text", "text": _text_of(message.get("content"))}]})
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.MAX_TOKENS,
            "messages": self._merge_roles(out),
            "stream": True,
        }
        system = "\n\n".join(part for part in system_parts if part)
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = [self._tool_schema(tool) for tool in tools]
            payload["tool_choice"] = {"type": "auto"}
        return payload

    # ---------------------------------------------------------------- stream
    def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        on_text: Callable[[str], None] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
        cancel=None,
    ) -> Turn:
        payload = self._payload(messages, tools)
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint, data=data, headers=self._headers(), method="POST"
        )

        turn = Turn()
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        # index → {"id": str, "name": str, "arguments": str}
        tool_acc: dict[int, dict[str, str]] = {}

        try:
            with open_with_retry(request, cancel, self.timeout, self.retries, self.retry_delay) as response:
                for raw_line in response:
                    if cancel is not None and cancel.is_set():
                        raise Cancelled()
                    line = raw_line.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    if line.startswith("data:"):
                        self._consume_event(
                            line[5:].strip(), turn, content_parts, reasoning_parts, tool_acc,
                            on_text, on_reasoning,
                        )
        except Cancelled:
            raise
        except urllib.error.HTTPError as exc:
            message = http_error_message(exc)
            if is_context_limit_error(exc.code, message):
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
        turn.tool_calls = OpenAICompatibleProvider._finish_tool_calls(tool_acc)
        return turn

    def _consume_event(
        self,
        data: str,
        turn: Turn,
        content_parts: list[str],
        reasoning_parts: list[str],
        tool_acc: dict[int, dict[str, str]],
        on_text: Callable[[str], None] | None,
        on_reasoning: Callable[[str], None] | None,
    ) -> None:
        try:
            event = json.loads(data)
        except json.JSONDecodeError:
            return
        if not isinstance(event, dict):
            return
        kind = str(event.get("type") or "")
        if kind == "error":
            error = event.get("error") or {}
            message = str(error.get("message") or json.dumps(error))
            raise ProviderError(message[:800])
        if kind == "message_start":
            usage = ((event.get("message") or {}).get("usage")) or {}
            if isinstance(usage, dict):
                turn.usage.update(usage)
        elif kind == "content_block_start":
            block = event.get("content_block") or {}
            if block.get("type") == "tool_use":
                tool_acc[int(event.get("index") or 0)] = {
                    "id": str(block.get("id") or ""),
                    "name": str(block.get("name") or ""),
                    "arguments": "",
                }
        elif kind == "content_block_delta":
            delta = event.get("delta") or {}
            delta_type = str(delta.get("type") or "")
            if delta_type == "text_delta":
                text = str(delta.get("text") or "")
                if text:
                    content_parts.append(text)
                    if on_text:
                        on_text(text)
            elif delta_type == "thinking_delta":
                thinking = str(delta.get("thinking") or "")
                if thinking:
                    reasoning_parts.append(thinking)
                    if on_reasoning:
                        on_reasoning(thinking)
            elif delta_type == "input_json_delta":
                acc = tool_acc.setdefault(int(event.get("index") or 0), {"id": "", "name": "", "arguments": ""})
                acc["arguments"] += str(delta.get("partial_json") or "")
        elif kind == "message_delta":
            stop_reason = str((event.get("delta") or {}).get("stop_reason") or "")
            if stop_reason:
                turn.finish_reason = self._STOP_REASONS.get(stop_reason, "stop")
            usage = event.get("usage")
            if isinstance(usage, dict) and usage:
                turn.usage.update(usage)


def make_provider(provider: dict[str, Any] | None, model: str, api_key: str | None = None):
    """Build the right client for a configured provider; OpenAI-compatible by default.

    `api_key` overrides the value stored in `provider`, so callers that resolve keys
    from the environment can pass what they found.
    """
    key = str(provider.get("api_key") or "") if api_key is None else api_key
    if provider and str(provider.get("kind") or "") == "anthropic":
        return AnthropicProvider(str(provider.get("base_url") or ""), key, model)
    return OpenAICompatibleProvider(str((provider or {}).get("base_url") or ""), key, model)
