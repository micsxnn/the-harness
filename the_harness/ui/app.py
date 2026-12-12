"""GTK application entry point."""

from __future__ import annotations

import os
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from ..config import Config
from ..core.sessions import SessionStore
from ..version import APP_ID, APP_NAME
from .icons import register_icons
from .theme import ThemeManager
from .window import HarnessWindow


class HarnessApplication(Adw.Application):
    def __init__(self):
        flags = Gio.ApplicationFlags.DEFAULT_FLAGS
        if os.environ.get("HARNESS_ALLOW_MULTIPLE") == "1":
            flags = Gio.ApplicationFlags.NON_UNIQUE
        super().__init__(application_id=APP_ID, flags=flags)
        self.window: HarnessWindow | None = None

    def do_activate(self) -> None:
        if self.window is not None:
            self.window.present()
            return
        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.set_property("gtk-theme-name", "Adwaita")
        register_icons()
        config = Config.load()
        theme = ThemeManager(Gdk.Display.get_default())
        theme.apply(config.theme)
        store = SessionStore()
        self.window = HarnessWindow(self, config, store, theme)
        self.window.present()
        self._install_actions()

        autoquit = os.environ.get("HARNESS_AUTOQUIT")
        if autoquit:
            try:
                GLib.timeout_add(int(float(autoquit) * 1000), self._quit)
            except ValueError:
                pass

    def _quit(self) -> bool:
        self.quit()
        return False

    def _install_actions(self) -> None:
        actions = {
            "new-session": (self._new_session, ["<Control>n"]),
            "settings": (self._open_settings, ["<Control>comma"]),
            "toggle-sidebar": (self._toggle_sidebar, ["<Control>b"]),
            "toggle-workspace": (self._toggle_workspace, ["<Control>j"]),
            "stop": (self._stop, ["Escape"]),
            "focus-composer": (self._focus_composer, ["<Control>l"]),
        }
        for name, (callback, accels) in actions.items():
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, cb=callback: cb())
            self.add_action(action)
            self.set_accels_for_action(f"app.{name}", accels)

    def _new_session(self) -> None:
        if self.window:
            self.window.new_session()

    def _open_settings(self) -> None:
        if self.window:
            self.window.open_settings()

    def _toggle_sidebar(self) -> None:
        if self.window:
            self.window.toggle_sidebar()

    def _toggle_workspace(self) -> None:
        if self.window:
            self.window.toggle_workspace_panel()

    def _stop(self) -> None:
        if self.window:
            self.window.stop()

    def _focus_composer(self) -> None:
        if self.window:
            self.window.composer.focus()


def main(argv: list[str] | None = None) -> int:
    app = HarnessApplication()
    app.run(argv or [sys.argv[0]])
    return 0
