"""Bundled Lucide icons, rendered in the app's own dark palette.

Icons are shipped as pre-rendered PNGs (one per palette color) so the app
never depends on the desktop icon theme or on a runtime SVG loader. Each call
scales the cached master down to the requested size.
"""

from __future__ import annotations

import re
from functools import lru_cache

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "4.0")
from gi.repository import GdkPixbuf, Gtk

from ..paths import resource_path
from .palette import COLORS


def _full_name(name: str) -> str:
    return name if name.startswith("th-") else f"th-{name}-symbolic"


def _render_svg(full: str, size: int, color: str) -> GdkPixbuf.Pixbuf:
    """Development fallback when the pre-rendered PNGs are missing."""
    path = resource_path("icons", f"{full}.svg")
    svg = path.read_text(encoding="utf-8").replace("currentColor", color)
    svg = re.sub(r'width="\d+"', f'width="{size}"', svg, count=1)
    svg = re.sub(r'height="\d+"', f'height="{size}"', svg, count=1)
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.write(svg.encode("utf-8"))
    loader.close()
    pixbuf = loader.get_pixbuf()
    if pixbuf is None:
        raise ValueError(f"ícone vazio: {full}")
    return pixbuf


@lru_cache(maxsize=1024)
def _pixbuf(full: str, size: int, key: str, tint: str) -> GdkPixbuf.Pixbuf:
    path = resource_path("icons", "png", key, f"{full}.png")
    if path.exists():
        master = GdkPixbuf.Pixbuf.new_from_file(str(path))
        return master.scale_simple(size, size, GdkPixbuf.InterpType.HYPER)
    return _render_svg(full, size, tint)


def icon(name: str, size: int = 16, color: str = "text") -> Gtk.Image:
    """Build an icon already colored; `color` is a key of COLORS or a hex value."""
    full = _full_name(name)
    key = color if color in COLORS else "text"
    tint = COLORS.get(color, color)
    try:
        return Gtk.Image.new_from_pixbuf(_pixbuf(full, int(size), key, tint))
    except Exception:
        fallback = Gtk.Image.new_from_icon_name(full)
        fallback.set_pixel_size(size)
        return fallback


def set_icon(image: Gtk.Image, name: str, size: int = 16, color: str = "text") -> None:
    """Swap the icon on an existing Gtk.Image, keeping the same palette rules."""
    full = _full_name(name)
    key = color if color in COLORS else "text"
    tint = COLORS.get(color, color)
    try:
        image.set_from_pixbuf(_pixbuf(full, int(size), key, tint))
    except Exception:
        image.set_from_icon_name(full)


def register_icons(display=None) -> None:
    """Kept for compatibility: icons no longer depend on the system theme."""
    return None
