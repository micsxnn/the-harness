"""Context budget: shrinks old tool outputs in the copy sent to the model.

The saved history is never changed. Only the wire copy built for each model call is
pruned, oldest tool output first, until the estimate fits the budget. The most recent
tool outputs are always kept, so the current step still sees what it just ran.
"""

from __future__ import annotations

from typing import Any

# Rough estimate: about 4 characters per token for mixed text and code.
CHARS_PER_TOKEN = 4
# Default budget for the whole request, in estimated tokens.
DEFAULT_CONTEXT_BUDGET = 60_000
# A retry after a context refusal never shrinks the budget below this.
MIN_CONTEXT_BUDGET = 2_000
# The last N tool outputs are never pruned.
KEEP_RECENT_TOOLS = 2
# How much of a pruned output is kept: start and end, in characters.
KEEP_CHARS = 1500
HEAD_CHARS = 1000
# Stand-in result for a tool call that has no output, e.g. after a crash mid-run.
MISSING_RESULT = "Resultado indisponível: a execução foi interrompida antes de terminar."


def estimate_tokens(messages: list[dict[str, Any]]) -> int:
    total = 0
    for message in messages:
        total += len(str(message.get("content") or ""))
        total += len(str(message.get("reasoning") or ""))
        for call in message.get("tool_calls") or []:
            total += len(str((call.get("function") or {}).get("arguments") or ""))
    return total // CHARS_PER_TOKEN


def _shrink(content: str) -> str:
    omitted = len(content) - KEEP_CHARS
    head = content[:HEAD_CHARS]
    tail = content[-(KEEP_CHARS - HEAD_CHARS):]
    return f"{head}\n[… {omitted} caracteres omitidos para economizar contexto …]\n{tail}"


def repair_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Make every tool call answered and every tool result belong to a call.

    The API rejects dangling tool calls, which happen when a run was cut off after the
    assistant message but before its results were saved. Unanswered calls get a stand-in
    result and orphan results are dropped. Returns a new list.
    """
    repaired: list[dict[str, Any]] = []
    index = 0
    while index < len(messages):
        message = messages[index]
        if message.get("role") != "assistant" or not message.get("tool_calls"):
            if message.get("role") != "tool":
                repaired.append(message)
            index += 1
            continue
        repaired.append(message)
        expected = [str(call.get("id") or "") for call in message["tool_calls"]]
        answered: set[str] = set()
        index += 1
        while index < len(messages) and messages[index].get("role") == "tool":
            result = messages[index]
            if str(result.get("tool_call_id") or "") in expected:
                answered.add(str(result.get("tool_call_id")))
                repaired.append(result)
            index += 1
        for call_id in expected:
            if call_id not in answered:
                repaired.append({"role": "tool", "tool_call_id": call_id, "content": MISSING_RESULT})
    return repaired


def compact_wire(
    messages: list[dict[str, Any]], budget_tokens: int
) -> tuple[list[dict[str, Any]], int]:
    """Return (messages to send, number of tool outputs shrunk). Never mutates `messages`."""
    messages = repair_history(messages)
    if estimate_tokens(messages) <= budget_tokens:
        return messages, 0

    tool_indexes = [i for i, m in enumerate(messages) if m.get("role") == "tool"]
    prunable = tool_indexes[:-KEEP_RECENT_TOOLS] if KEEP_RECENT_TOOLS else tool_indexes

    wire = list(messages)
    pruned = 0
    for index in prunable:
        content = str(wire[index].get("content") or "")
        if len(content) <= KEEP_CHARS:
            continue
        wire[index] = {**wire[index], "content": _shrink(content)}
        pruned += 1
        if estimate_tokens(wire) <= budget_tokens:
            break
    return wire, pruned
