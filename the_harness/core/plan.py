"""The task plan (`todo` tool) as data, shared by the agent and the UI.

Kept free of GTK imports so it can be used by the core and tested headlessly.
"""

from __future__ import annotations

import json
from typing import Any

TODO_STATES = ("pending", "in_progress", "completed")


def plan_from_arguments(arguments: str | dict[str, Any] | None) -> list[dict[str, str]] | None:
    """Parse a `todo` call's arguments into a clean plan, or None when absent.

    The model sends the whole plan every time. The UI only needs content and
    status, so malformed entries are dropped and unknown statuses fall back to
    "pending" rather than breaking the panel.
    """
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except (TypeError, json.JSONDecodeError):
            return None
    if not isinstance(arguments, dict):
        return None
    raw = arguments.get("items")
    if not isinstance(raw, list):
        return None
    items: list[dict[str, str]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        content = str(entry.get("content") or "").strip()
        if not content:
            continue
        status = str(entry.get("status") or "pending")
        items.append(
            {"content": content, "status": status if status in TODO_STATES else "pending"}
        )
    return items or None


def plan_from_messages(messages: list[dict[str, Any]]) -> list[dict[str, str]] | None:
    """Latest plan announced in a saved session, so the panel survives reopening."""
    latest: list[dict[str, str]] | None = None
    for message in messages:
        if message.get("role") != "assistant":
            continue
        for call in message.get("tool_calls") or []:
            function = call.get("function") or {}
            if function.get("name") != "todo":
                continue
            plan = plan_from_arguments(function.get("arguments"))
            if plan is not None:
                latest = plan
    return latest


def plan_progress(items: list[dict[str, str]]) -> tuple[int, int]:
    """(completed, total) for the panel header."""
    done = sum(1 for item in items if item.get("status") == "completed")
    return done, len(items)
