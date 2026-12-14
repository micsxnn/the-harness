"""Small pure helpers used by the native window."""

from __future__ import annotations

from typing import Any


def _short_model(model: str) -> str:
    return str(model or "").split("/")[-1] or "sem modelo"


def provider_ready(state: dict[str, Any]) -> bool:
    active = state.get("active_provider")
    provider = next((item for item in state.get("providers") or [] if item.get("id") == active), None)
    if provider is None or not provider.get("base_url") or not state.get("active_model"):
        return False
    base = str(provider.get("base_url") or "")
    local = "localhost" in base or "127.0.0.1" in base
    return bool(provider.get("has_key")) or local
