"""Escolha de temas: cartões nativos com prévia das cores e do papel de parede.

O tema personalizado contribui só com o acento e o papel de parede; o resto da
interface continua sendo o Adwaita do sistema. Por isso a prévia é um desenho
discreto (faixas e blocos), não uma miniatura de uma "skin" web.
"""

from __future__ import annotations

import math
import re
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango

Color = tuple[float, float, float, float]

_HEX_RE = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_RGB_RE = re.compile(r"^rgba?\(([^)]*)\)$", re.IGNORECASE)


def parse_color(value: Any, fallback: Color | None = None) -> Color | None:
    """Converte ``#rgb``/``#rrggbb(aa)``/``rgb()``/``rgba()`` em RGBA 0–1."""
    text = str(value or "").strip()
    if not text:
        return fallback
    if text.startswith("#"):
        match = _HEX_RE.match(text)
        if not match:
            return fallback
        raw = match.group(1)
        if len(raw) == 3:
            raw = "".join(char * 2 for char in raw)
        alpha = 1.0
        if len(raw) == 8:
            alpha = int(raw[6:8], 16) / 255
            raw = raw[:6]
        try:
            red, green, blue = (int(raw[index : index + 2], 16) / 255 for index in (0, 2, 4))
        except ValueError:
            return fallback
        return red, green, blue, alpha
    match = _RGB_RE.match(text)
    if not match:
        return fallback
    numbers = re.findall(r"[0-9.]+", match.group(1))
    if len(numbers) < 3:
        return fallback
    try:
        values = [float(number) for number in numbers[:4]]
    except ValueError:
        return fallback
    while len(values) < 4:
        values.append(1.0)
    return (
        min(1.0, max(0.0, values[0] / 255)),
        min(1.0, max(0.0, values[1] / 255)),
        min(1.0, max(0.0, values[2] / 255)),
        min(1.0, max(0.0, values[3])),
    )


def _fade(color: Color, alpha: float) -> Color:
    return color[0], color[1], color[2], color[3] * alpha


def _rounded(ctx, x: float, y: float, width: float, height: float, radius: float) -> None:
    radius = max(0.0, min(radius, width / 2, height / 2))
    if radius <= 0.0:
        ctx.rectangle(x, y, width, height)
        return
    ctx.new_sub_path()
    ctx.arc(x + width - radius, y + radius, radius, -math.pi / 2, 0)
    ctx.arc(x + width - radius, y + height - radius, radius, 0, math.pi / 2)
    ctx.arc(x + radius, y + height - radius, radius, math.pi / 2, math.pi)
    ctx.arc(x + radius, y + radius, radius, math.pi, 3 * math.pi / 2)
    ctx.close_path()


