from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from the_harness.config import Config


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


if __name__ == "__main__":
    unittest.main()
