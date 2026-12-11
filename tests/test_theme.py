from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from the_harness.core.theme import (
    ThemeError,
    ThemeStore,
    normalize_theme,
    relative_luminance,
    to_palette,
)


class NormalizeThemeTest(unittest.TestCase):
    def test_fills_derived_colors_and_keeps_name(self) -> None:
        theme = normalize_theme(
            {"name": "Mario", "colors": {"content": "#ffffff", "accent": "#e52521"}}
        )
        self.assertEqual(theme["name"], "Mario")
        self.assertEqual(theme["colors"]["content"], "#ffffff")
        self.assertEqual(theme["colors"]["accent"], "#e52521")
        self.assertIn("sidebar", theme["colors"])
        self.assertIn("field", theme["colors"])

    def test_rejects_css_injection_and_unknown_keys(self) -> None:
        with self.assertRaises(ThemeError):
            normalize_theme({"colors": {"content": "red; } body { display:none"}})
        with self.assertRaises(ThemeError):
            normalize_theme({"name": "x" * 200})
        with self.assertRaises(ThemeError):
            normalize_theme({"background_image": "x\"); } body { color: red"})

    def test_low_contrast_text_is_corrected(self) -> None:
        theme = normalize_theme({"colors": {"content": "#ffffff", "text": "#ffffff"}})
        palette = to_palette(theme, dark=False)
        self.assertGreater(relative_luminance(palette["content"]), 0.8)
        self.assertLess(relative_luminance(palette["text"]), 0.5)

    def test_background_image_accepts_http_and_absolute_paths(self) -> None:
        self.assertEqual(
            normalize_theme({"background_image": "https://x.test/a.png", "background_dim": 0.4})[
                "background_dim"
            ],
            0.4,
        )
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "bg.png"
            image.write_bytes(b"png")
            self.assertEqual(normalize_theme({"background_image": str(image)})["background_image"], str(image))

    def test_accent_drives_user_bubble_and_readable_text(self) -> None:
        palette = to_palette(normalize_theme({"colors": {"accent": "#fff200"}}), dark=False)
        self.assertEqual(palette["user_bubble"], "#fff200")
        self.assertEqual(palette["user_text"], "#111111")


class ThemeStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ThemeStore(Path(self.tmp.name))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_save_assigns_unique_ids_and_roundtrips(self) -> None:
        first = self.store.save({"name": "Mario"})
        second = self.store.save({"name": "Mario"})
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(self.store.load(first["id"])["name"], "Mario")
        self.assertEqual(len(self.store.list()), 2)

    def test_load_ignores_a_corrupt_theme_file(self) -> None:
        saved = self.store.save({"name": "Quebrado"})
        (self.store.directory / f"{saved['id']}.json").write_text(
            '{"colors": {"content": "red; } body { display:none"}}', encoding="utf-8"
        )
        self.assertIsNone(self.store.load(saved["id"]))

    def test_delete_removes_the_file(self) -> None:
        saved = self.store.save({"name": "Zelda"})
        self.assertTrue(self.store.delete(saved["id"]))
        self.assertIsNone(self.store.load(saved["id"]))

    def test_rejects_path_traversal_in_id(self) -> None:
        with self.assertRaises(ThemeError):
            self.store.load("../../config")
        with self.assertRaises(ThemeError):
            self.store.delete("..")


if __name__ == "__main__":
    unittest.main()
