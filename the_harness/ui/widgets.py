"""Reusable pieces of the interface: bubbles, tool cards and small controls."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango

from ..core.tools import tool_summary
from ..paths import resource_path
from .icons import icon, set_icon, tool_icon
from .markdown import MarkdownView


def icon_button(
    name: str,
    tooltip: str | None = None,
    size: int = 16,
    on_click: Callable | None = None,
) -> Gtk.Button:
    button = Gtk.Button()
    button.set_has_frame(False)
    button.set_child(icon(name, size, "white"))
    button.add_css_class("icon-button")
    if tooltip:
        button.set_tooltip_text(tooltip)
    if on_click:
        button.connect("clicked", lambda _b: on_click())
    return button


def section_label(text: str) -> Gtk.Label:
    label = Gtk.Label(label=text.upper())
    label.add_css_class("section-label")
    label.set_xalign(0.0)
    return label


def pill(text: str, icon_name: str | None = None, on_click: Callable | None = None) -> Gtk.Button:
    button = Gtk.Button()
    button.add_css_class("pill")
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    if icon_name:
        box.append(icon(icon_name, 13, "white"))
    label = Gtk.Label(label=text)
    label.set_ellipsize(Pango.EllipsizeMode.END)
    box.append(label)
    button.set_child(box)
    if on_click:
        button.connect("clicked", lambda _b: on_click())
    return button


def format_when(timestamp: float) -> str:
    if not timestamp:
        return ""
    moment = datetime.fromtimestamp(timestamp)
    today = datetime.now()
    if moment.date() == today.date():
        return moment.strftime("%H:%M")
    if (today.date() - moment.date()).days == 1:
        return "ontem"
    if moment.year == today.year:
        return moment.strftime("%d/%m")
    return moment.strftime("%d/%m/%y")


def app_mark(size: int = 20) -> Gtk.Widget:
    box = Gtk.Box()
    box.set_size_request(size, size)
    box.set_valign(Gtk.Align.CENTER)
    box.add_css_class("app-mark")
    path = resource_path("icon.png")
    try:
        image = Gtk.Image.new_from_file(str(path))
        image.set_pixel_size(size)
    except Exception:
        image = icon("starred", max(11, int(size * 0.58)), "accent")
    image.set_halign(Gtk.Align.CENTER)
    image.set_valign(Gtk.Align.CENTER)
    box.append(image)
    return box


class UserBubble(Gtk.Box):
    def __init__(self, text: str, timestamp: float | None = None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.set_halign(Gtk.Align.END)
        bubble = Gtk.Label(label=text)
        bubble.add_css_class("msg-user")
        bubble.set_wrap(True)
        bubble.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        bubble.set_selectable(True)
        # Keep the transcript out of the tab chain: a selectable label that
        # receives initial focus paints its entire text as a selection.
        bubble.set_can_focus(False)
        bubble.set_focus_on_click(False)
        bubble.set_xalign(0.0)
        bubble.set_max_width_chars(56)
        self.append(bubble)
        if timestamp:
            stamp = Gtk.Label(label=format_when(timestamp))
            stamp.add_css_class("msg-time")
            stamp.set_halign(Gtk.Align.END)
            self.append(stamp)


class AssistantMessage(Gtk.Box):
    """One assistant turn. Streams plain text, then swaps in rendered Markdown."""

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        header.append(app_mark(20))
        name = Gtk.Label(label="The Harness")
        name.add_css_class("role-label")
        header.append(name)
        self.append(header)

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.append(self.content)

        self.stream = Gtk.Label(label="")
        self.stream.set_wrap(True)
        self.stream.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.stream.set_selectable(True)
        self.stream.set_xalign(0.0)
        self.stream.add_css_class("assistant-body")
        self.content.append(self.stream)
        self._buffer = ""

    def append_text(self, chunk: str) -> None:
        self._buffer += chunk
        self.stream.set_text(self._buffer)

    def finish(self, text: str | None = None) -> None:
        final = self._buffer if text is None else text
        parent = self.stream.get_parent()
        if parent is self.content:
            self.content.remove(self.stream)
        if final.strip():
            self.content.append(MarkdownView(final))
        else:
            self.set_visible(False)

    @property
    def text(self) -> str:
        return self._buffer


class ToolCard(Gtk.Box):
    def __init__(self, name: str, arguments, call_id: str = ""):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.name = name
        self.call_id = call_id
        self.add_css_class("tool-card")

        header = Gtk.Button()
        header.add_css_class("tool-header")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        icon_image = icon(tool_icon(name), 16, "secondary")
        icon_image.set_valign(Gtk.Align.CENTER)
        row.append(icon_image)
        title = Gtk.Label(label=name)
        title.add_css_class("tool-name")
        row.append(title)
        summary = Gtk.Label(label=tool_summary(name, arguments))
        summary.add_css_class("tool-summary")
        summary.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        summary.set_hexpand(True)
        summary.set_xalign(0.0)
        row.append(summary)
        self.status = icon("loader-circle", 15, "accent")
        self.status.set_pixel_size(15)
        self.status.add_css_class("tool-chevron")
        row.append(self.status)
        self.chevron = icon("chevron-right", 15, "tertiary")
        self.chevron.add_css_class("tool-chevron")
        row.append(self.chevron)
        header.set_child(row)
        header.connect("clicked", self._toggle)
        self.append(header)

        self.revealer = Gtk.Revealer()
        self.revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.revealer.set_transition_duration(160)
        self.revealer.set_reveal_child(False)
        self.append(self.revealer)

    def _toggle(self, _button: Gtk.Button) -> None:
        showing = self.revealer.get_reveal_child()
        self.revealer.set_reveal_child(not showing)
        set_icon(
            self.chevron,
            "chevron-down" if not showing else "chevron-right",
            15,
            "tertiary",
        )

    def set_running(self) -> None:
        set_icon(self.status, "loader-circle", 15, "accent")

    def set_output(self, ok: bool, output: str, duration: float = 0.0) -> None:
        set_icon(self.status, "check" if ok else "alert-circle", 15, "success" if ok else "danger")
        self.status.remove_css_class("tool-status-ok")
        self.status.remove_css_class("tool-status-err")
        self.status.add_css_class("tool-status-ok" if ok else "tool-status-err")

        text = output or "(sem saída)"
        if len(text) > 8000:
            text = text[:7600] + f"\n\n… saída reduzida na interface ({len(output):,} caracteres) …"
        if duration:
            text += f"\n\n· {duration:.1f}s"
        label = Gtk.Label(label=text)
        label.set_wrap(True)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_selectable(True)
        label.set_xalign(0.0)
        label.add_css_class("tool-output")
        self.revealer.set_child(label)
        if not ok or self.name == "bash":
            self.revealer.set_reveal_child(True)
            set_icon(self.chevron, "chevron-down", 15, "tertiary")


class ApprovalCard(Gtk.Box):
    def __init__(self, name: str, arguments, on_decision: Callable[[str], None], remember: bool = True):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.add_css_class("approval-card")
        self._on_decision = on_decision

        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        shield = icon("shield-check", 16, "warning")
        head.append(shield)
        title = Gtk.Label(label=f"Permitir {name}?")
        title.add_css_class("approval-title")
        title.set_xalign(0.0)
        title.set_hexpand(True)
        head.append(title)
        self.append(head)

        command = tool_summary(name, arguments)
        cmd = Gtk.Label(label=command)
        cmd.add_css_class("approval-cmd")
        cmd.set_wrap(True)
        cmd.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        cmd.set_selectable(True)
        cmd.set_xalign(0.0)
        self.append(cmd)

        hint = Gtk.Label(label="O agente quer executar esta ferramenta no seu workspace.")
        hint.add_css_class("settings-hint")
        hint.set_xalign(0.0)
        self.append(hint)

        self.buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.buttons.set_halign(Gtk.Align.END)
        deny = Gtk.Button(label="Negar")
        deny.add_css_class("destructive-action")
        deny.connect("clicked", lambda _b: self._choose("deny"))
        always = Gtk.Button(label="Sempre permitir")
        always.add_css_class("flat")
        always.connect("clicked", lambda _b: self._choose("always"))
        if not remember:
            always.set_sensitive(False)
            always.set_tooltip_text("Comandos encadeados ou com redirecionamento não podem ser lembrados")
        allow = Gtk.Button(label="Permitir")
        allow.add_css_class("suggested-action")
        allow.connect("clicked", lambda _b: self._choose("allow"))
        self.buttons.append(deny)
        self.buttons.append(always)
        self.buttons.append(allow)
        self.append(self.buttons)

    def _choose(self, decision: str) -> None:
        while self.buttons.get_first_child() is not None:
            self.buttons.remove(self.buttons.get_first_child())
        resolved = Gtk.Label(
            label="Negado" if decision == "deny" else "Permitido · executando…"
        )
        resolved.add_css_class("settings-hint")
        resolved.set_halign(Gtk.Align.END)
        self.buttons.append(resolved)
        self._on_decision(decision)


class ContextNotice(Gtk.Box):
    """Quiet inline note when the wire copy was compacted or summarized."""

    def __init__(self, title: str, detail: str = ""):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.add_css_class("context-notice")
        image = icon("info", 15, "secondary")
        image.set_valign(Gtk.Align.START)
        self.append(image)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.set_hexpand(True)
        self.title = Gtk.Label(label=title)
        self.title.add_css_class("context-title")
        self.title.set_xalign(0.0)
        text.append(self.title)
        self.detail = Gtk.Label(label=detail)
        self.detail.add_css_class("settings-hint")
        self.detail.set_xalign(0.0)
        self.detail.set_wrap(True)
        self.detail.set_visible(bool(detail))
        text.append(self.detail)
        self.append(text)
        self.title_text = title

    def update(self, title: str, detail: str = "") -> None:
        self.title_text = title
        self.title.set_text(title)
        self.detail.set_text(detail)
        self.detail.set_visible(bool(detail))


class ErrorBanner(Gtk.Box):
    def __init__(self, message: str):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.add_css_class("error-banner")
        image = icon("alert-circle", 15, "danger")
        self.append(image)
        label = Gtk.Label(label=message)
        label.set_wrap(True)
        label.set_xalign(0.0)
        label.set_selectable(True)
        label.set_hexpand(True)
        self.append(label)


def app_icon_image(size: int = 96) -> Gtk.Image:
    path = resource_path("icon.png")
    image = Gtk.Image.new_from_file(str(path))
    image.set_pixel_size(size)
    return image
