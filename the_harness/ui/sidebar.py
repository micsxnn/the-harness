"""Session sidebar with search, selection and a small context menu."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango

from ..version import APP_VERSION
from .icons import icon
from .widgets import app_mark, format_when, section_label


class Sidebar(Gtk.Box):
    def __init__(
        self,
        on_select: Callable[[str], None],
        on_new: Callable[[], None],
        on_rename: Callable[[str], None],
        on_delete: Callable[[str], None],
        on_workspace: Callable[[], None],
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.add_css_class("sidebar")
        self.set_size_request(258, -1)
        self.set_hexpand(False)
        self._on_select = on_select
        self._on_new = on_new
        self._on_rename = on_rename
        self._on_delete = on_delete
        self._on_workspace = on_workspace
        self._sessions: list[dict[str, Any]] = []
        self._active_id: str | None = None
        self._filter = ""

        # brand -----------------------------------------------------------
        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        brand.set_margin_top(12)
        brand.set_margin_bottom(10)
        brand.set_margin_start(12)
        brand.set_margin_end(8)
        brand.append(app_mark(22))
        name = Gtk.Label(label="The Harness")
        name.add_css_class("brand-name")
        name.set_xalign(0.0)
        name.set_hexpand(True)
        brand.append(name)
        version = Gtk.Label(label=APP_VERSION)
        version.add_css_class("badge")
        brand.append(version)
        self.append(brand)

        # new chat + search ----------------------------------------------
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        actions.set_margin_start(12)
        actions.set_margin_end(12)
        new_button = Gtk.Button()
        new_button.add_css_class("secondary-button")
        new_button.set_child(self._new_content())
        new_button.connect("clicked", lambda _b: self._on_new())
        actions.append(new_button)
        self.append(actions)

        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text("Buscar sessões")
        self.search.set_width_chars(16)
        self.search.set_max_width_chars(20)
        self.search.set_margin_top(8)
        self.search.set_margin_start(12)
        self.search.set_margin_end(12)
        self.search.connect("search-changed", self._on_search)
        self.append(self.search)

        # session list ----------------------------------------------------
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header.set_margin_top(14)
        header.set_margin_bottom(4)
        header.set_margin_start(14)
        header.set_margin_end(14)
        title = section_label("Sessões")
        title.set_hexpand(True)
        header.append(title)
        self.count = Gtk.Label(label="0")
        self.count.add_css_class("badge")
        header.append(self.count)
        self.append(header)

        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scrolled.set_vexpand(True)
        self.listbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.listbox.set_margin_start(8)
        self.listbox.set_margin_end(8)
        self.listbox.set_margin_bottom(8)
        self.scrolled.set_child(self.listbox)
        self.append(self.scrolled)

        # footer ----------------------------------------------------------
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        footer.add_css_class("sidebar-footer")
        self.workspace_button = Gtk.Button()
        self.workspace_button.add_css_class("workspace-pill")
        self.workspace_button.set_hexpand(True)
        self.workspace_button.set_tooltip_text("Escolher workspace")
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        inner.append(icon("folder", 15, "secondary"))
        self.workspace_label = Gtk.Label(label="workspace")
        self.workspace_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.workspace_label.set_max_width_chars(22)
        self.workspace_label.set_xalign(0.0)
        inner.append(self.workspace_label)
        self.workspace_button.set_child(inner)
        self.workspace_button.connect("clicked", lambda _b: self._on_workspace())
        footer.append(self.workspace_button)
        self.append(footer)

    @staticmethod
    def _new_content() -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        box.append(icon("plus", 14, "white"))
        label = Gtk.Label(label="Nova sessão")
        box.append(label)
        return box

    # --------------------------------------------------------------- public
    def set_workspace(self, path: str) -> None:
        name = Path(path).name or path
        self.workspace_label.set_text(name)
        self.workspace_button.set_tooltip_text(str(path))

    def set_sessions(self, sessions: list[dict[str, Any]], active_id: str | None) -> None:
        self._sessions = sessions
        self._active_id = active_id
        self._rebuild()

    def set_active(self, session_id: str | None) -> None:
        self._active_id = session_id
        self._rebuild(scroll=False)

    # -------------------------------------------------------------- internal
    def _on_search(self, entry: Gtk.SearchEntry) -> None:
        self._filter = entry.get_text().strip().lower()
        self._rebuild()

    def _rebuild(self, scroll: bool = True) -> None:
        child = self.listbox.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.listbox.remove(child)
            child = nxt

        visible = [
            item
            for item in self._sessions
            if not self._filter
            or self._filter in (item.get("title") or "").lower()
            or self._filter in (item.get("workspace") or "").lower()
        ]
        self.count.set_text(str(len(visible)))
        if not visible:
            empty = Gtk.Label(label="Nenhuma sessão")
            empty.add_css_class("settings-hint")
            empty.set_margin_top(10)
            self.listbox.append(empty)
            return

        for item in visible:
            self.listbox.append(self._row(item))

    def _row(self, item: dict[str, Any]) -> Gtk.Button:
        row = Gtk.Button()
        row.add_css_class("sidebar-row")
        if item["id"] == self._active_id:
            row.add_css_class("selected")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        image = icon("message-square", 14, "secondary")
        image.set_valign(Gtk.Align.CENTER)
        box.append(image)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.set_hexpand(True)
        title = Gtk.Label(label=item.get("title") or "Nova sessão")
        title.add_css_class("sidebar-title")
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.set_max_width_chars(21)
        title.set_xalign(0.0)
        text.append(title)
        details = []
        if item.get("updated"):
            details.append(format_when(float(item["updated"])))
        if item.get("model"):
            details.append(str(item["model"]).split("/")[-1])
        sub = Gtk.Label(label="  ·  ".join(details) or "—")
        sub.add_css_class("sidebar-sub")
        sub.set_ellipsize(Pango.EllipsizeMode.END)
        sub.set_max_width_chars(24)
        sub.set_xalign(0.0)
        text.append(sub)
        box.append(text)
        row.set_child(box)
        row.connect("clicked", lambda _b: self._on_select(item["id"]))

        gesture = Gtk.GestureClick()
        gesture.set_button(3)
        gesture.connect("pressed", lambda _g, _n, _x, _y: self._context_menu(row, item))
        row.add_controller(gesture)
        return row

    def _context_menu(self, row: Gtk.Widget, item: dict[str, Any]) -> None:
        popover = Gtk.Popover()
        popover.set_parent(row)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        rename = Gtk.Button(label="Renomear…")
        rename.add_css_class("menu-row")
        rename.set_halign(Gtk.Align.FILL)
        rename.connect("clicked", lambda _b: (popover.popdown(), self._on_rename(item["id"])))
        remove = Gtk.Button(label="Apagar sessão")
        remove.add_css_class("menu-row")
        remove.set_halign(Gtk.Align.FILL)
        remove.connect("clicked", lambda _b: (popover.popdown(), self._on_delete(item["id"])))
        box.append(rename)
        box.append(remove)
        popover.set_child(box)
        popover.connect("closed", lambda widget: widget.unparent())
        popover.popup()
