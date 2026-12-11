from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from the_harness.config import PROVIDER_PRESETS, Config


class AccessModeConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "config.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, data: dict) -> None:
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def test_old_readonly_setting_becomes_plan_mode(self) -> None:
        self.write({"approval": "readonly"})
        cfg = Config.load(self.path)
        self.assertEqual(cfg.approval, "ask")
        self.assertTrue(cfg.plan_mode)

    def test_unknown_approval_falls_back_to_ask(self) -> None:
        self.write({"approval": "qualquer-coisa"})
        self.assertEqual(Config.load(self.path).approval, "ask")

    def test_full_access_and_plan_are_kept(self) -> None:
        self.write({"approval": "full", "plan_mode": True})
        cfg = Config.load(self.path)
        self.assertEqual(cfg.approval, "full")
        self.assertTrue(cfg.plan_mode)

    def test_plan_mode_is_off_by_default(self) -> None:
        self.assertFalse(Config.load(self.path).plan_mode)

    def test_old_anthropic_via_openrouter_preset_becomes_native(self) -> None:
        self.write(
            {
                "providers": [
                    {
                        "id": "anthropic",
                        "name": "Anthropic (via OpenRouter)",
                        "base_url": "https://openrouter.ai/api/v1",
                        "models": ["anthropic/claude-sonnet-4.5"],
                        "api_key": "sk-openrouter",
                    }
                ]
            }
        )
        provider = Config.load(self.path).provider("anthropic")
        assert provider is not None
        self.assertEqual(provider.get("kind"), "anthropic")
        self.assertEqual(provider.get("base_url"), "https://api.anthropic.com")
        self.assertEqual(provider.get("models"), ["anthropic/claude-sonnet-4.5"])

    def test_custom_anthropic_base_url_is_kept(self) -> None:
        self.write(
            {
                "providers": [
                    {
                        "id": "anthropic",
                        "name": "Anthropic (via OpenRouter)",
                        "base_url": "https://gateway.minha-empresa.com/v1",
                        "models": [],
                        "api_key": "x",
                    }
                ]
            }
        )
        provider = Config.load(self.path).provider("anthropic")
        assert provider is not None
        self.assertEqual(provider.get("base_url"), "https://gateway.minha-empresa.com/v1")

    def test_anthropic_preset_exists_by_default(self) -> None:
        provider = Config.load(self.path).provider("anthropic")
        assert provider is not None
        self.assertEqual(provider.get("kind"), "anthropic")
        self.assertEqual(provider.get("base_url"), "https://api.anthropic.com")

    def test_new_presets_reach_installs_that_already_have_a_config(self) -> None:
        # um config gravado por uma versão antiga só tinha alguns provedores
        self.write({"providers": [{"id": "numes", "name": "Numes", "base_url": "https://x.test", "api_key": "k"}]})
        cfg = Config.load(self.path)
        ids = {provider["id"] for provider in cfg.providers}
        for preset in PROVIDER_PRESETS:
            self.assertIn(preset["id"], ids)
        kept = cfg.provider("numes")
        assert kept is not None
        self.assertEqual(kept["api_key"], "k")
        self.assertEqual(kept["base_url"], "https://x.test")
        for provider in cfg.providers:
            self.assertIn(provider.get("group"), {"cloud", "local", "custom"})

    def test_presets_cover_cloud_local_and_custom(self) -> None:
        groups = {preset.get("group") for preset in PROVIDER_PRESETS}
        self.assertEqual(groups, {"cloud", "local", "custom"})
        ids = [preset["id"] for preset in PROVIDER_PRESETS]
        self.assertEqual(len(ids), len(set(ids)))
        for preset in PROVIDER_PRESETS:
            self.assertTrue(preset["base_url"].startswith("http"), preset["id"])


if __name__ == "__main__":
    unittest.main()
