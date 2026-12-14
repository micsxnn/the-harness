"""The message composer: multiline entry, send/stop, plan toggle and access mode."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk

from ..core.context import format_usage
from .icons import icon

APPROVAL_LABELS = {
    "ask": "Perguntar",
    "auto": "Automático",
    "full": "Acesso total",
}
APPROVAL_HINTS = {
    "ask": "Pede permissão antes de alterar arquivos ou rodar comandos.",
    "auto": "Executa tudo dentro do workspace sem perguntar.",
    "full": "Também libera caminhos fora do workspace, com confirmação.",
}
APPROVAL_ORDER = ["ask", "auto", "full"]


class Composer(Gtk.Box):
    def __init__(
        self,
        on_send: Callable[[str], None],
        on_stop: Callable[[], None],
        on_approval_change: Callable[[str], None],
        approval: str = "ask",
        on_plan_change: Callable[[bool], None] | None = None,
        plan: bool = False,
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._on_send = on_send
        self._on_stop = on_stop
        self._on_approval_change = on_approval_change
        self._on_plan_change = on_plan_change or (lambda _plan: None)
        self._running = False
        self._approval = approval if approval in APPROVAL_LABELS else "ask"
        self._plan = bool(plan)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        frame.add_css_class("composer-frame")
        self.append(frame)

        overlay = Gtk.Overlay()
        self.textview = Gtk.TextView()
        self.textview.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.textview.set_accepts_tab(False)
        self.textview.set_top_margin(3)
        self.textview.set_bottom_margin(3)
        self.textview.set_left_margin(2)
        self.textview.set_right_margin(2)
        self.textview.set_size_request(-1, 26)
        overlay.set_child(self.textview)

        self.placeholder = Gtk.Label(label="Pergunte, planeje ou execute…")
        self.placeholder.add_css_class("composer-placeholder")
        self.placeholder.set_halign(Gtk.Align.START)
        self.placeholder.set_valign(Gtk.Align.START)
        self.placeholder.set_margin_start(4)
        self.placeholder.set_margin_top(3)
        self.placeholder.set_can_target(False)
        overlay.add_overlay(self.placeholder)
        frame.append(overlay)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hint = Gtk.Label(label="Enter envia · Shift+Enter quebra linha")
        hint.add_css_class("composer-hint")
        hint.set_xalign(0.0)
        hint.set_hexpand(True)
        hint.set_valign(Gtk.Align.CENTER)
        footer.append(hint)

        self.usage_label = Gtk.Label(label="")
        self.usage_label.add_css_class("composer-hint")
        self.usage_label.add_css_class("usage-hint")
        self.usage_label.set_tooltip_text(
            "Contexto enviado na última chamada, comparado ao orçamento do provedor"
        )
        self.usage_icon = icon("alert-circle", 11, "warning")
        self.usage_icon.set_visible(False)
        self.usage_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.usage_box.add_css_class("usage-box")
        self.usage_box.append(self.usage_icon)
        self.usage_box.append(self.usage_label)
        self.usage_box.set_visible(False)
        self.usage_box.set_valign(Gtk.Align.CENTER)
        footer.append(self.usage_box)

        self.plan_button = Gtk.ToggleButton()
        self.plan_button.add_css_class("pill")
        self.plan_button.set_tooltip_text(
            "Modo plano: o agente só investiga e propõe um plano, sem alterar nada"
        )
        plan_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        plan_content.append(icon("list-tree", 13, "secondary"))
        plan_content.append(Gtk.Label(label="Plano"))
        self.plan_button.set_child(plan_content)
        self.plan_button.set_active(self._plan)
        self.plan_button.set_valign(Gtk.Align.CENTER)
        self.plan_button.connect("toggled", self._on_plan_toggled)
        footer.append(self.plan_button)

        self.approval_button = Gtk.MenuButton()
        self.approval_button.add_css_class("pill")
        self.approval_button.set_tooltip_text(
            "Nível de acesso: perguntar, automático ou acesso total"
        )
        approval_content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        self.approval_label = Gtk.Label(label="")
        approval_content.append(self.approval_label)
        approval_content.append(icon("chevron-down", 11, "secondary"))
        self.approval_button.set_child(approval_content)
        self._approval_checks: dict[str, Gtk.Image] = {}
        self._approval_popover = self._build_approval_popover()
        self.approval_button.set_popover(self._approval_popover)
        self.approval_button.set_valign(Gtk.Align.CENTER)
        footer.append(self.approval_button)
        self._sync_approval()

        self.send_button = Gtk.Button()
        self.send_button.add_css_class("send-button")
        self.send_button.set_size_request(34, 34)
        self.send_button.set_valign(Gtk.Align.CENTER)
        self.send_button.set_halign(Gtk.Align.CENTER)
        self.send_button.set_tooltip_text("Enviar (Enter)")
        self.send_button.connect("clicked", self._on_send_clicked)
        footer.append(self.send_button)

        frame.append(footer)

        buffer = self.textview.get_buffer()
        buffer.connect("changed", self._on_changed)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.textview.add_controller(keys)
        self._sync_send_button()

    # ------------------------------------------------------------- behaviour
    def text(self) -> str:
        buffer = self.textview.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), True)

    def set_text(self, value: str) -> None:
        self.textview.get_buffer().set_text(value)
        self.textview.grab_focus()

    def clear(self) -> None:
        self.textview.get_buffer().set_text("")

    def focus(self) -> None:
        self.textview.grab_focus()

    def set_running(self, running: bool) -> None:
        self._running = running
        self._sync_send_button()
        self.textview.set_editable(not running)

    def set_approval(self, mode: str) -> None:
        self._approval = mode if mode in APPROVAL_LABELS else "ask"
        self._sync_approval()

    def _sync_approval(self) -> None:
        self.approval_label.set_text(APPROVAL_LABELS[self._approval])
        for value, check in self._approval_checks.items():
            check.set_visible(value == self._approval)

    def set_plan(self, plan: bool) -> None:
        self._plan = bool(plan)
        if self.plan_button.get_active() != self._plan:
            self.plan_button.set_active(self._plan)

    def set_usage(self, used: int, budget: int) -> None:
        label, warn = format_usage(used, budget)
        self.usage_label.set_text(label)
        self.usage_box.set_visible(bool(label))
        self.usage_icon.set_visible(warn)
        if warn:
            self.usage_label.add_css_class("usage-warn")
        else:
            self.usage_label.remove_css_class("usage-warn")

    def clear_usage(self) -> None:
        self.usage_label.set_text("")
        self.usage_box.set_visible(False)
        self.usage_icon.set_visible(False)
        self.usage_label.remove_css_class("usage-warn")

    def _build_approval_popover(self) -> Gtk.Popover:
        popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        box.set_size_request(310, -1)
        for value in APPROVAL_ORDER:
            row = Gtk.Button()
            row.add_css_class("flat")
            row.add_css_class("menu-row")
            content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
            content.set_margin_top(3)
            content.set_margin_bottom(3)
            check = icon("check", 14, "accent")
            check.set_visible(value == self._approval)
            self._approval_checks[value] = check
            content.append(check)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            text.set_hexpand(True)
            title = Gtk.Label(label=APPROVAL_LABELS[value], xalign=0)
            title.add_css_class("menu-title")
            text.append(title)
            hint = Gtk.Label(label=APPROVAL_HINTS[value], xalign=0)
            hint.add_css_class("menu-sub")
            hint.set_wrap(True)
            text.append(hint)
            content.append(text)
            row.set_child(content)
            row.connect("clicked", lambda _b, mode=value: self._choose_approval(mode))
            box.append(row)
        popover.set_child(box)
        return popover

    def _choose_approval(self, mode: str) -> None:
        self.set_approval(mode)
        self._on_approval_change(self._approval)
        self._approval_popover.popdown()

    def _on_plan_toggled(self, button: Gtk.ToggleButton) -> None:
        plan = button.get_active()
        if plan == self._plan:
            return
        self._plan = plan
        self._on_plan_change(plan)

    def _sync_send_button(self) -> None:
        if self._running:
            self.send_button.set_child(icon("square", 12))
            self.send_button.add_css_class("stop-button")
            self.send_button.set_tooltip_text("Parar (Esc)")
        else:
            self.send_button.set_child(icon("arrow-up", 16))
            self.send_button.remove_css_class("stop-button")
            self.send_button.set_tooltip_text("Enviar (Enter)")

    def _on_send_clicked(self, _button: Gtk.Button) -> None:
        if self._running:
            self._on_stop()
            return
        self._submit()

    def _submit(self) -> None:
        value = self.text().strip()
        if not value:
            return
        self._on_send(value)
        self.clear()

    def _on_changed(self, _buffer: Gtk.TextBuffer) -> None:
        buffer = self.textview.get_buffer()
        empty = buffer.get_char_count() == 0
        self.placeholder.set_visible(empty)
        lines = max(1, buffer.get_line_count())
        height = min(148, 26 + (lines - 1) * 21)
        self.textview.set_size_request(-1, max(26, height))

    def _on_key(self, _controller, keyval, _keycode, state) -> bool:
        if keyval not in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            return False
        if state & Gdk.ModifierType.SHIFT_MASK:
            return False
        if self._running:
            return True
        self._submit()
        return True
