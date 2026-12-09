"""The agent loop: model → tool calls → tool results → model, until it answers."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any, Callable

from .context import DEFAULT_CONTEXT_BUDGET, MIN_CONTEXT_BUDGET, compact_wire
from .errors import Cancelled
from .prompt import system_prompt
from .provider import ContextLimitError, ProviderError, Turn
from .tools import DANGEROUS_TOOLS, ToolError, Tools, blocked_reason, permission_key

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

    def _check_cancel(self) -> None:
        if self.cancel.is_set():
            raise Cancelled()

    def _request(self, messages: list[dict[str, Any]], on_text, on_reasoning) -> Turn:
        """Send the compacted history. If the provider refuses it for size, retry with a smaller budget."""
        budget = self.context_budget
        while True:
            history, pruned = compact_wire(messages, budget)
            if pruned:
                self.emit({"type": "context_compacted", "pruned": pruned})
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
            try:
                return self.provider.stream(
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
                self.emit({"type": "context_retry", "budget": budget})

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
                    key = permission_key(name, arguments)
                    if looping:
                        decision = "loop"
                    elif blocked:
                        decision = "blocked"
                    elif name in DANGEROUS_TOOLS:
                        if self.plan_mode:
                            decision = "plan"
                        elif self.approval_mode == "ask" and (key is None or key not in self.allowlist):
                            self.gate.create(call_id)
                            self.emit(
                                {
                                    "type": "approval_request",
                                    "remember": key is not None,
                                    "call": {
                                        "id": call_id,
                                        "name": name,
                                        "arguments": arguments,
                                    },
                                }
                            )
                            decision = self.gate.wait(call_id, self.cancel)
                            if decision == "always":
                                if key is not None:
                                    self.allowlist.add(key)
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
