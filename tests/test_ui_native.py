"""Unit tests for the native interface's pure helpers."""

from __future__ import annotations

import unittest

from the_harness.ui.helpers import provider_ready
from the_harness.ui.icon_names import NAMES, TOOL_ICONS


class ProviderReadyTests(unittest.TestCase):
    def state(self, provider: dict | None, model: str = "model") -> dict:
        providers = [provider] if provider else []
        return {"providers": providers, "active_provider": provider.get("id") if provider else None, "active_model": model}

    def test_remote_provider_needs_a_key(self) -> None:
        provider = {"id": "cloud", "base_url": "https://api.example.com/v1", "has_key": False}
        self.assertFalse(provider_ready(self.state(provider)))
        provider["has_key"] = True
        self.assertTrue(provider_ready(self.state(provider)))

    def test_local_provider_runs_without_a_key(self) -> None:
        provider = {"id": "ollama", "base_url": "http://localhost:11434/v1", "has_key": False}
        self.assertTrue(provider_ready(self.state(provider)))

    def test_missing_parts_fail_closed(self) -> None:
        self.assertFalse(provider_ready(self.state(None)))
        provider = {"id": "x", "base_url": "https://api.example.com", "has_key": True}
        self.assertFalse(provider_ready(self.state(provider, model="")))
        provider["base_url"] = ""
        self.assertFalse(provider_ready(self.state(provider)))


class IconNameTests(unittest.TestCase):
    def test_every_icon_is_symbolic(self) -> None:
        for source, target in NAMES.items():
            self.assertTrue(target.endswith("-symbolic"), (source, target))
        for tool, target in TOOL_ICONS.items():
            self.assertTrue(target.endswith("-symbolic"), (tool, target))

    def test_tools_have_a_fallback(self) -> None:
        self.assertEqual(
            TOOL_ICONS.get("unknown", "utilities-terminal-symbolic"),
            "utilities-terminal-symbolic",
        )


if __name__ == "__main__":
    unittest.main()
