"""Theme picker: four previews, one click to apply, and a way to ask for more."""

from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gtk, Pango


class ThemePicker(Adw.Window):
    def __init__(self, parent: Gtk.Window, on_more: Callable[[], None]):
        super().__init__(transient_for=parent, modal=True)
        self.set_title("Temas")
        self.set_default_size(780, 480)
        self._on_more = on_more
        self._on_apply: Callable[[str], None] | None = None
        self._themes: list[dict[str, Any]] = []

        header = Adw.HeaderBar()
        title = Adw.WindowTitle(title="Escolha um tema", subtitle="Prévia ao vivo com as cores e o papel de parede")
        header.set_title_widget(title)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        body.set_margin_top(18)
        body.set_margin_bottom(18)
        body.set_margin_start(18)
        body.set_margin_end(18)

        self.grid = Gtk.FlowBox()
        self.grid.set_selection_mode(Gtk.SelectionMode.NONE)
        self.grid.set_max_children_per_line(4)
        self.grid.set_min_children_per_line(1)
        self.grid.set_row_spacing(12)
        self.grid.set_column_spacing(12)
        self.grid.set_hexpand(True)
        body.append(self.grid)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.set_halign(Gtk.Align.END)
        more = Gtk.Button(label="Gerar mais 4")
        more.add_css_class("theme-more")
        more.set_tooltip_text("Pede ao agente novas opções com outras referências")
        more.connect("clicked", self._more_clicked)
        footer.append(more)
        close = Gtk.Button(label="Fechar")
        close.connect("clicked", lambda _b: self.close())
        footer.append(close)
        body.append(footer)

        shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        shell.append(header)
        shell.append(body)
        self.set_content(shell)

    def show_themes(
        self,
        themes: list[dict[str, Any]],
        on_apply: Callable[[str], None],
    ) -> None:
        self._themes = themes
        self._on_apply = on_apply
        child = self.grid.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            self.grid.remove(child)
            child = next_child
        for theme in themes[:6]:
            self.grid.append(self._card(theme))
        self.present()

    def _card(self, theme: dict[str, Any]) -> Gtk.Widget:
        theme_id = str(theme.get("id") or "")
        palette = theme.get("colors") or {}
        css_id = "".join(char if char.isalnum() else "-" for char in theme_id) or "tema"
        provider = Gtk.CssProvider()
        provider.load_from_data(
            "\n".join(
                [
                    f".mock-{css_id} {{ background: {palette.get('content', '#ffffff')}; }}",
                    f".mock-{css_id} .theme-mock-bar {{ background: {palette.get('chrome', '#eeeeee')}; }}",
                    f".mock-{css_id} .theme-mock-line {{ background: {palette.get('secondary', '#888888')}; }}",
                    f".mock-{css_id} .theme-mock-bubble {{ background: {palette.get('user_bubble', '#0a84ff')}; }}",
                ]
            )
        )
        display = self.get_display()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
            )

        button = Gtk.Button()
        button.add_css_class("theme-card")
        button.set_tooltip_text(theme.get("description") or theme.get("name") or "")
        button.connect("clicked", lambda _b, tid=theme_id: self._apply(tid))
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        mock = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        mock.add_css_class("theme-mock")
        mock.add_css_class(f"mock-{css_id}")
        bar = Gtk.Box()
        bar.add_css_class("theme-mock-bar")
        bar.set_size_request(-1, 10)
        mock.append(bar)
        for width in (0.9, 0.72, 0.82):
            line = Gtk.Box()
            line.add_css_class("theme-mock-line")
            line.set_size_request(int(110 * width), 4)
            line.set_halign(Gtk.Align.START)
            mock.append(line)
        bubble = Gtk.Box()
        bubble.add_css_class("theme-mock-bubble")
        bubble.set_size_request(62, 13)
        bubble.set_halign(Gtk.Align.END)
        mock.append(bubble)
        card.append(mock)

        name = Gtk.Label(label=str(theme.get("name") or "Tema"))
        name.add_css_class("theme-name")
        name.set_halign(Gtk.Align.START)
        name.set_ellipsize(Pango.EllipsizeMode.END)
        card.append(name)

        description = Gtk.Label(label=str(theme.get("description") or "Personalizado"))
        description.add_css_class("theme-desc")
        description.set_halign(Gtk.Align.START)
        description.set_ellipsize(Pango.EllipsizeMode.END)
        description.set_lines(2)
        description.set_wrap(True)
        card.append(description)

        button.set_child(card)
        return button

    def _apply(self, theme_id: str) -> None:
        if self._on_apply is not None:
            self._on_apply(theme_id)
        self.close()

    def _more_clicked(self, _button: Gtk.Button) -> None:
        self.close()
        self._on_more()
