"""The conversation surface: transcript, streaming and tool cards."""

from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk, Pango

from .icons import icon
from .widgets import (
    ApprovalCard,
    AssistantMessage,
    ContextNotice,
    ErrorBanner,
    ToolCard,
    UserBubble,
    app_icon_image,
)

SUGGESTIONS = [
    ("folder-open", "Explorar o projeto", "Mapeie a estrutura, explique a arquitetura e aponte riscos."),
    ("code", "Implementar algo", "Adicione testes para o módulo principal e faça todos passarem."),
    ("zap", "Corrigir um bug", "Rode os testes, encontre a causa da falha e proponha a correção."),
]


class ChatView(Gtk.Box):
    def __init__(
        self,
        on_prompt: Callable[[str], None],
        on_open_settings: Callable[[], None],
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self._on_prompt = on_prompt
        self._on_open_settings = on_open_settings
        self._assistant: AssistantMessage | None = None
        self._tools: dict[str, ToolCard] = {}
        self._empty_visible = False
        self._notice: ContextNotice | None = None

        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scrolled.set_vexpand(True)
        self.scrolled.set_hexpand(True)
        self.scrolled.add_css_class("chat-scroll")

        self.background = Gtk.Picture()
        self.background.set_can_shrink(True)
        self.background.set_content_fit(Gtk.ContentFit.COVER)
        self.background.set_halign(Gtk.Align.FILL)
        self.background.set_valign(Gtk.Align.FILL)
        self.background.set_hexpand(True)
        self.background.set_vexpand(True)
        self.background.add_css_class("chat-wallpaper")
        self.background.set_visible(False)

        overlay = Gtk.Overlay()
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)
        overlay.set_child(self.background)
        overlay.add_overlay(self.scrolled)

        self.clamp = Adw.Clamp()
        self.clamp.set_maximum_size(840)
        self.clamp.set_tightening_threshold(620)
        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.column.set_margin_top(26)
        self.column.set_margin_bottom(24)
        self.column.set_margin_start(18)
        self.column.set_margin_end(18)
        self.clamp.set_child(self.column)
        self.scrolled.set_child(self.clamp)
        self.append(overlay)

    def set_wallpaper(self, path) -> None:
        """Show the current custom theme's photo behind the conversation."""
        try:
            if path is None:
                self.background.set_filename(None)
                self.background.set_visible(False)
                return
            self.background.set_filename(str(path))
            self.background.set_visible(True)
        except Exception:
            self.background.set_visible(False)

    # ------------------------------------------------------------- utilities
    def clear(self) -> None:
        child = self.column.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.column.remove(child)
            child = nxt
        self._assistant = None
        self._tools.clear()
        self._empty_visible = False
        self._notice = None

    def scroll_bottom(self) -> None:
        adjustment = self.scrolled.get_vadjustment()

        def jump() -> bool:
            adjustment.set_value(max(0.0, adjustment.get_upper() - adjustment.get_page_size()))
            return False

        GLib.idle_add(jump)

    # ----------------------------------------------------------- empty state
    def show_empty(self, has_key: bool) -> None:
        self.clear()
        self._empty_visible = True
        wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        wrap.set_valign(Gtk.Align.CENTER)
        wrap.set_vexpand(True)
        wrap.set_margin_top(40)
        wrap.set_margin_bottom(40)

        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        hero.set_halign(Gtk.Align.CENTER)
        logo = app_icon_image(86)
        logo.set_halign(Gtk.Align.CENTER)
        hero.append(logo)
        title = Gtk.Label(label="The Harness")
        title.add_css_class("empty-title")
        title.set_halign(Gtk.Align.CENTER)
        hero.append(title)
        subtitle = Gtk.Label(
            label="Seu runtime de agentes. Escolha uma pasta, conecte um modelo e peça."
        )
        subtitle.add_css_class("empty-sub")
        subtitle.set_halign(Gtk.Align.CENTER)
        subtitle.set_wrap(True)
        subtitle.set_justify(Gtk.Justification.CENTER)
        hero.append(subtitle)
        wrap.append(hero)

        if not has_key:
            warning = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            warning.add_css_class("card")
            warning.set_margin_start(40)
            warning.set_margin_end(40)
            warning.set_margin_top(4)
            warning.set_margin_bottom(2)
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            inner.set_margin_top(12)
            inner.set_margin_bottom(12)
            inner.set_margin_start(14)
            inner.set_margin_end(14)
            key = icon("key-round", 18, "white")
            key.set_valign(Gtk.Align.CENTER)
            inner.append(key)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            text.set_hexpand(True)
            line = Gtk.Label(label="Nenhum provedor conectado")
            line.add_css_class("suggestion-title")
            line.set_xalign(0.0)
            text.append(line)
            sub = Gtk.Label(label="Adicione uma base URL, uma API key e um modelo para começar.")
            sub.add_css_class("suggestion-sub")
            sub.set_xalign(0.0)
            sub.set_wrap(True)
            text.append(sub)
            inner.append(text)
            button = Gtk.Button(label="Abrir ajustes")
            button.add_css_class("suggested-action")
            button.connect("clicked", lambda _b: self._on_open_settings())
            inner.append(button)
            warning.append(inner)
            wrap.append(warning)

        grid = Gtk.Grid()
        grid.set_column_homogeneous(True)
        grid.set_column_spacing(10)
        grid.set_row_spacing(10)
        grid.set_margin_top(10)
        grid.set_margin_start(14)
        grid.set_margin_end(14)
        for index, (icon_name, title_text, prompt) in enumerate(SUGGESTIONS):
            card = self._suggestion(icon_name, title_text, prompt)
            grid.attach(card, index, 0, 1, 1)
        wrap.append(grid)

        self.column.append(wrap)

    def _suggestion(self, icon_name: str, title: str, prompt: str) -> Gtk.Button:
        button = Gtk.Button()
        button.add_css_class("suggestion")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        image = icon(icon_name, 15, "accent")
        top.append(image)
        label = Gtk.Label(label=title)
        label.add_css_class("suggestion-title")
        label.set_xalign(0.0)
        top.append(label)
        box.append(top)
        sub = Gtk.Label(label=prompt)
        sub.add_css_class("suggestion-sub")
        sub.set_wrap(True)
        sub.set_xalign(0.0)
        sub.set_lines(2)
        sub.set_ellipsize(Pango.EllipsizeMode.END)
        box.append(sub)
        button.set_child(box)
        button.connect("clicked", lambda _b: self._on_prompt(prompt))
        return button

    # ------------------------------------------------------------- sessions
    def render_session(self, session: dict[str, Any]) -> None:
        self.clear()
        self._empty_visible = False
        tool_cards: dict[str, ToolCard] = {}
        for message in session.get("messages", []):
            role = message.get("role")
            if role == "user":
                self.column.append(UserBubble(str(message.get("content") or "")))
            elif role == "assistant":
                content = str(message.get("content") or "")
                if content.strip():
                    view = AssistantMessage()
                    view.finish(content)
                    self.column.append(view)
                for call in message.get("tool_calls") or []:
                    function = call.get("function") or {}
                    card = ToolCard(
                        str(function.get("name") or ""),
                        function.get("arguments") or "{}",
                        str(call.get("id") or ""),
                    )
                    tool_cards[str(call.get("id") or "")] = card
                    self.column.append(card)
            elif role == "tool":
                card = tool_cards.get(str(message.get("tool_call_id") or ""))
                if card is None:
                    continue
                output = str(message.get("content") or "")
                ok = not output.startswith("ERRO") and not output.startswith("Permissão negada")
                card.set_output(ok, output)
        self.scroll_bottom()

    # --------------------------------------------------------------- events
    def start_conversation(self) -> None:
        if self._empty_visible:
            self.clear()

    def append_user(self, text: str, timestamp: float | None = None) -> None:
        self.start_conversation()
        self.column.append(UserBubble(text, timestamp))
        self.scroll_bottom()

    def begin_run(self) -> None:
        self._assistant = None

    def assistant_start(self) -> None:
        self._assistant = AssistantMessage()
        self.column.append(self._assistant)
        self.scroll_bottom()

    def assistant_delta(self, text: str) -> None:
        if self._assistant is None:
            self.assistant_start()
        self._assistant.append_text(text)
        self.scroll_bottom()

    def assistant_done(self, message: dict[str, Any]) -> None:
        if self._assistant is None:
            self.assistant_start()
        self._assistant.finish(str(message.get("content") or ""))
        self._assistant = None
        self.scroll_bottom()

    def tool_start(self, call: dict[str, Any]) -> ToolCard:
        card = ToolCard(
            str(call.get("name") or ""),
            call.get("arguments") or "{}",
            str(call.get("id") or ""),
        )
        self._tools[str(call.get("id") or "")] = card
        self.column.append(card)
        self.scroll_bottom()
        return card

    def tool_end(self, event: dict[str, Any]) -> None:
        card = self._tools.get(str(event.get("id") or ""))
        if card is not None:
            card.set_output(
                bool(event.get("ok")),
                str(event.get("output") or ""),
                float(event.get("duration") or 0.0),
            )
        self.scroll_bottom()

    def approval_request(self, call: dict[str, Any], resolve: Callable[[str], None], remember: bool = True) -> None:
        card = ApprovalCard(
            str(call.get("name") or ""),
            call.get("arguments") or "{}",
            resolve,
            remember=remember,
        )
        self.column.append(card)
        self.scroll_bottom()

    def error(self, message: str) -> None:
        self.column.append(ErrorBanner(message))
        self.scroll_bottom()

    def context_notice(self, title: str, detail: str = "") -> None:
        """Add or update the context note; repeated events of the same kind update it."""
        if (
            self._notice is not None
            and self._notice.get_parent() is self.column
            and self._notice.title_text == title
        ):
            self._notice.update(title, detail)
        else:
            self._notice = ContextNotice(title, detail)
            self.column.append(self._notice)
        self.scroll_bottom()
