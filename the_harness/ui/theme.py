"""Visual language: a calm, macOS-inspired palette rendered with GTK CSS."""

from __future__ import annotations

import gi

gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk

LIGHT = {
    "window": "#f2f2f7",
    "chrome": "#f7f7fa",
    "sidebar": "#eeeef3",
    "content": "#ffffff",
    "card": "#ffffff",
    "field": "#f4f4f7",
    "code": "#f7f7f9",
    "hover": "rgba(0, 0, 0, 0.055)",
    "active": "rgba(0, 0, 0, 0.09)",
    "text": "#1d1d1f",
    "secondary": "#6e6e73",
    "tertiary": "#8e8e93",
    "border": "rgba(0, 0, 0, 0.09)",
    "border_strong": "rgba(0, 0, 0, 0.16)",
    "accent": "#0a84ff",
    "accent_hover": "#0071e3",
    "accent_soft": "rgba(10, 132, 255, 0.10)",
    "accent_border": "rgba(10, 132, 255, 0.35)",
    "selection": "rgba(10, 132, 255, 0.10)",
    "danger": "#ff3b30",
    "danger_soft": "rgba(255, 59, 48, 0.10)",
    "success": "#34c759",
    "warning": "#c77700",
    "warning_soft": "rgba(255, 159, 10, 0.10)",
    "warning_border": "rgba(255, 159, 10, 0.35)",
    "shadow": "rgba(0, 0, 0, 0.14)",
}

DARK = {
    "window": "#1c1c1e",
    "chrome": "#232326",
    "sidebar": "#212124",
    "content": "#1c1c1e",
    "card": "#2c2c2e",
    "field": "#2a2a2d",
    "code": "#242427",
    "hover": "rgba(255, 255, 255, 0.06)",
    "active": "rgba(255, 255, 255, 0.10)",
    "text": "#f5f5f7",
    "secondary": "#a1a1a6",
    "tertiary": "#8e8e93",
    "border": "rgba(255, 255, 255, 0.10)",
    "border_strong": "rgba(255, 255, 255, 0.18)",
    "accent": "#0a84ff",
    "accent_hover": "#409cff",
    "accent_soft": "rgba(10, 132, 255, 0.16)",
    "accent_border": "rgba(10, 132, 255, 0.45)",
    "selection": "rgba(10, 132, 255, 0.13)",
    "danger": "#ff453a",
    "danger_soft": "rgba(255, 69, 58, 0.14)",
    "success": "#30d158",
    "warning": "#ffd60a",
    "warning_soft": "rgba(255, 214, 10, 0.10)",
    "warning_border": "rgba(255, 214, 10, 0.35)",
    "shadow": "rgba(0, 0, 0, 0.45)",
}


