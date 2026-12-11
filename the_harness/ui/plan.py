"""Pinned task plan, fed by the agent's `todo` tool."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango

from ..core.plan import plan_progress
from .icons import icon

MAX_ROWS = 7

_STATUS_COLORS = {"completed": "success", "in_progress": "accent", "pending": "tertiary"}

_STATUS_ICONS = {
    "completed": ("check", "plan-item-done"),
    "in_progress": ("loader-circle", "plan-item-active"),
    "pending": ("square", "plan-item-pending"),
}


class PlanPanel(Gtk.Box):
    """Shows the newest completed plan for the current run.

    The agent sends the whole list on every `todo` call, so the panel simply
    replaces its contents; an empty list hides it.
    """

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.add_css_class("plan-card")
        self.set_visible(False)

        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        head.append(icon("list-tree", 14, "secondary"))
        title = Gtk.Label(label="PLANO")
        title.add_css_class("plan-title")
        title.set_xalign(0.0)
        title.set_hexpand(True)
        head.append(title)
        self.count = Gtk.Label(label="")
        self.count.add_css_class("plan-count")
        head.append(self.count)
        self.append(head)

        self.items_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.append(self.items_box)

    def clear(self) -> None:
        self.set_plan([])

    def set_plan(self, items: list[dict[str, str]] | None) -> None:
        child = self.items_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.items_box.remove(child)
            child = nxt
        if not items:
            self.set_visible(False)
            return
        done, total = plan_progress(items)
        self.count.set_text(f"{done}/{total}")
        for item in items[:MAX_ROWS]:
            self.items_box.append(self._row(item))
        if total > MAX_ROWS:
            more = Gtk.Label(label=f"+{total - MAX_ROWS} item(ns)")
            more.add_css_class("plan-more")
            more.set_xalign(0.0)
            self.items_box.append(more)
        self.set_visible(True)

    @staticmethod
    def _row(item: dict[str, str]) -> Gtk.Box:
        status = item.get("status") or "pending"
        icon_name, css = _STATUS_ICONS.get(status, _STATUS_ICONS["pending"])
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        row.add_css_class("plan-item")
        row.add_css_class(css)
        image = icon(icon_name, 13, _STATUS_COLORS.get(status, "tertiary"))
        image.set_valign(Gtk.Align.START)
        row.append(image)
        label = Gtk.Label(label=item.get("content") or "")
        label.add_css_class("plan-item-label")
        label.set_xalign(0.0)
        label.set_hexpand(True)
        label.set_wrap(True)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_tooltip_text(item.get("content") or "")
        row.append(label)
        return row
