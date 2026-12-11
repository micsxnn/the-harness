"""Context budget: shrinks the copy sent to the model in escalating tiers.

The saved history is never changed. Only the wire copy built for each model call is
shrunk, in this order:

1. reads of the same file collapse: only the last one stays whole (all but the
   newest read of a file are stale);
2. old tool outputs become head+tail, oldest first, keeping the most recent ones;
3. if it still does not fit, the caller (the agent) may summarize the oldest part
   of the history with one extra model call (see Agent._summarize_history).

The token count is estimated from characters. reasoning is never counted because it
never goes on the wire, and the chars-per-token ratio self-calibrates against each
response's reported usage (Agent feeds TokenEstimator).
"""

from __future__ import annotations

import re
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


class TokenEstimator:
    """Chars-per-token ratio that self-calibrates against reported usage.

    A flat guess (4.0) can be ~20% off depending on the tokenizer; each turn reports
    the real `input_tokens`/`prompt_tokens`, and the ratio moves a little toward it
    (EWMA), clamped to a sane range.
    """

    MIN_RATIO = 2.0
    MAX_RATIO = 8.0
    ALPHA = 0.3

    def __init__(self, chars_per_token: float = float(CHARS_PER_TOKEN)) -> None:
        self.chars_per_token = chars_per_token

    def estimate(self, chars: int) -> int:
        return int(chars / self.chars_per_token)

    def observe(self, chars: int, reported_tokens: int) -> None:
        if reported_tokens <= 0 or chars <= 0:
            return
        real = chars / reported_tokens
        self.chars_per_token = min(self.MAX_RATIO, max(self.MIN_RATIO, real * self.ALPHA + self.chars_per_token * (1 - self.ALPHA)))


def context_budget_for(provider: dict[str, Any] | None) -> int:
    """Context budget declared for this provider, or the default. Invalid values fall back."""
    raw = (provider or {}).get("context_budget")
    try:
        value = int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return DEFAULT_CONTEXT_BUDGET
    return value if value >= 1_000 else DEFAULT_CONTEXT_BUDGET


def _short_tokens(value: int) -> str:
    if value >= 1_000:
        text = f"{value / 1_000:.1f}".rstrip("0").rstrip(".")
        return text.replace(".", ",") + "k"
    return str(value)


def format_usage(used: int, budget: int) -> tuple[str, bool]:
    """Label for the context meter and whether it is near the limit.

    `used` is the prompt size the provider reported for the last call; without a
    measurement (or without a budget) the meter stays hidden.
    """
    if used <= 0 or budget <= 0:
        return "", False
    percent = round(used * 100 / budget)
    label = f"{_short_tokens(used)} / {_short_tokens(budget)} · {percent}%"
    return label, percent >= 80


def estimate_tokens(
    messages: list[dict[str, Any]], chars_per_token: float = float(CHARS_PER_TOKEN)
) -> int:
    total = 0
    for message in messages:
        total += len(str(message.get("content") or ""))
        # "reasoning" never goes on the wire, so it must not push the estimate up.
        for call in message.get("tool_calls") or []:
            total += len(str((call.get("function") or {}).get("arguments") or ""))
    return int(total / chars_per_token)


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


READ_HEADER_RE = re.compile(r"^# (.+?) — linhas \d+–\d+ de \d+$")


def _read_path(content: str) -> str | None:
    """File path in a `read` tool output header, or None for other outputs."""
    match = READ_HEADER_RE.match(content.split("\n", 1)[0])
    return match.group(1) if match else None


def compact_wire(
    messages: list[dict[str, Any]], budget_tokens: int, chars_per_token: float = float(CHARS_PER_TOKEN)
) -> tuple[list[dict[str, Any]], int]:
    """Return (messages to send, number of tool outputs shrunk). Never mutates `messages`."""
    messages = repair_history(messages)
    if estimate_tokens(messages, chars_per_token) <= budget_tokens:
        return messages, 0

    wire = list(messages)
    pruned = 0

    # Tier 1: an earlier read of a file is stale once a newer read exists; shrink all
    # but the last, even if they sit inside the "recent" window.
    last_read: dict[str, int] = {}
    for index, message in enumerate(wire):
        if message.get("role") == "tool":
            path = _read_path(str(message.get("content") or ""))
            if path:
                last_read[path] = index
    superseded = {
        index
        for index, message in enumerate(wire)
        if message.get("role") == "tool"
        and (path := _read_path(str(message.get("content") or "")))
        and last_read[path] != index
        and len(str(message.get("content") or "")) > KEEP_CHARS
    }
    for index in superseded:
        wire[index] = {**wire[index], "content": _shrink(str(wire[index].get("content") or ""))}
        pruned += 1

    # Tier 2: prune the oldest oversized tool outputs, newest ones last.
    tool_indexes = [i for i, m in enumerate(wire) if m.get("role") == "tool"]
    prunable = tool_indexes[:-KEEP_RECENT_TOOLS] if KEEP_RECENT_TOOLS else tool_indexes
    for index in prunable:
        content = str(wire[index].get("content") or "")
        if len(content) <= KEEP_CHARS:
            continue
        wire[index] = {**wire[index], "content": _shrink(content)}
        pruned += 1
        if estimate_tokens(wire, chars_per_token) <= budget_tokens:
            break
    return wire, pruned
