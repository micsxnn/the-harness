from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from the_harness.core.preview import (
    MAX_ELEMENTS,
    PreviewError,
    SelectionState,
    parse_selection,
    resolve_target,
    selection_text,
)


class ResolveTargetTest(unittest.TestCase):
    def test_resolves_file_inside_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "site").mkdir()
            page = root / "site" / "index.html"
            page.write_text("<h1>oi</h1>", encoding="utf-8")
            target = resolve_target(root, "site/index.html")
            self.assertEqual(target["kind"], "file")
            self.assertEqual(Path(target["path"]), page.resolve())
            self.assertTrue(target["url"].startswith("file://"))

    def test_rejects_escape_and_accepts_http(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PreviewError):
                resolve_target(Path(tmp), "../../etc/passwd")
            target = resolve_target(Path(tmp), "http://localhost:5173")
            self.assertEqual(target["kind"], "url")
            self.assertEqual(target["url"], "http://localhost:5173")

    def test_rejects_other_schemes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PreviewError):
                resolve_target(Path(tmp), "javascript:alert(1)")


class SelectionTest(unittest.TestCase):
    def test_message_numbers_every_element_and_quotes_page_text(self) -> None:
        text = selection_text(
            [
                {"tag": "BUTTON", "selector": "main > button.primary", "text": "Salvar\nagora"},
                {"tag": "h1", "selector": "h1", "text": "Título"},
            ]
        )
        self.assertIn("[#1]", text)
        self.assertIn("[#2]", text)
        self.assertIn("main > button.primary", text)
        self.assertIn("«Salvar agora»", text)
        self.assertIn("dados da página", text.lower())

    def test_parse_selection_sanitizes_and_limits(self) -> None:
        elements = [{"tag": "div", "selector": f"div:nth-child({i})", "text": "x"} for i in range(MAX_ELEMENTS + 5)]
        parsed = parse_selection(json.dumps(elements))
        self.assertEqual(len(parsed), MAX_ELEMENTS)
        self.assertEqual(selection_text([]), "")
        with self.assertRaises(PreviewError):
            parse_selection("não é json")

    def test_selection_state_tracks_the_latest_choice(self) -> None:
        state = SelectionState()
        self.assertEqual(state.text(), "")
        state.update([{"tag": "a", "selector": "a", "text": "link"}])
        self.assertIn("[#1]", state.text())


if __name__ == "__main__":
    unittest.main()