class ThemeSwatch(Gtk.DrawingArea):
    """Prévia de um tema: janela, barra lateral, cartão, acento e balão."""

    def __init__(self, colors: dict[str, Any] | None = None, width: int = 236, height: int = 116):
        super().__init__()
        self._colors: dict[str, Any] = dict(colors or {})
        self.set_content_width(int(width))
        self.set_content_height(int(height))
        self.set_size_request(int(width), int(height))
        self.set_draw_func(self._draw)

    def set_colors(self, colors: dict[str, Any] | None) -> None:
        self._colors = dict(colors or {})
        self.queue_draw()

    # ------------------------------------------------------------------ draw
    def _draw(self, _area: Gtk.DrawingArea, ctx, width: int, height: int) -> None:
        if width <= 1 or height <= 1:
            return
        w = float(width)
        h = float(height)
        colors = self._colors
        # The native app is dark-only. The swatch previews the real surfaces
        # (Adwaita dark) and shows how the record's accent and user bubble sit
        # on top of them.
        window = (0.125, 0.125, 0.135, 1.0)
        content = (0.165, 0.165, 0.175, 1.0)
        chrome = (0.105, 0.105, 0.115, 1.0)
        field = (0.205, 0.205, 0.215, 1.0)
        text = (0.945, 0.945, 0.955, 1.0)
        secondary = (0.62, 0.62, 0.65, 1.0)
        accent = parse_color(colors.get("accent"), (0.35, 0.55, 1.0, 1.0)) or (0.35, 0.55, 1.0, 1.0)
        bubble = parse_color(colors.get("user_bubble"), accent) or accent
        bubble_text = parse_color(colors.get("user_text"), (1.0, 1.0, 1.0, 1.0)) or (1.0, 1.0, 1.0, 1.0)

        _rounded(ctx, 0, 0, w, h, min(14.0, w / 8, h / 5))
        ctx.clip()

        ctx.set_source_rgba(*window)
        ctx.rectangle(0, 0, w, h)
        ctx.fill()

        pad = max(4.0, w * 0.035)
        side = max(14.0, w * 0.27)
        top = h * 0.09
        x = side + pad
        cw = max(10.0, w - x - pad)
        ch = max(10.0, h - top - pad)

        # barra lateral com três "sessões"
        ctx.set_source_rgba(*chrome)
        ctx.rectangle(0, 0, side, h)
        ctx.fill()
        ctx.set_source_rgba(*_fade(text, 0.34))
        for index in range(3):
            _rounded(ctx, pad * 1.2, h * 0.16 + index * h * 0.14, side * 0.58, max(2.0, h * 0.035), 2.0)
            ctx.fill()

        # cartão de conteúdo com acento e linhas de texto
        _rounded(ctx, x, top, cw, ch, min(8.0, w * 0.04))
        ctx.set_source_rgba(*content)
        ctx.fill()

        _rounded(ctx, x + pad, top + h * 0.09, cw * 0.34, max(2.0, h * 0.045), 2.0)
        ctx.set_source_rgba(*accent)
        ctx.fill()

        ctx.set_source_rgba(*_fade(text, 0.8))
        _rounded(ctx, x + pad, top + h * 0.26, cw * 0.56, max(2.0, h * 0.04), 2.0)
        ctx.fill()

        ctx.set_source_rgba(*_fade(secondary, 0.9))
        _rounded(ctx, x + pad, top + h * 0.37, cw * 0.38, max(2.0, h * 0.032), 2.0)
        ctx.fill()

        _rounded(ctx, x + pad, top + h * 0.49, cw - pad * 2, h * 0.2, min(6.0, w * 0.03))
        ctx.set_source_rgba(*field)
        ctx.fill()
        ctx.set_source_rgba(*_fade(text, 0.4))
        _rounded(ctx, x + pad * 2, top + h * 0.575, cw * 0.4, max(2.0, h * 0.03), 2.0)
        ctx.fill()

        # balão do usuário no canto inferior direito
        bubble_w = max(12.0, cw * 0.42)
        bubble_h = max(9.0, h * 0.16)
        bubble_x = x + cw - pad - bubble_w
        bubble_y = top + ch - pad - bubble_h
        _rounded(ctx, bubble_x, bubble_y, bubble_w, bubble_h, min(bubble_h / 2, 9.0))
        ctx.set_source_rgba(*bubble)
        ctx.fill()
        ctx.set_source_rgba(*_fade(bubble_text, 0.85))
        _rounded(
            ctx,
            bubble_x + bubble_w * 0.2,
            bubble_y + bubble_h * 0.42,
            bubble_w * 0.6,
            max(1.6, h * 0.028),
            1.5,
        )
        ctx.fill()

        # ponto de acento no canto inferior esquerdo
        radius = max(2.0, h * 0.05)
        ctx.arc(x + pad + radius, top + ch - pad - radius, radius, 0, 2 * math.pi)
        ctx.set_source_rgba(*accent)
        ctx.fill()


