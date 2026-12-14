"""Small, dependency-free Markdown renderer for the chat transcript."""

from __future__ import annotations

import re
from html import escape

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

from .icons import icon

FENCE_RE = re.compile(r"^```([\w+.-]*)\s*$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
BULLET_RE = re.compile(r"^\s*[-*+]\s+(.*)$")
ORDERED_RE = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")
RULE_RE = re.compile(r"^\s*([-*_])\s*(?:\1\s*){2,}$")


def _inline(text: str) -> str:
    stash: list[str] = []

    def hold(markup: str) -> str:
        stash.append(markup)
        return f"\x00{len(stash) - 1}\x00"

    def code(match: re.Match[str]) -> str:
        return hold(f'<span font_family="monospace">{escape(match.group(1))}</span>')

    text = re.sub(r"`([^`\n]+)`", code, text)

    def link(match: re.Match[str]) -> str:
        label = escape(match.group(1))
        url = escape(match.group(2), quote=True)
        return hold(f'<a href="{url}">{label}</a>')

    text = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", link, text)
    text = escape(text)
    text = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", text)
    text = re.sub(r"~~([^~\n]+)~~", r"<s>\1</s>", text)

    for index, markup in enumerate(stash):
        text = text.replace(f"\x00{index}\x00", markup)
    return text


def _open_uri(label: Gtk.Label, uri: str) -> None:
    try:
        Gio.AppInfo.launch_default_for_uri(uri, None)
    except GLib.Error:
        pass


class MarkdownView(Gtk.Box):
    def __init__(self, text: str = ""):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.set_text(text)

    def set_text(self, text: str) -> None:
        child = self.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.remove(child)
            child = nxt
        for block in self._blocks(text or ""):
            self.append(block)

    # ---------------------------------------------------------------- blocks
    def _blocks(self, text: str) -> list[Gtk.Widget]:
        widgets: list[Gtk.Widget] = []
        lines = text.replace("\r\n", "\n").split("\n")
        index = 0
        while index < len(lines):
            line = lines[index]
            if not line.strip():
                index += 1
                continue

            fence = FENCE_RE.match(line.strip())
            if fence:
                language = fence.group(1) or "code"
                index += 1
                code_lines = []
                while index < len(lines) and not lines[index].strip().startswith("```"):
                    code_lines.append(lines[index])
                    index += 1
                index += 1
                widgets.append(self._code_block("\n".join(code_lines), language))
                continue

            heading = HEADING_RE.match(line)
            if heading:
                level = len(heading.group(1))
                label = self._label(heading.group(2), rich=True)
                label.add_css_class(f"md-h{min(level, 3)}")
                widgets.append(label)
                index += 1
                continue

            if RULE_RE.match(line):
                widgets.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
                index += 1
                continue

            if line.lstrip().startswith(">"):
                quote = []
                while index < len(lines) and lines[index].lstrip().startswith(">"):
                    quote.append(re.sub(r"^\s*>\s?", "", lines[index]))
                    index += 1
                widgets.append(self._quote("\n".join(quote)))
                continue

            if BULLET_RE.match(line) or ORDERED_RE.match(line):
                ordered = bool(ORDERED_RE.match(line))
                rows = []
                while index < len(lines) and (
                    BULLET_RE.match(lines[index]) or ORDERED_RE.match(lines[index])
                ):
                    current = lines[index]
                    if ordered:
                        match = ORDERED_RE.match(current)
                        marker, body = (match.group(1) + ".", match.group(2)) if match else ("•", current)
                    else:
                        match = BULLET_RE.match(current)
                        marker, body = ("•", match.group(1)) if match else ("•", current)
                    rows.append((marker, body))
                    index += 1
                widgets.append(self._list(rows))
                continue

            paragraph = [line]
            index += 1
            while index < len(lines) and lines[index].strip():
                nxt = lines[index]
                if (
                    FENCE_RE.match(nxt.strip())
                    or HEADING_RE.match(nxt)
                    or BULLET_RE.match(nxt)
                    or ORDERED_RE.match(nxt)
                    or RULE_RE.match(nxt)
                    or nxt.lstrip().startswith(">")
                ):
                    break
                paragraph.append(nxt)
                index += 1
            widgets.append(self._label("\n".join(paragraph), rich=True))
        return widgets

    def _label(self, text: str, rich: bool = False) -> Gtk.Label:
        label = Gtk.Label()
        if rich:
            label.set_markup(_inline(text))
        else:
            label.set_text(text)
        label.set_wrap(True)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_selectable(True)
        label.set_xalign(0.0)
        label.set_vexpand(False)
        label.add_css_class("assistant-body")
        label.connect("activate-link", _open_uri)
        return label

    def _quote(self, text: str) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bar = Gtk.Box()
        bar.set_size_request(3, -1)
        bar.add_css_class("quote-bar")
        box.append(bar)
        box.append(self._label(text, rich=True))
        return box

    def _list(self, rows: list[tuple[str, str]]) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        for marker, body in rows:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            bullet = Gtk.Label(label=marker)
            bullet.set_xalign(1.0)
            bullet.set_size_request(22, -1)
            bullet.add_css_class("assistant-body")
            bullet.add_css_class("list-marker")
            row.append(bullet)
            content = self._label(body, rich=True)
            content.set_hexpand(True)
            row.append(content)
            box.append(row)
        return box

    def _code_block(self, code: str, language: str) -> Gtk.Widget:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.add_css_class("code-card")

        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        head.add_css_class("code-head")
        head.set_margin_start(10)
        head.set_margin_end(4)
        head.set_margin_top(2)
        head.set_margin_bottom(2)
        title = Gtk.Label(label=language)
        title.set_xalign(0)
        title.set_hexpand(True)
        head.append(title)
        copy = Gtk.Button()
        copy.set_child(icon("copy", 13, "secondary"))
        copy.add_css_class("icon-button")
        copy.set_tooltip_text("Copiar código")
        copy.connect("clicked", self._copy, code, copy)
        head.append(copy)
        card.append(head)

        body = Gtk.Label(label=code)
        body.set_wrap(True)
        body.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        body.set_selectable(True)
        body.set_xalign(0)
        body.add_css_class("code-body")
        card.append(body)
        return card

    @staticmethod
    def _copy(_button: Gtk.Button, text: str, button: Gtk.Button) -> None:
        Gdk.Display.get_default().get_clipboard().set(text)
        button.set_child(icon("check", 13, "success"))
        GLib.timeout_add(1200, lambda: (button.set_child(icon("copy", 13, "secondary")), False)[1])
