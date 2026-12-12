from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from the_harness.core.browser import BrowserSession
from the_harness.core.theme import ThemeStore
from the_harness.core.tools import DANGEROUS_TOOLS, ToolError, Tools
from the_harness.core.workspace import Workspace


class BrowserPreviewThemeToolsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.events: list[dict] = []
        self.tools = Tools(
            Workspace(self.root),
            theme_store=ThemeStore(self.root / "themes"),
            on_event=self.events.append,
        )
        self.tools.browser = BrowserSession(
            fetcher=lambda url: (
                "text/html",
                b"<html><head><title>Teste</title></head><body><h1>Ola</h1>"
                b"<a href='https://example.org/next'>Proximo</a></body></html>",
            )
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_browser_open_emits_navigation_for_the_preview_panel(self) -> None:
        output = self.tools.run("browser", {"action": "open", "url": "https://example.com"})
        self.assertIn("Ola", output)
        self.assertEqual(self.events[-1]["type"], "browser_open")
        self.assertEqual(self.events[-1]["url"], "https://example.com")
        clicked = self.tools.run("browser", {"action": "click", "ref": 1})
        self.assertIn("https://example.org/next", self.events[-1]["url"])
        self.assertIn("Proximo", clicked)

    def test_preview_opens_workspace_file_and_exposes_selection(self) -> None:
        page = self.root / "index.html"
        page.write_text("<h1>oi</h1>", encoding="utf-8")
        self.tools.run("preview", {"action": "open", "target": "index.html"})
        self.assertEqual(self.events[-1]["type"], "preview_open")
        self.assertEqual(self.events[-1]["target"]["kind"], "file")
        self.tools.selection.update([{"tag": "h1", "selector": "h1", "text": "oi"}])
        selection = self.tools.run("preview", {"action": "selection"})
        self.assertIn("[#1]", selection)
        self.assertIn("h1", selection)

    def test_preview_refuses_paths_outside_the_workspace(self) -> None:
        with self.assertRaises(ToolError):
            self.tools.run("preview", {"action": "open", "target": "../segredo"})

    def test_theme_options_and_apply_emit_events(self) -> None:
        output = self.tools.run(
            "theme",
            {
                "action": "options",
                "options": [
                    {"name": "Mario", "colors": {"accent": "#e52521"}},
                    {"name": "Zelda", "colors": {"accent": "#2e7d32"}},
                ],
            },
        )
        self.assertIn("2 opções", output)
        options_event = self.events[-1]
        self.assertEqual(options_event["type"], "theme_options")
        self.assertEqual(len(options_event["themes"]), 2)
        chosen = options_event["themes"][0]["id"]
        self.tools.run("theme", {"action": "apply", "id": chosen})
        self.assertEqual(self.events[-1]["type"], "theme_apply")
        self.assertEqual(self.events[-1]["theme"]["name"], "Mario")

    def test_theme_rejects_invalid_color(self) -> None:
        with self.assertRaises(ToolError):
            self.tools.run(
                "theme",
                {"action": "apply", "theme": {"name": "x", "colors": {"accent": "red; }"}}},
            )

    def test_preview_is_not_a_dangerous_tool_but_browser_is(self) -> None:
        self.assertIn("browser", DANGEROUS_TOOLS)
        self.assertNotIn("preview", DANGEROUS_TOOLS)
        self.assertNotIn("theme", DANGEROUS_TOOLS)


if __name__ == "__main__":
    unittest.main()