class ThemePicker(Adw.Window):
    """Janela com até seis cartões de tema prontos para aplicar."""

    MAX_CARDS = 6

    def __init__(self, parent: Gtk.Window, on_more: Callable[[], None]):
        super().__init__()
        self.set_transient_for(parent)
        self.set_modal(True)
        self.set_title("Escolha um tema")
        self.set_default_size(880, 620)
        self._on_more = on_more
        self._on_apply: Callable[[str], None] | None = None
        self._themes: list[dict[str, Any]] = []

        header = Adw.HeaderBar()
        header.set_title_widget(
            Adw.WindowTitle(
                title="Escolha um tema",
                subtitle="Prévia das cores e do papel de parede",
            )
        )

        self._toast_overlay = Adw.ToastOverlay()

        self._flow = Gtk.FlowBox()
        self._flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self._flow.set_homogeneous(True)
        self._flow.set_max_children_per_line(3)
        self._flow.set_min_children_per_line(1)
        self._flow.set_column_spacing(12)
        self._flow.set_row_spacing(12)
        self._flow.set_valign(Gtk.Align.START)
        self._flow.set_halign(Gtk.Align.CENTER)
        self._flow.set_margin_top(18)
        self._flow.set_margin_bottom(18)
        self._flow.set_margin_start(18)
        self._flow.set_margin_end(18)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(900)
        clamp.set_tightening_threshold(640)
        clamp.set_child(self._flow)

        themes_page = Gtk.ScrolledWindow()
        themes_page.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        themes_page.set_child(clamp)
        themes_page.set_vexpand(True)

        self._empty_page = Adw.StatusPage()
        self._empty_page.set_icon_name("applications-graphics-symbolic")
        self._empty_page.set_title("Nenhum tema para mostrar")
        self._empty_page.set_description(
            "Gere temas a partir de uma foto nos ajustes ou peça ao agente para criar quatro propostas."
        )

        self._stack = Gtk.Stack()
        self._stack.set_vexpand(True)
        self._stack.add_named(themes_page, "themes")
        self._stack.add_named(self._empty_page, "empty")
        self._stack.set_visible_child_name("empty")
        self._toast_overlay.set_child(self._stack)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.set_margin_top(10)
        footer.set_margin_bottom(10)
        footer.set_margin_start(14)
        footer.set_margin_end(14)

        hint = Gtk.Label(
            label="Temas personalizados mudam o acento e o papel de parede; a aparência continua nativa."
        )
        hint.add_css_class("caption")
        hint.add_css_class("dim-label")
        hint.set_xalign(0.0)
        hint.set_hexpand(True)
        hint.set_wrap(True)
        footer.append(hint)

        more = Gtk.Button()
        more.set_child(self._button_content("starred-symbolic", "Gerar mais 4"))
        more.connect("clicked", lambda _button: self._generate_more())
        footer.append(more)

        close = Gtk.Button(label="Fechar")
        close.connect("clicked", lambda _button: self.close())
        footer.append(close)

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(self._toast_overlay)
        toolbar.add_bottom_bar(footer)
        self.set_content(toolbar)

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _button_content(icon_name: str, label: str) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.append(Gtk.Image.new_from_icon_name(icon_name))
        box.append(Gtk.Label(label=label))
        return box

    def _toast(self, message: str) -> None:
        toast = Adw.Toast.new(str(message))
        toast.set_timeout(4)
        self._toast_overlay.add_toast(toast)

    def _clear(self) -> None:
        child = self._flow.get_child_at_index(0)
        while child is not None:
            self._flow.remove(child)
            child = self._flow.get_child_at_index(0)

    def _card(self, record: dict[str, Any]) -> Gtk.Widget:
        colors = record.get("colors") or {}
        name = str(record.get("name") or "Tema")
        description = str(record.get("description") or "Tema personalizado")

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class("theme-card")
        card.set_size_request(252, -1)
        card.set_valign(Gtk.Align.START)

        swatch = ThemeSwatch(colors, 236, 116)
        card.append(swatch)

        title = Gtk.Label(label=name)
        title.add_css_class("theme-name")
        title.set_xalign(0.0)
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.set_max_width_chars(26)
        title.set_tooltip_text(name)
        card.append(title)

        subtitle = Gtk.Label(label=description)
        subtitle.add_css_class("theme-desc")
        subtitle.set_xalign(0.0)
        subtitle.set_ellipsize(Pango.EllipsizeMode.END)
        subtitle.set_lines(1)
        subtitle.set_max_width_chars(30)
        subtitle.set_tooltip_text(description)
        card.append(subtitle)

        apply_button = Gtk.Button(label="Aplicar")
        apply_button.add_css_class("suggested-action")
        apply_button.set_halign(Gtk.Align.FILL)
        theme_id = str(record.get("id") or "")
        apply_button.set_sensitive(bool(theme_id))
        apply_button.connect("clicked", lambda _button, value=theme_id: self._apply(value))
        card.append(apply_button)

        child = Gtk.FlowBoxChild()
        child.set_child(card)
        return child

    def _apply(self, theme_id: str) -> None:
        if not theme_id:
            return
        callback = self._on_apply
        self.close()
        if callback is not None:
            callback(theme_id)

    def _generate_more(self) -> None:
        callback = self._on_more
        self.close()
        if callback is not None:
            callback()

    # ----------------------------------------------------------------- public
    def show_themes(self, themes: list[dict], on_apply: Callable[[str], None]) -> None:
        self._on_apply = on_apply
        self._themes = [dict(theme) for theme in (themes or []) if isinstance(theme, dict)]
        self._clear()
        if not self._themes:
            self._stack.set_visible_child_name("empty")
            self.present()
            return
        for record in self._themes[: self.MAX_CARDS]:
            self._flow.append(self._card(record))
        self._stack.set_visible_child_name("themes")
        self.present()
