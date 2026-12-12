"""Visual language: a calm, macOS-inspired palette rendered with GTK CSS."""

from __future__ import annotations

import gi

gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk

from ..core.theme import DARK, LIGHT, to_palette  # noqa: F401  (re-exported for callers)


def build_css(dark: bool, custom: dict | None = None) -> str:
    p = to_palette(custom, dark)
    image = p.get("background_image") or ""
    if image and not image.startswith(("http://", "https://", "file://")):
        image = "file://" + image
    if image:
        dim = p.get("background_dim") or "0"
        background = f'linear-gradient(rgba(0, 0, 0, {dim}), rgba(0, 0, 0, {dim})), url("{image}")'
        content_css = f"""
.content {{
    background-color: {p['content']};
    background-image: {background};
    background-size: cover;
    background-position: center;
}}
.chat-scroll {{ background: transparent; }}"""
    else:
        content_css = f"""
.content {{ background: {p['content']}; }}
.chat-scroll {{ background: {p['content']}; }}"""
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
    box-shadow: none;
}}
headerbar:backdrop {{ background: {p['chrome']}; }}

.traffic-light {{
    min-width: 13px; min-height: 13px;
    border: none; border-radius: 999px;
    box-shadow: none; background-image: none;
}}
.traffic-light.close {{ background-color: #ff5f57; }}
.traffic-light.minimize {{ background-color: #febc2e; }}
.traffic-light.maximize {{ background-color: #28c840; }}
.traffic-light.close:hover {{ background-color: #ff726b; }}
.traffic-light.minimize:hover {{ background-color: #ffc94a; }}
.traffic-light.maximize:hover {{ background-color: #3ed455; }}
.traffic-light image {{ opacity: 1; -gtk-icon-size: 8px; color: #ffffff; }}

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
    background: {p['hover']};
    border: none;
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
    color: {p['accent']};
}}

.sidebar {{
    background: {p['sidebar']};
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
    border: none;
    border-radius: 8px;
    padding: 5px 9px;
    color: {p['text']};
    box-shadow: none;
    caret-color: {p['accent']};
}}
searchentry:focus-within, entry:focus {{ box-shadow: 0 0 0 2px {p['accent_border']}; }}
searchentry image {{ color: {p['tertiary']}; }}

{content_css}

.msg-user {{
    background: {p['user_bubble']};
    border-radius: 18px;
    padding: 8px 14px;
    color: {p['user_text']};
}}
.msg-user label {{ color: {p['user_text']}; font-size: 13.5px; }}
.role-label {{ font-size: 11px; font-weight: 600; color: {p['secondary']}; }}
.msg-time {{ font-size: 10px; color: {p['secondary']}; }}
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
    border: none;
    border-radius: 12px;
    padding: 13px 15px;
    box-shadow: none; background-image: none;
}}
.suggestion:hover {{ background: {p['accent_soft']}; }}
.suggestion-title {{ font-size: 12.5px; font-weight: 600; color: {p['text']}; }}
.suggestion-sub {{ font-size: 12px; color: {p['secondary']}; }}
.suggestion image {{ color: {p['accent']}; }}

.composer-frame {{
    background: {p['field']};
    border: none;
    border-radius: 16px;
    padding: 10px 12px 8px 12px;
}}
.composer-frame:focus-within {{ box-shadow: 0 0 0 2px {p['accent_border']}; }}
.composer textview, .composer textview text {{
    background: transparent;
    color: {p['text']};
    font-size: 14px;
}}
.composer-placeholder {{ color: {p['tertiary']}; font-size: 14px; }}
.composer-hint {{ font-size: 10px; color: {p['secondary']}; }}
.usage-hint {{ font-variant-numeric: tabular-nums; }}
.usage-warn {{ color: {p['warning']}; }}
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
    border-radius: 14px;
}}
.tool-card {{
    background: {p['code']};
    border-radius: 14px;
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
    background: {p['window']};
    border-radius: 0 0 14px 14px;
    padding: 9px 12px;
    font-family: "JetBrains Mono", "SF Mono", monospace;
    font-size: 11px;
    color: {p['text']};
}}
.tool-status-ok {{ color: {p['success']}; }}
.tool-status-err {{ color: {p['danger']}; }}
.tool-chevron {{ color: {p['tertiary']}; }}

.plan-card {{
    background: {p['card']};
    border: none;
    border-radius: 14px;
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
.plan-item-done label {{ color: {p['tertiary']}; text-decoration-line: line-through; }}
.plan-more {{ font-size: 10px; color: {p['tertiary']}; }}

.context-notice {{
    background: {p['field']};
    border: none;
    border-radius: 12px;
    padding: 8px 12px;
}}
.context-title {{ font-size: 11.5px; font-weight: 600; color: {p['secondary']}; }}
.context-notice image {{ color: {p['tertiary']}; }}

.approval-card {{
    background: {p['warning_soft']};
    border: none;
    border-radius: 14px;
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
    background: {p['hover']}; color: {p['text']};
    border: none; border-radius: 8px;
    padding: 6px 12px; font-size: 12px;
    box-shadow: none; background-image: none;
}}
.secondary-button:hover {{ background: {p['hover']}; }}
.danger-button {{
    background: {p['danger_soft']}; color: #ff6b61;
    border: none; border-radius: 8px;
    padding: 6px 12px; font-size: 12px; font-weight: 600;
    box-shadow: none; background-image: none;
}}
.danger-button label {{ color: #ff6b61; font-weight: 600; }}
.danger-button:hover {{ background: {p['danger']}; }}
.danger-button:hover label {{ color: #ffffff; }}

.code-card {{
    background: {p['code']};
    border-radius: 10px;
}}
.code-head {{
    padding: 4px 10px;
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
    border-radius: 14px;
    padding: 2px 0;
}}
.settings-row {{ padding: 10px 14px; }}
.settings-label {{ font-size: 12.5px; font-weight: 500; color: {p['text']}; }}
.settings-hint {{ font-size: 10.5px; color: #c0c0cb; }}
.readonly-field {{
    background: {p['field']};
    border: none;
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
    border: none;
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
    border: none;
    border-radius: 8px;
    box-shadow: none; background-image: none;
    color: {p['text']};
}}
spinbutton {{
    background: {p['field']};
    border: none;
    border-radius: 8px;
    color: {p['text']};
}}
spinbutton button {{ background: transparent; box-shadow: none; color: {p['text']}; }}
spinbutton button:hover {{ background: {p['hover']}; }}

popover > contents {{
    background: {p['card']};
    border: none;
    border-radius: 14px;
    box-shadow: 0 12px 32px {p['shadow']};
    padding: 6px;
}}
.menu-row {{ padding: 7px 10px; border-radius: 7px; background: transparent; border: none; box-shadow: none; }}
.menu-row:hover {{ background: {p['hover']}; }}
.menu-title {{ font-size: 12px; color: {p['text']}; }}
.menu-sub {{ font-size: 10px; color: {p['tertiary']}; }}
.menu-row.selected {{ background: {p['accent_soft']}; }}
.menu-row.selected .menu-title {{ color: {p['accent']}; }}

button:focus-visible {{
    outline: none;
    box-shadow: 0 0 0 2px {p['accent_border']};
}}
button:focus:not(:focus-visible) {{ outline: none; box-shadow: none; }}

button {{
    border: none;
    outline: none;
    box-shadow: none;
    background-image: none;
}}
button:focus,
button:focus:not(:focus-visible) {{
    outline: none;
}}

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
    border: none;
    border-radius: 12px;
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

/* ---------------------------------------------------------------- workspace */
.workspace-panel {{
    background: {p['chrome']};
    border-left: 1px solid {p['border']};
    min-width: 320px;
}}
.panel-header {{
    background: {p['chrome']};
    border-bottom: 1px solid {p['border']};
    padding: 6px 8px;
}}
.panel-title {{ font-size: 11px; font-weight: 700; color: {p['secondary']}; letter-spacing: 0.4px; }}
.panel-tab {{
    background: transparent; border: none; box-shadow: none;
    border-radius: 7px; padding: 4px 10px; color: {p['secondary']};
    font-size: 12px; font-weight: 600;
}}
.panel-tab:hover {{ background: {p['hover']}; color: {p['text']}; }}
.panel-tab:checked {{ background: {p['card']}; color: {p['text']}; }}
.panel-body {{ background: {p['sidebar']}; }}
.file-tree {{ background: transparent; color: {p['text']}; font-size: 12.5px; }}
.file-tree:selected {{ background: {p['accent_soft']}; color: {p['text']}; border-radius: 6px; }}
.file-path {{ font-size: 11px; color: {p['secondary']}; }}
.code-view {{
    background: {p['code']}; color: {p['text']};
    font-family: "JetBrains Mono", monospace; font-size: 12px;
    padding: 10px;
}}
.preview-frame {{ background: {p['content']}; }}
.preview-bar {{ background: {p['chrome']}; border-bottom: 1px solid {p['border']}; padding: 5px 7px; }}
.preview-url {{
    background: {p['field']}; border: 1px solid {p['border']};
    border-radius: 7px; padding: 3px 8px; font-size: 11.5px; color: {p['text']};
}}
.select-toggle {{ font-size: 11.5px; padding: 3px 9px; border-radius: 7px; }}
.select-toggle:checked {{ background: {p['accent_soft']}; color: {p['accent']}; }}
.selection-bar {{
    background: {p['accent_soft']};
    border-top: 1px solid {p['accent_border']};
    padding: 7px 9px;
}}
.selection-count {{ font-size: 11.5px; color: {p['text']}; font-weight: 600; }}
.selection-hint {{ font-size: 10.5px; color: {p['secondary']}; }}
.selection-send {{
    background: {p['accent']}; color: {p['user_text']};
    border-radius: 7px; padding: 3px 11px; font-size: 11.5px; font-weight: 600;
    border: none; box-shadow: none;
}}
.preview-empty {{ color: {p['secondary']}; font-size: 12px; padding: 28px; }}

/* -------------------------------------------------------------- theme picker */
.theme-picker {{ background: {p['chrome']}; border-top: 1px solid {p['border']}; padding: 12px; }}
.theme-picker-title {{ font-size: 12px; font-weight: 700; color: {p['text']}; }}
.theme-picker-sub {{ font-size: 11px; color: {p['secondary']}; }}
.theme-card {{
    background: {p['card']}; border: 1px solid {p['border']};
    border-radius: 11px; padding: 8px; min-width: 132px;
}}
.theme-card:hover {{ border-color: {p['accent_border']}; background: {p['field']}; }}
.theme-mock {{ border-radius: 7px; padding: 6px; min-height: 58px; }}
.theme-mock-bar {{ border-radius: 3px; min-height: 9px; margin-bottom: 4px; }}
.theme-mock-line {{ border-radius: 2px; min-height: 4px; margin-bottom: 3px; }}
.theme-mock-bubble {{ border-radius: 6px; min-height: 12px; margin-top: 5px; }}
.theme-name {{ font-size: 11.5px; font-weight: 700; color: {p['text']}; }}
.theme-desc {{ font-size: 10px; color: {p['secondary']}; }}
.theme-more {{
    background: {p['field']}; color: {p['text']}; border: 1px dashed {p['border_strong']};
    border-radius: 9px; padding: 6px 10px; font-size: 11px; font-weight: 600;
}}
.theme-more:hover {{ border-color: {p['accent']}; color: {p['accent']}; }}

"""


class ThemeManager:
    """Owns the CSS provider and keeps light/dark in sync with the system."""

    def __init__(self, display: Gdk.Display, store=None):
        self.display = display
        self.store = store
        self.custom: dict | None = None
        self.provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            display, self.provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.manager = Adw.StyleManager.get_default()
        self.manager.connect("notify::dark", self._on_dark_changed)
        self.mode = "system"

    def apply(self, mode: str = "dark", custom: dict | None = None) -> None:
        # The app ships its own dark identity; the desktop theme never leaks in.
        self.mode = "dark"
        if custom is not None:
            self.custom = custom
        self.manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        self._reload()

    def set_custom(self, custom: dict | None) -> None:
        self.custom = custom
        self._reload()

    def _on_dark_changed(self, *_args) -> None:
        self._reload()

    def _reload(self) -> None:
        self.provider.load_from_data(build_css(True, self.custom))