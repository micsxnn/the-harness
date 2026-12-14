"""Native appearance: Adwaita dark plus the app's custom accent themes.

The interface always uses the Adwaita dark stylesheet. Custom themes are
applied as a restrained accent layer — never as a replacement skin — so the
app keeps native widgets, readable contrast and system icons.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import gi

gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gdk, Gtk

from ..core.theme import contrast_ratio, relative_luminance
from ..paths import resource_path


def _readable(background: str, preferred: str = "#ffffff") -> str:
    """Pick white or near-black, whichever contrasts better with background."""
    if contrast_ratio(preferred, background) >= 4.5:
        return preferred
    other = "#111111" if preferred.lower() in {"#ffffff", "#fff"} else "#ffffff"
    return other if contrast_ratio(other, background) >= contrast_ratio(preferred, background) else preferred


def _valid_color(value: Any, fallback: str) -> str:
    text = str(value or "").strip()
    if text.startswith("#") and len(text) in {4, 7, 9}:
        return text
    return fallback


class ThemeManager:
    """Owns the native stylesheet and the current custom accent."""

    def __init__(self, display: Gdk.Display):
        self.display = display
        self.mode = "dark"
        self.custom: dict[str, Any] | None = None
        self._custom_provider = Gtk.CssProvider()

        base = Gtk.CssProvider()
        css_path = resource_path("native.css")
        try:
            base.load_from_path(str(css_path))
        except Exception:
            base.load_from_data(b"", -1)
        Gtk.StyleContext.add_provider_for_display(
            display, base, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self._base_provider = base
        Gtk.StyleContext.add_provider_for_display(
            display, self._custom_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
        )

        self.style_manager = Adw.StyleManager.get_default()
        self.style_manager.connect("notify::dark", lambda *_args: self._reload())

    # ----------------------------------------------------------------- public
    def apply(self, mode: str = "dark", custom: dict[str, Any] | None = None) -> None:
        # The native surface is intentionally dark-only: Adwaita dark is the
        # identity of the app, and its contrast is tuned as a single system.
        self.mode = "dark"
        if custom is not None:
            self.custom = custom
        self.style_manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        self._reload()

    def set_custom(self, custom: dict[str, Any] | None) -> None:
        self.custom = custom
        self._reload()

    def apply_record(self, record: dict[str, Any] | None) -> None:
        self.set_custom(record or None)

    @property
    def dark(self) -> bool:
        return bool(self.style_manager.get_dark())

    @property
    def wallpaper(self) -> Path | None:
        if not self.custom:
            return None
        value = str(self.custom.get("background_image") or "").strip()
        if not value or "://" in value:
            return None
        path = Path(value).expanduser()
        return path if path.is_file() else None

    # ---------------------------------------------------------------- internal
    def _reload(self) -> None:
        css = self._theme_css()
        try:
            self._custom_provider.load_from_data(css.encode("utf-8"), -1)
        except Exception:
            self._custom_provider.load_from_data(b"", -1)

    def _theme_css(self) -> str:
        if not self.custom:
            return ""
        record = self.custom or {}
        colors = record.get("colors") or {}
        accent = _valid_color(colors.get("accent"), "#5a6bff")
        bubble = _valid_color(colors.get("user_bubble"), accent)
        bubble_text = _valid_color(colors.get("user_text"), _readable(bubble))
        accent_text = _readable(accent)
        # A custom theme contributes its accent and its user bubble. Everything
        # else stays Adwaita so widgets, menus and focus rings remain native.
        lines = [
            "@define-color accent_bg_color %s;" % accent,
            "@define-color accent_fg_color %s;" % accent_text,
            "@define-color accent_color %s;" % accent,
            ".msg-user { background: %s; color: %s; }" % (bubble, bubble_text),
        ]
        if relative_luminance(accent) > 0.8:
            # Very light accents need a darker label for checkmarks and links.
            lines.append("@define-color accent_color %s;" % accent_text)
        return "\n".join(lines)