def build_css(dark: bool) -> str:
    p = DARK if dark else LIGHT
    return f"""
window {{
    background: {p['window']};
    color: {p['text']};
    font-family: "Inter", "Cantarell", sans-serif;
    font-size: 14px;
}}

headerbar {{
    background: {p['chrome']};
    color: {p['text']};
    min-height: 52px;
    padding: 5px 12px;
    border-bottom: 1px solid {p['border']};
    box-shadow: none;
}}
headerbar:backdrop {{ background: {p['chrome']}; }}

.traffic-light {{
    min-width: 13px; min-height: 13px;
    padding: 0; margin: 0;
    border: none; border-radius: 999px;
    box-shadow: none; background-image: none;
}}
.traffic-light.close {{ background-color: #ff5f57; }}
.traffic-light.minimize {{ background-color: #febc2e; }}
.traffic-light.maximize {{ background-color: #28c840; }}
.traffic-light.close:hover {{ background-color: #ff6f68; }}
.traffic-light.minimize:hover {{ background-color: #ffc94a; }}
.traffic-light.maximize:hover {{ background-color: #3ed455; }}
.traffic-light image {{ opacity: 0; -gtk-icon-size: 7px; color: rgba(0, 0, 0, 0.58); }}
.traffic-light:hover image {{ opacity: 1; }}

.title-bar-title {{ font-size: 13px; font-weight: 600; letter-spacing: -0.1px; }}
.title-bar-sub {{ font-size: 10.5px; color: {p['secondary']}; }}

.icon-button {{
    min-width: 30px; min-height: 30px;
    padding: 0; border: none; border-radius: 8px;
    background: transparent; box-shadow: none; background-image: none;
    color: {p['secondary']};
}}
.icon-button:hover {{ background: {p['hover']}; color: {p['text']}; }}
.icon-button:active {{ background: {p['active']}; }}
.icon-button image {{ color: inherit; }}

.pill {{
    background: {p['field']};
    border: 1px solid {p['border']};
    border-radius: 999px;
    padding: 4px 10px;
    font-size: 11px;
    color: {p['secondary']};
    box-shadow: none; background-image: none;
}}
.pill:hover {{ background: {p['hover']}; color: {p['text']}; }}
.pill label {{ font-size: 11px; }}
.pill image {{ color: {p['secondary']}; }}
.pill:checked {{
    background: {p['accent_soft']};
    border-color: {p['accent_border']};
    color: {p['accent']};
}}

.sidebar {{
    background: {p['sidebar']};
    border-right: 1px solid {p['border']};
}}
.brand-name {{ font-size: 13.5px; font-weight: 700; letter-spacing: -0.2px; }}
.section-label {{
    font-size: 10px; font-weight: 600;
    letter-spacing: 0.7px; color: {p['tertiary']};
}}
.sidebar-row {{ padding: 7px 9px; border-radius: 9px; }}
.sidebar-row:hover {{ background: {p['hover']}; }}
.sidebar-row.selected, .sidebar-row.selected:hover {{ background: {p['selection']}; }}
.sidebar-title {{ font-size: 12.5px; font-weight: 500; color: {p['text']}; }}
.sidebar-sub {{ font-size: 11px; color: {p['secondary']}; }}
.sidebar-row.selected .sidebar-title {{ color: {p['text']}; font-weight: 600; }}
.sidebar-row.selected .sidebar-sub {{ color: {p['secondary']}; }}
.sidebar-row.selected image {{ color: {p['accent']}; }}
.sidebar-footer {{
    border-top: 1px solid {p['border']};
    padding: 10px 8px;
}}
.workspace-pill {{
    background: transparent; border: none; border-radius: 8px;
    padding: 6px 8px; box-shadow: none; background-image: none;
    color: {p['secondary']};
}}
.workspace-pill:hover {{ background: {p['hover']}; color: {p['text']}; }}
.workspace-pill label {{ font-size: 11px; color: inherit; }}

searchentry, entry {{
    background: {p['field']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    padding: 5px 9px;
    color: {p['text']};
    box-shadow: none;
    caret-color: {p['accent']};
}}
searchentry:focus-within, entry:focus {{ border-color: {p['accent']}; }}
searchentry image {{ color: {p['tertiary']}; }}

.content {{ background: {p['content']}; }}
.chat-scroll {{ background: {p['content']}; }}

.msg-user {{
    background: {p['accent']};
    border-radius: 18px;
    padding: 8px 14px;
    color: #ffffff;
}}
.msg-user label {{ color: #ffffff; font-size: 13.5px; }}
.role-label {{ font-size: 11px; font-weight: 600; color: {p['secondary']}; }}
.msg-time {{ font-size: 10px; color: {p['tertiary']}; }}
.assistant-body {{ font-size: 14px; color: {p['text']}; }}
.assistant-body:selected {{ background: {p['accent_soft']}; }}
.app-mark {{
    background: {p['accent_soft']};
    border-radius: 6px;
}}
.app-mark image {{ color: {p['accent']}; }}
.md-h1 {{ font-size: 17.5px; font-weight: 700; letter-spacing: -0.3px; }}
.md-h2 {{ font-size: 15.5px; font-weight: 700; letter-spacing: -0.2px; }}
.md-h3 {{ font-size: 14.5px; font-weight: 600; }}
.list-marker {{ color: {p['tertiary']}; }}
.quote-bar {{ background: {p['border_strong']}; border-radius: 2px; }}

.empty-title {{ font-size: 26px; font-weight: 700; letter-spacing: -0.7px; }}
.empty-sub {{ font-size: 13.5px; color: {p['secondary']}; }}
.suggestion {{
    background: {p['card']};
    border: 1px solid {p['border']};
    border-radius: 12px;
    padding: 13px 15px;
    box-shadow: none; background-image: none;
}}
.suggestion:hover {{ border-color: {p['accent_border']}; background: {p['accent_soft']}; }}
.suggestion-title {{ font-size: 12.5px; font-weight: 600; color: {p['text']}; }}
.suggestion-sub {{ font-size: 12px; color: {p['secondary']}; }}
.suggestion image {{ color: {p['accent']}; }}

.composer-frame {{
    background: {p['field']};
    border: 1px solid {p['border']};
    border-radius: 16px;
    padding: 10px 12px 8px 12px;
}}
.composer-frame:focus-within {{ border-color: {p['accent_border']}; }}
.composer textview, .composer textview text {{
    background: transparent;
    color: {p['text']};
    font-size: 14px;
}}
.composer-placeholder {{ color: {p['tertiary']}; font-size: 14px; }}
.composer-hint {{ font-size: 10px; color: {p['secondary']}; }}
.usage-hint {{
    font-variant-numeric: tabular-nums;
    background: {p['field']};
    border: 1px solid {p['border']};
    border-radius: 999px;
    padding: 1px 8px;
}}
.usage-warn {{
    background: {p['warning_soft']};
    border-color: {p['warning_border']};
    color: {p['warning']};
}}
.send-button {{
    min-width: 32px; min-height: 32px;
    border-radius: 999px; border: none;
    background: {p['accent']}; color: #ffffff;
    box-shadow: none; background-image: none;
}}
.send-button:hover {{ background: {p['accent_hover']}; }}
.send-button:disabled {{ background: {p['border']}; }}
.send-button image {{ color: #ffffff; }}
.send-button:disabled image {{ color: {p['tertiary']}; }}
.stop-button {{ background: {p['danger']}; }}

.card {{
    background: {p['card']};
    border: 1px solid {p['border']};
    border-radius: 12px;
}}
.tool-card {{
    background: {p['code']};
    border: 1px solid {p['border']};
    border-radius: 12px;
}}
.tool-header {{
    padding: 7px 10px;
    border-radius: 12px;
    background: transparent; border: none;
    box-shadow: none; background-image: none;
}}
.tool-header:hover {{ background: {p['hover']}; }}
.tool-name {{ font-family: "JetBrains Mono", "SF Mono", monospace; font-size: 11px; font-weight: 600; color: {p['text']}; }}
.tool-summary {{ font-size: 11.5px; color: {p['secondary']}; }}
.tool-output {{
    background: {p['content']};
    border-top: 1px solid {p['border']};
    border-radius: 0 0 12px 12px;
    padding: 9px 12px;
    font-family: "JetBrains Mono", "SF Mono", monospace;
    font-size: 11px;
    color: {p['text']};
}}
.tool-status-ok {{ color: {p['success']}; }}
.tool-status-err {{ color: {p['danger']}; }}
.tool-chevron {{ color: {p['tertiary']}; }}

.plan-card {{
    background: {p['code']};
    border: 1px solid {p['border']};
    border-radius: 12px;
    padding: 9px 12px;
}}
.plan-title {{
    font-size: 10px; font-weight: 600;
    letter-spacing: 0.6px; color: {p['tertiary']};
}}
.plan-count {{ font-size: 10px; color: {p['secondary']}; }}
.plan-item-label {{ font-size: 12px; color: {p['text']}; }}
.plan-item image {{ color: {p['tertiary']}; }}
.plan-item-active image {{ color: {p['accent']}; }}
.plan-item-done image {{ color: {p['success']}; }}
.plan-item-done label {{ color: {p['tertiary']}; }}
.plan-more {{ font-size: 10px; color: {p['tertiary']}; }}

.context-notice {{
    background: {p['field']};
    border: 1px solid {p['border']};
    border-radius: 10px;
    padding: 8px 12px;
}}
.context-title {{ font-size: 11.5px; font-weight: 600; color: {p['secondary']}; }}
.context-notice image {{ color: {p['tertiary']}; }}

.approval-card {{
    background: {p['warning_soft']};
    border: 1px solid {p['warning_border']};
    border-radius: 12px;
    padding: 12px;
}}
.approval-title {{ font-size: 12.5px; font-weight: 600; color: {p['text']}; }}
.approval-cmd {{
    background: {p['code']};
    border-radius: 8px;
    padding: 7px 9px;
    font-family: "JetBrains Mono", "SF Mono", monospace;
    font-size: 11px;
    color: {p['text']};
}}

.primary-button {{
    background: {p['accent']}; color: #ffffff;
    border: none; border-radius: 8px;
    padding: 6px 14px; font-size: 12px; font-weight: 600;
    box-shadow: none; background-image: none;
}}
.primary-button:hover {{ background: {p['accent_hover']}; }}
.primary-button label {{ color: #ffffff; font-weight: 600; }}
.secondary-button {{
    background: {p['field']}; color: {p['text']};
    border: 1px solid {p['border']}; border-radius: 8px;
    padding: 6px 12px; font-size: 12px;
    box-shadow: none; background-image: none;
}}
.secondary-button:hover {{ background: {p['hover']}; }}
.danger-button {{
    background: {p['danger_soft']}; color: {p['danger']};
    border: none; border-radius: 8px;
    padding: 6px 12px; font-size: 12px; font-weight: 600;
    box-shadow: none; background-image: none;
}}
.danger-button label {{ color: {p['danger']}; font-weight: 600; }}
.danger-button:hover {{ background: {p['danger']}; }}
.danger-button:hover label {{ color: #ffffff; }}

.code-card {{
    background: {p['code']};
    border: 1px solid {p['border']};
    border-radius: 10px;
}}
.code-head {{
    padding: 4px 10px;
    border-bottom: 1px solid {p['border']};
    font-size: 10px; color: {p['tertiary']};
}}
.code-head label {{ font-size: 10px; color: {p['tertiary']}; }}
.code-body {{
    padding: 9px 12px;
    font-family: "JetBrains Mono", "SF Mono", monospace;
    font-size: 11.5px;
    color: {p['text']};
}}
.inline-code {{ font-family: "JetBrains Mono", "SF Mono", monospace; font-size: 12px; }}

.settings-page {{ background: {p['window']}; }}
.settings-card {{
    background: {p['card']};
    border: 1px solid {p['border']};
    border-radius: 12px;
    padding: 2px 0;
}}
.settings-row {{ padding: 10px 14px; }}
.settings-label {{ font-size: 12.5px; font-weight: 500; color: {p['text']}; }}
.settings-hint {{ font-size: 10.5px; color: {p['tertiary']}; }}
.readonly-field {{
    background: {p['field']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    padding: 6px 9px;
    font-size: 12px;
    color: {p['text']};
}}
.settings-section {{
    font-size: 10.5px; font-weight: 600;
    letter-spacing: 0.5px; color: {p['secondary']};
}}
.segmented {{
    background: {p['field']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    padding: 2px;
}}
.segmented button {{
    border: none; border-radius: 6px;
    padding: 4px 10px; font-size: 11.5px;
    background: transparent; color: {p['secondary']};
    box-shadow: none; background-image: none;
}}
.segmented button:checked {{ background: {p['card']}; color: {p['text']}; }}
.segmented button:focus, .segmented button:focus-visible {{ outline: none; box-shadow: none; }}
.segmented button:hover {{ color: {p['text']}; }}

dropdown > button {{
    background: {p['field']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    box-shadow: none; background-image: none;
    color: {p['text']};
}}
spinbutton {{
    background: {p['field']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    color: {p['text']};
}}
spinbutton button {{ background: transparent; box-shadow: none; }}

popover > contents {{
    background: {p['card']};
    border: 1px solid {p['border']};
    border-radius: 12px;
    box-shadow: 0 12px 32px {p['shadow']};
    padding: 6px;
}}
.menu-row {{ padding: 7px 10px; border-radius: 7px; background: transparent; border: none; box-shadow: none; }}
.menu-row:hover {{ background: {p['hover']}; }}
.menu-title {{ font-size: 12px; color: {p['text']}; }}
.menu-sub {{ font-size: 10px; color: {p['tertiary']}; }}
.menu-row.selected {{ background: {p['accent_soft']}; }}
.menu-row.selected .menu-title {{ color: {p['accent']}; }}

scrollbar {{ background: transparent; }}
scrollbar slider {{
    background: {p['border_strong']};
    border-radius: 999px;
    min-width: 6px; min-height: 28px;
}}
scrollbar slider:hover {{ background: {p['secondary']}; }}

separator {{ background: {p['border']}; min-height: 1px; }}

.error-banner {{
    background: {p['danger_soft']};
    border: 1px solid {p['danger']};
    border-radius: 10px;
    padding: 9px 12px;
}}
.error-banner label {{ color: {p['danger']}; font-size: 12px; }}
.badge {{
    background: {p['accent_soft']};
    color: {p['accent']};
    border-radius: 999px;
    padding: 1px 7px;
    font-size: 10px; font-weight: 600;
}}

"""


class ThemeManager:
    """Owns the CSS provider and keeps light/dark in sync with the system."""

    def __init__(self, display: Gdk.Display):
        self.display = display
        self.provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            display, self.provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.manager = Adw.StyleManager.get_default()
        self.manager.connect("notify::dark", self._on_dark_changed)
        self.mode = "system"

    def apply(self, mode: str) -> None:
        self.mode = mode
        if mode == "light":
            self.manager.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
        elif mode == "dark":
            self.manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        else:
            self.manager.set_color_scheme(Adw.ColorScheme.DEFAULT)
        self._reload()

    def _on_dark_changed(self, *_args) -> None:
        if self.mode == "system":
            self._reload()

    def _reload(self) -> None:
        self.provider.load_from_data(build_css(self.manager.get_dark()))
