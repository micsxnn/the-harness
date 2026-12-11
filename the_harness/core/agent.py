"""The agent loop: model → tool calls → tool results → model, until it answers."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any, Callable

from .context import (
    DEFAULT_CONTEXT_BUDGET,
    MIN_CONTEXT_BUDGET,
    TokenEstimator,
    compact_wire,
    estimate_tokens,
    repair_history,
)
from .errors import Cancelled
from .prompt import system_prompt
from .provider import ContextLimitError, ProviderError, Turn
from .tools import DANGEROUS_TOOLS, ToolError, Tools, blocked_reason, permission_keys

# After this many identical tool calls in a row, the agent stops running them.
REPEAT_LIMIT = 3
LOOP_MESSAGE = (
    "Esta mesma chamada de ferramenta já foi repetida {n} vezes seguidas com os mesmos "
    "argumentos e não será executada de novo. Mude a abordagem: revise o resultado anterior, "
    "tente outro comando ou explique o bloqueio ao usuário."
)
CANCEL_MESSAGE = "Execução cancelada pelo usuário antes desta ferramenta terminar."
# "ask" pergunta antes de ferramentas que alteram o computador; "auto" e "full" não perguntam.
# "full" também libera caminhos fora do workspace (ver Workspace.confined).
APPROVAL_MODES = ("ask", "auto", "full")
BLOCKED_MESSAGE = "Comando bloqueado pelo harness ({reason}). Ele não foi executado; escolha outro caminho."
SUMMARIZER_PROMPT = (
    "Summarize this excerpt of a coding-agent session for an agent that will continue "
    "the work without seeing it. Keep, in order: the user's goal; decisions made; files "
    "touched and how; the current state of the code; errors hit and how each was "
    "resolved; anything still pending. Be concise and factual; never invent details. "
    "Answer in the same language as the excerpt."
)
# User-message header shown to the model when the wire carries a summary.
SUMMARY_HEADER = "Resumo do contexto anterior desta sessão:\n"
# Do not bother the model with a summarization call for small histories.
MIN_SUMMARY_CHARS = 4_000
# Hard cap on the excerpt rendered for the summarizer.
MAX_EXCERPT_CHARS = 60_000
MAX_STEPS_MESSAGE = (
    "Você atingiu o limite de passos desta rodada. Conclua agora: termine o que estiver em "
    "andamento, verifique o que já mudou e apresente o resultado em poucas linhas. Não comece "
    "uma nova investigação."
)
PLAN_MESSAGE = (
    "Modo plano ativo: ferramentas que alteram o computador (write, edit, bash, webfetch) "
    "estão desligadas. Investigue com read, list, glob e grep e apresente um plano ao usuário."
)


class ApprovalGate:
    """Hands permission requests to the UI and blocks the worker until answered."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: dict[str, list[Any]] = {}

    def create(self, call_id: str) -> None:
        with self._lock:
            self._pending[call_id] = [threading.Event(), None]

    def resolve(self, call_id: str, decision: str) -> None:
        with self._lock:
            entry = self._pending.get(call_id)
            if entry is None:
                return
            entry[1] = decision
            entry[0].set()

    def wait(self, call_id: str, cancel: threading.Event) -> str:
        with self._lock:
            entry = self._pending.get(call_id)
        if entry is None:
            return "deny"
        while not entry[0].wait(0.1):
            if cancel.is_set():
                self.resolve(call_id, "deny")
        with self._lock:
            self._pending.pop(call_id, None)
        return str(entry[1] or "deny")

    def deny_all(self) -> None:
        with self._lock:
            for entry in self._pending.values():
                entry[1] = "deny"
                entry[0].set()


def _chars(messages: list[dict[str, Any]]) -> int:
    """Raw character count the wire would carry (the base of the token estimate)."""
    total = 0
    for message in messages:
        total += len(str(message.get("content") or ""))
        for call in message.get("tool_calls") or []:
            total += len(str((call.get("function") or {}).get("arguments") or ""))
    return total


def _render_excerpt(messages: list[dict[str, Any]]) -> str:
    """Plain-text rendering of a history prefix, for the summarizer model."""
    parts: list[str] = []
    for message in messages:
        role = str(message.get("role") or "?")
        text = str(message.get("content") or "").strip()
        calls = message.get("tool_calls") or []
        if role == "tool":
            if text:
                parts.append(f"--- resultado ---\n{text}")
            continue
        head = f"--- {role} ---{('' + chr(10) + text) if text else ''}"
        for call in calls:
            function = call.get("function") or {}
            head += f"\n[chamou {function.get('name')}({function.get('arguments')})]"
        parts.append(head)
    excerpt = "\n\n".join(parts)
    return excerpt[:MAX_EXCERPT_CHARS]


