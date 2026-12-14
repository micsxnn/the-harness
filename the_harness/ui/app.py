"""Native GTK4/libadwaita application entry point."""

from __future__ import annotations

import os
import sys

import gi

gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from ..version import APP_ID, APP_NAME
from ..web.controller import WebController
from .theme import ThemeManager
from .window import HarnessWindow


class HarnessApplication(Adw.Application):
    def __init__(self) -> None:
        flags = Gio.ApplicationFlags.DEFAULT_FLAGS
        if os.environ.get("HARNESS_ALLOW_MULTIPLE") == "1":
            flags = Gio.ApplicationFlags.NON_UNIQUE
        super().__init__(application_id=APP_ID, flags=flags)
        self.window: HarnessWindow | None = None
        self.controller: WebController | None = None
        self.theme: ThemeManager | None = None

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        self._install_app_actions()

    def do_activate(self) -> None:
        if self.window is not None:
            self.window.present()
            return

        settings = Gtk.Settings.get_default()
        if settings is not None:
            # libadwaita owns the app stylesheet; this keeps a third-party GTK4
            # theme from injecting broken CSS or non-native widget chrome.
            settings.set_property("gtk-theme-name", "Adwaita")

        display = Gdk.Display.get_default()
        self.theme = ThemeManager(display)
        self.controller = WebController()
        self.theme.apply(
            "dark",
            self.controller.state()["config"].get("custom_theme_record"),
        )
        if os.environ.get("HARNESS_START_NEW") == "1":
            try:
                self.controller.new_session()
            except Exception:
                pass

        self.window = HarnessWindow(self, self.controller, self.theme)
        self.window.present()
        # Start with the caret in the composer: a selectable transcript label
        # would otherwise take focus and paint its whole text as selected.
        GLib.idle_add(self.window.composer.focus)
        self._install_accels()

        autoquit = os.environ.get("HARNESS_AUTOQUIT")
        if autoquit:
            try:
                GLib.timeout_add(int(float(autoquit) * 1000), self._quit)
            except ValueError:
                pass

        if os.environ.get("HARNESS_DEBUG_TREE"):
            GLib.timeout_add(2500, self._dump_tree)

        if os.environ.get("HARNESS_DEBUG_COLORS") == "1":
            GLib.timeout_add(2000, self._dump_colors)

        if os.environ.get("HARNESS_OPEN_SETTINGS") == "1":
            GLib.timeout_add(1200, self._open_settings_debug)

    def _quit(self) -> bool:
        self.quit()
        return False

    def _open_settings_debug(self) -> bool:
        if self.window is not None:
            self.window.open_settings()
        return False

    def _dump_colors(self) -> bool:
        settings = Gtk.Settings.get_default()
        print(
            "HARNESS_COLORS theme=",
            settings.get_property("gtk-theme-name") if settings else None,
            "dark=",
            Adw.StyleManager.get_default().get_dark(),
            flush=True,
        )
        ctx = self.window.get_style_context() if self.window is not None else None
        if ctx is not None:
            for name in (
                "accent_bg_color",
                "accent_fg_color",
                "accent_color",
                "window_bg_color",
                "window_fg_color",
            ):
                try:
                    ok, color = ctx.lookup_color(name)
                except Exception:
                    ok, color = False, None
                print(
                    "HARNESS_COLORS", name, ok, color.to_string() if ok else None, flush=True
                )
            if self.window is not None:
                widget = self.window.get_first_child()
                stack = [widget] if widget is not None else []
                while stack:
                    node = stack.pop()
                    if isinstance(node, Gtk.Label) and node.has_css_class("msg-user"):
                        style = node.get_style_context()
                        print(
                            "HARNESS_COLORS msg-user label color=",
                            style.get_color().to_string(),
                            "selection=",
                            node.get_selection_bounds(),
                            "focused=",
                            node.has_focus(),
                            flush=True,
                        )
                    child = node.get_first_child()
                    while child is not None:
                        stack.append(child)
                        child = child.get_next_sibling()
        return False

    def _dump_tree(self) -> bool:
        path = os.environ.get("HARNESS_DEBUG_TREE")
        if not path or self.window is None:
            return False
        lines: list[str] = []

        def walk(widget, depth: int = 0) -> None:
            if depth > 18:
                return
            try:
                text = widget.get_text()[:48] if isinstance(widget, Gtk.Label) else ""
                icon_name = widget.get_icon_name() if isinstance(widget, Gtk.Image) else ""
            except Exception:
                text = ""
                icon_name = ""
            lines.append(
                "  " * depth
                + f"{type(widget).__name__} {widget.get_width()}x{widget.get_height()} "
                + f"vis={widget.get_visible()} icon={icon_name!r} text={text!r}"
            )
            child = widget.get_first_child()
            while child is not None:
                walk(child, depth + 1)
                child = child.get_next_sibling()

        walk(self.window)
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
        except OSError:
            pass
        return False

    def _install_app_actions(self) -> None:
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda *_args: self.quit())
        self.add_action(quit_action)

    def _install_accels(self) -> None:
        accels = {
            "win.new-session": ["<Control>n"],
            "win.settings": ["<Control>comma"],
            "win.toggle-sidebar": ["<Control>b"],
            "win.toggle-workspace": ["<Control>j"],
            "win.stop": ["Escape"],
            "win.focus-composer": ["<Control>l"],
            "app.quit": ["<Control>q"],
        }
        for action, keys in accels.items():
            self.set_accels_for_action(action, keys)


def main(argv: list[str] | None = None) -> int:
    GLib.set_application_name(APP_NAME)
    app = HarnessApplication()
    return app.run(argv if argv is not None else [sys.argv[0]])
