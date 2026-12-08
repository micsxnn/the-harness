"""Bundled Lucide icons, exposed as recolorable symbolic icons."""

from __future__ import annotations

from gi.repository import Gdk, Gtk

from ..paths import resource_path

_registered = False


def register_icons(display: Gdk.Display | None = None) -> None:
    global _registered
    if _registered:
        return
    display = display or Gdk.Display.get_default()
    if display is None:
        return
    Gtk.IconTheme.get_for_display(display).add_search_path(str(resource_path("icons")))
    _registered = True


def icon(name: str, size: int = 16) -> Gtk.Image:
    """Build an icon image; `name` may omit the th-/‑symbolic decoration."""
    full = name if name.startswith("th-") else f"th-{name}-symbolic"
    image = Gtk.Image.new_from_icon_name(full)
    image.set_pixel_size(size)
    return image
