"""System icon names with a safe fallback.

The interface never ships its own glyph set: every icon is a symbolic icon
name resolved by the user's icon theme (Adwaita, Papirus, MacTahoe…). When a
name is missing, we fall back to a guaranteed icon instead of rendering a
broken image.
"""

from __future__ import annotations

from functools import lru_cache

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk

# Lucide-style names used by the UI -> freedesktop / Adwaita symbolic names.
from .icon_names import NAMES, TOOL_ICONS

GUARANTEED = "text-x-generic-symbolic"
LAST_RESORT = "image-missing-symbolic"

COLOR_CLASSES = {
    "accent": "app-icon-accent",
    "success": "app-icon-success",
    "warning": "app-icon-warning",
    "danger": "app-icon-danger",
    "error": "app-icon-danger",
    "secondary": "app-icon-muted",
    "tertiary": "app-icon-muted",
    "dim": "app-icon-muted",
}


@lru_cache(maxsize=256)
def _resolve(name: str) -> str:
    """Return an icon name that exists in the current theme."""
    candidate = NAMES.get(name, name)
    if not candidate.endswith("-symbolic") and candidate in NAMES:
        candidate = NAMES[candidate]
    display = Gdk.Display.get_default()
    if display is not None:
        theme = Gtk.IconTheme.get_for_display(display)
        for option in (candidate, GUARANTEED, LAST_RESORT):
            if theme.has_icon(option):
                return option
    return candidate


def _apply_color(image: Gtk.Image, color: str) -> None:
    for css_class in COLOR_CLASSES.values():
        image.remove_css_class(css_class)
    css_class = COLOR_CLASSES.get(color)
    if css_class:
        image.add_css_class(css_class)


def icon(name: str, size: int = 16, color: str = "text") -> Gtk.Image:
    """Build a symbolic icon using the desktop icon theme."""
    image = Gtk.Image.new_from_icon_name(_resolve(name))
    image.set_pixel_size(int(size))
    _apply_color(image, color)
    return image


def set_icon(image: Gtk.Image, name: str, size: int = 16, color: str = "text") -> None:
    """Swap the icon on an existing Gtk.Image."""
    image.set_from_icon_name(_resolve(name))
    image.set_pixel_size(int(size))
    _apply_color(image, color)


def tool_icon(name: str) -> str:
    return TOOL_ICONS.get(name, "utilities-terminal-symbolic")


def register_icons(display=None) -> None:
    """Compatibility shim: icons come from the desktop theme."""
    return None
