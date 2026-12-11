#!/usr/bin/env python3
"""Render every bundled SVG icon into PNGs for each palette color.

The AppImage cannot rely on the system SVG loader, so the build ships
pre-rendered 64px PNGs; the UI scales them down at runtime.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from the_harness.ui.palette import COLORS  # noqa: E402

SRC = ROOT / "the_harness" / "resources" / "icons"
OUT = SRC / "png"
MASTER = 64


def render(svg: Path, color: str) -> GdkPixbuf.Pixbuf:
    text = svg.read_text(encoding="utf-8").replace("currentColor", color)
    text = re.sub(r'width="\d+"', f'width="{MASTER}"', text, count=1)
    text = re.sub(r'height="\d+"', f'height="{MASTER}"', text, count=1)
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.write(text.encode("utf-8"))
    loader.close()
    pixbuf = loader.get_pixbuf()
    if pixbuf is None:
        raise SystemExit(f"ícone vazio: {svg}")
    return pixbuf


def main() -> int:
    count = 0
    for svg in sorted(SRC.glob("th-*.svg")):
        for name, color in COLORS.items():
            folder = OUT / name
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{svg.stem}.png"
            render(svg, color).savev(str(target), "png", [], [])
            count += 1
    print(f"{count} ícones renderizados em {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