class Agent:
    def __init__(
        self,
        provider,
        tools: Tools,
        emit: Callable[[dict[str, Any]], None],
        cancel: threading.Event,
        approval_mode: str = "ask",
        gate: ApprovalGate | None = None,
        allowlist: set[str] | None = None,
        max_steps: int = 24,
        context_budget: int = DEFAULT_CONTEXT_BUDGET,
        plan_mode: bool = False,
    ):
        self.provider = provider
        self.tools = tools
        self.emit = emit
        self.cancel = cancel
        # Unknown modes fall back to the safest one.
        self.approval_mode = approval_mode if approval_mode in APPROVAL_MODES else "ask"
        self.plan_mode = plan_mode
        self.gate = gate or ApprovalGate()
        self.allowlist = allowlist if allowlist is not None else set()
        self.max_steps = max_steps
        self.context_budget = context_budget
        self.estimator = TokenEstimator()

    def _check_cancel(self) -> None:
        if self.cancel.is_set():
            raise Cancelled()

    def _request(self, messages: list[dict[str, Any]], on_text, on_reasoning) -> Turn:
        """Send the compacted history. If the provider refuses it for size, retry smaller.

        Shrinking runs in tiers: the wire copy is pruned by compact_wire (stale reads,
        old tool outputs); if it still exceeds the budget, the oldest part of the
        history is summarized with one extra model call. Only the wire copy ever
        holds the summary — the saved history stays complete.
        """
        budget = self.context_budget
        summarized = False
        while True:
            history, pruned = compact_wire(messages, budget, self.estimator.chars_per_token)
            if pruned:
                self.emit({"type": "context_compacted", "pruned": pruned})
            wire = self._wire_from(history)
            oversized = estimate_tokens(history, self.estimator.chars_per_token) > budget
            if not summarized and oversized and self._summarizable(history):
                summary_wire = self._summarize_history(history)
                if summary_wire is not None:
                    wire = self._wire_from(summary_wire)
                    summarized = True
                    self.emit({"type": "context_summarized"})
            try:
                turn = self.provider.stream(
                    wire,
                    self.tools.schemas(),
                    on_text=on_text,
                    on_reasoning=on_reasoning,
                    cancel=self.cancel,
                )
            except ContextLimitError:
                if budget <= MIN_CONTEXT_BUDGET:
                    raise
                budget = max(MIN_CONTEXT_BUDGET, budget // 2)
                summarized = False
                self.emit({"type": "context_retry", "budget": budget})
                continue
            self._observe(wire, turn)
            return turn

    def _wire_from(self, history: list[dict[str, Any]]) -> list[dict[str, Any]]:
        wire = [
            {
                "role": "system",
                "content": system_prompt(
                    str(self.tools.workspace.root),
                    self.provider.model,
                    plan=self.plan_mode,
                    confined=self.tools.workspace.confined,
                ),
            }
        ]
        wire.extend(history)
        return wire

    # ------------------------------------------------------- summarization
    @staticmethod
    def _summary_cut(history: list[dict[str, Any]]) -> int | None:
        """Index where the history can be split: right before the last user message.

        A user message never refers to earlier tool calls, so everything from there
        on can be sent verbatim without orphan pairs.
        """
        for index in range(len(history) - 1, 0, -1):
            if history[index].get("role") == "user":
                return index
        return None

    def _summarizable(self, history: list[dict[str, Any]]) -> bool:
        cut = self._summary_cut(history)
        return cut is not None and _chars(history[:cut]) >= MIN_SUMMARY_CHARS

    def _summarize_history(self, history: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
        """Wire copy with the old prefix replaced by one summarized user message, or None."""
        cut = self._summary_cut(history)
        if cut is None:
            return None
        prompt = [
            {"role": "system", "content": SUMMARIZER_PROMPT},
            {"role": "user", "content": "Session excerpt:\n\n" + _render_excerpt(history[:cut])},
        ]
        try:
            turn = self.provider.stream(prompt, None, cancel=self.cancel)
        except (ContextLimitError, ProviderError):
            # Summarizing is a best-effort lever; the plain wire may still work.
            return None
        summary = turn.content.strip()
        if not summary:
            return None
        return repair_history(
            [{"role": "user", "content": SUMMARY_HEADER + summary}, *history[cut:]]
        )

    def _observe(self, wire: list[dict[str, Any]], turn: Turn) -> None:
        """Feed the real prompt size back into the token estimator."""
        usage = turn.usage if isinstance(turn.usage, dict) else {}
        tokens = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        if tokens:
            self.estimator.observe(_chars(wire), tokens)

    def run(self, messages: list[dict[str, Any]]) -> None:
        """Mutates `messages` in place and emits UI events until the run ends."""
        self.emit({"type": "run_start"})
        recent_calls: deque[tuple[str, str]] = deque(maxlen=REPEAT_LIMIT)
        # Calls announced by the model that still have no "tool" reply in `messages`.
        unanswered: list[dict[str, Any]] = []
        try:
            # After the cap, one wrap-up message gives the model a chance to close out
            # instead of stopping mid-task with no explanation.
            wrap_at = self.max_steps
            for step in range(self.max_steps + 2):
                if step == wrap_at and not self.cancel.is_set():
                    messages.append({"role": "user", "content": MAX_STEPS_MESSAGE})

                self._check_cancel()
                self.emit({"type": "assistant_start", "step": step})
                text_parts: list[str] = []
                reasoning_parts: list[str] = []

                def on_text(chunk: str) -> None:
                    text_parts.append(chunk)
                    self.emit({"type": "assistant_delta", "text": chunk})

                def on_reasoning(chunk: str) -> None:
                    reasoning_parts.append(chunk)
                    self.emit({"type": "reasoning_delta", "text": chunk})

                turn = self._request(messages, on_text, on_reasoning)
                self._check_cancel()

                assistant: dict[str, Any] = {"role": "assistant", "content": turn.content}
                if turn.reasoning:
                    assistant["reasoning"] = turn.reasoning
                if turn.tool_calls:
                    assistant["tool_calls"] = turn.tool_calls
                messages.append(assistant)
                if turn.usage:
                    self.emit({"type": "usage", "usage": turn.usage})
                self.emit({"type": "assistant_done", "message": assistant})

                if not turn.tool_calls:
                    self.emit({"type": "run_done", "reason": "complete"})
                    return

                unanswered = list(turn.tool_calls)
                for call in turn.tool_calls:
                    self._check_cancel()
                    call_id = str(call.get("id") or "")
                    function = call.get("function") or {}
                    name = str(function.get("name") or "")
                    arguments = function.get("arguments") or "{}"
                    self.emit(
                        {
                            "type": "tool_start",
                            "call": {
                                "id": call_id,
                                "name": name,
                                "arguments": arguments,
                            },
                        }
                    )

                    call_key = (name, str(arguments))
                    looping = len(recent_calls) == REPEAT_LIMIT and all(
                        key == call_key for key in recent_calls
                    )
                    recent_calls.append(call_key)

                    decision = "allow"
                    blocked = blocked_reason(name, arguments)
                    keys = permission_keys(name, arguments)
                    # Compound commands run only when every segment is trusted; reminding
                    # ("always") is only offered for single-command calls, because
                    # remembering one program of a chain would approve much more later.
                    trusted = keys is not None and all(key in self.allowlist for key in keys)
                    rememberable = keys is not None and len(keys) == 1
                    if looping:
                        decision = "loop"
                    elif blocked:
                        decision = "blocked"
                    elif name in DANGEROUS_TOOLS:
                        if self.plan_mode:
                            decision = "plan"
                        elif self.approval_mode == "ask" and not trusted:
                            self.gate.create(call_id)
                            self.emit(
                                {
                                    "type": "approval_request",
                                    "remember": rememberable,
                                    "call": {
                                        "id": call_id,
                                        "name": name,
                                        "arguments": arguments,
                                    },
                                }
                            )
                            decision = self.gate.wait(call_id, self.cancel)
                            if decision == "always":
                                if rememberable:
                                    self.allowlist.add(keys[0])  # type: ignore[index]
                                decision = "allow"
                            self.emit(
                                {
                                    "type": "approval_resolved",
                                    "id": call_id,
                                    "decision": decision,
                                }
                            )
                            self._check_cancel()

                    started = time.monotonic()
                    if decision == "loop":
                        output = LOOP_MESSAGE.format(n=REPEAT_LIMIT)
                        ok = False
                    elif decision == "blocked":
                        output = BLOCKED_MESSAGE.format(reason=blocked)
                        ok = False
                    elif decision == "plan":
                        output = PLAN_MESSAGE
                        ok = False
                    elif decision == "deny":
                        output = "Permissão negada pelo usuário. Explique o que precisaria e siga sem executar."
                        ok = False
                    else:
                        try:
                            output = self.tools.run(name, arguments, cancel=self.cancel)
                            ok = True
                        except ToolError as exc:
                            output = f"ERRO: {exc}"
                            ok = False
                        except Cancelled:
                            raise
                        except Exception as exc:  # last-resort: never kill the run for a tool bug
                            output = f"ERRO inesperado na ferramenta: {exc}"
                            ok = False
                    elapsed = time.monotonic() - started
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": output,
                        }
                    )
                    unanswered.pop(0)
                    self.emit(
                        {
                            "type": "tool_end",
                            "id": call_id,
                            "name": name,
                            "arguments": arguments,
                            "ok": ok,
                            "output": output,
                            "duration": elapsed,
                        }
                    )

            self.emit({"type": "run_done", "reason": "max_steps"})
        except Cancelled:
            # The provider rejects tool_calls without a reply, so answer the ones left open.
            for call in unanswered:
                call_id = str(call.get("id") or "")
                messages.append({"role": "tool", "tool_call_id": call_id, "content": CANCEL_MESSAGE})
                self.emit({"type": "tool_end", "id": call_id, "name": str((call.get("function") or {}).get("name") or ""),
                           "arguments": str((call.get("function") or {}).get("arguments") or "{}"),
                           "ok": False, "output": CANCEL_MESSAGE, "duration": 0.0})
            self.emit({"type": "run_done", "reason": "cancelled"})
        except ProviderError as exc:
            self.emit({"type": "error", "message": str(exc)})
            self.emit({"type": "run_done", "reason": "error"})
        except Exception as exc:  # defensive: surface any unexpected bug in the UI
            self.emit({"type": "error", "message": f"erro inesperado: {exc}"})
            self.emit({"type": "run_done", "reason": "error"})
