"""Tema a partir de uma foto: extração de cores e geração de presets.

A ideia é a mesma das propostas de fundo da Apple: a foto dá o clima, a
interface só repete as cores dela. Os testes cobrem o decodificador PNG
próprio (sem Pillow), a extração e a geração dos temas.
"""

from __future__ import annotations

import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from the_harness.core.theme import contrast_ratio, relative_luminance
from the_harness.core.theme_photo import (
    PhotoError,
    Palette,
    build_themes,
    decode_image,
    extract_palette,
    preset_blueprints,
    read_image,
)


def _png(width: int, height: int, pixel) -> bytes:
    """PNG mínimo (8 bits, RGB, sem filtro) para os testes."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            raw.extend(pixel(x, y))
    chunks = [b"\x89PNG\r\n\x1a\n"]

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    chunks.append(chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)))
    chunks.append(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
    chunks.append(chunk(b"IEND", b""))
    return b"".join(chunks)


class DecodeImageTest(unittest.TestCase):
    def test_reads_rgb_png_pixels(self) -> None:
        data = _png(4, 3, lambda x, y: (x * 60, y * 80, 40))
        width, height, pixels = decode_image(data)
        self.assertEqual((width, height), (4, 3))
        self.assertEqual(len(pixels), 12)
        self.assertEqual(pixels[0], (0, 0, 40))
        self.assertEqual(pixels[11], (180, 160, 40))

    def test_handles_every_filter_type(self) -> None:
        # o zlib descomprimido de um PNG pode usar qualquer dos 5 filtros
        raw = bytearray()
        rows = [
            (0, [10, 20, 30, 10, 20, 30]),
            (1, [5, 5, 5, 5, 5, 5]),
            (2, [7, 7, 7, 7, 7, 7]),
            (3, [9, 9, 9, 9, 9, 9]),
            (4, [3, 3, 3, 3, 3, 3]),
        ]
        for kind, values in rows:
            raw.append(kind)
            raw.extend(values)
        chunks = [b"\x89PNG\r\n\x1a\n"]

        def chunk(tag: bytes, payload: bytes) -> bytes:
            return (
                struct.pack(">I", len(payload))
                + tag
                + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
            )

        chunks.append(chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 5, 8, 2, 0, 0, 0)))
        chunks.append(chunk(b"IDAT", zlib.compress(bytes(raw))))
        chunks.append(chunk(b"IEND", b""))
        width, height, pixels = decode_image(b"".join(chunks))
        self.assertEqual((width, height), (2, 5))
        self.assertEqual(pixels[0], (10, 20, 30))

    def test_rejects_non_png_and_corrupt_data(self) -> None:
        with self.assertRaises(PhotoError):
            decode_image(b"GIF89a....")
        with self.assertRaises(PhotoError):
            decode_image(b"\x89PNG\r\n\x1a\n" + b"broken")

    def test_read_image_rejects_missing_file_and_big_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PhotoError):
                read_image(Path(tmp) / "nada.png")
            big = Path(tmp) / "grande.png"
            big.write_bytes(_png(2, 2, lambda x, y: (1, 2, 3)) + b"\0" * 200)
            with self.assertRaises(PhotoError):
                read_image(big, limit=120)


class ExtractPaletteTest(unittest.TestCase):
    def test_dominant_colors_come_from_the_photo(self) -> None:
        # 70% azul-marinho, 30% laranja: o dominante precisa ser o azul
        data = _png(
            10,
            10,
            lambda x, y: (18, 32, 74) if x < 7 else (232, 118, 42),
        )
        palette = extract_palette(data)

        def rgb(color):
            return [int(color[i : i + 2], 16) for i in (1, 3, 5)]

        dark = rgb(palette.dark)
        vivid = rgb(palette.vivid)
        self.assertLess(dark[2], dark[0] + 90)
        self.assertGreater(vivid[0], vivid[2])
        self.assertTrue(all(0 <= part <= 255 for part in rgb(palette.average)))

    def test_palette_is_serializable_and_stable(self) -> None:
        data = _png(6, 6, lambda x, y: (12 * x, 20 * y, 90))
        first = extract_palette(data)
        second = extract_palette(data)
        self.assertEqual(first.as_dict(), second.as_dict())
        self.assertEqual(set(first.as_dict()), {"dark", "light", "vivid", "average"})


class BuildThemesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.palette = Palette(dark="#0b1220", light="#dfe7f5", vivid="#e8762a", average="#24304a")

    def test_builds_the_requested_number_of_distinct_themes(self) -> None:
        themes = build_themes(self.palette, photo="https://exemplo.test/foto.jpg", count=4)
        self.assertEqual(len(themes), 4)
        self.assertEqual(len({theme["name"] for theme in themes}), 4)
        for theme in themes:
            self.assertEqual(theme["background_image"], "https://exemplo.test/foto.jpg")
            self.assertIn("colors", theme)
            self.assertTrue(theme["description"])

    def test_themes_keep_text_readable_on_their_own_surface(self) -> None:
        for theme in build_themes(self.palette, count=6):
            colors = theme["colors"]
            self.assertGreaterEqual(
                contrast_ratio(colors["text"], colors["content"]),
                4.0,
                theme["name"],
            )

    def test_caps_the_count_and_validates_it(self) -> None:
        self.assertEqual(len(build_themes(self.palette, count=0)), 1)
        self.assertEqual(len(build_themes(self.palette, count=99)), 6)

    def test_blueprint_accepts_a_light_variant(self) -> None:
        names = [theme["name"].lower() for theme in build_themes(self.palette, count=6)]
        self.assertTrue(any("luz" in name or "claro" in name or "light" in name for name in names))

    def test_dark_variant_is_darker_than_light_variant(self) -> None:
        themes = build_themes(self.palette, count=6)
        darkest = min(themes, key=lambda theme: relative_luminance(theme["colors"]["content"]))
        lightest = max(themes, key=lambda theme: relative_luminance(theme["colors"]["content"]))
        self.assertLess(relative_luminance(darkest["colors"]["content"]), 0.2)
        self.assertGreater(relative_luminance(lightest["colors"]["content"]), 0.5)

    def test_preset_blueprints_are_documented_and_unique(self) -> None:
        blueprints = preset_blueprints()
        self.assertEqual(len(blueprints), len({item["id"] for item in blueprints}))
        for item in blueprints:
            self.assertTrue(item["name"])
            self.assertTrue(item["description"])
            self.assertIsInstance(item["light"], bool)
            self.assertIn(item["accent_from"], {"vivid", "average", "warm"})


if __name__ == "__main__":
    unittest.main()
