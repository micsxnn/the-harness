"""Painel de workspace nativo: lista de arquivos, visualizador e preview.

Todo o acesso a arquivos passa pelo :class:`WebController` (``list_dir`` e
``read_file``), então o painel respeita o sandbox do workspace exatamente como
a interface web. O preview usa WebKitGTK 6.0 quando disponível e, sem ele,
oferece abrir a página no navegador do sistema.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

try:
    gi.require_version("WebKit", "6.0")
    from gi.repository import WebKit  # type: ignore
except (ValueError, ImportError):  # pragma: no cover - depende do sistema
    WebKit = None  # type: ignore

from ..core.preview import PreviewError, is_html, parse_selection, selection_text
from ..web.controller import WebController, WebError
from .icons import icon

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp", ".ico"}

SELECT_SCRIPT = r"""
(function () {
  if (window.__harnessPicker) { window.__harnessPicker.enable(); return; }
  var style = document.createElement("style");
  style.textContent = [
    ".__harness-selected { outline: 2px solid #0a84ff !important; outline-offset: 2px !important;",
    "  box-shadow: 0 0 0 4px rgba(10,132,255,.22) !important; }",
    ".__harness-badge { position: absolute; z-index: 2147483647; min-width: 19px; height: 19px;",
    "  padding: 0 5px; border-radius: 10px; background: #0a84ff; color: #fff;",
    "  font: 700 11px/19px -apple-system, sans-serif; text-align: center; pointer-events: none;",
    "  box-shadow: 0 2px 8px rgba(0,0,0,.35); }",
    "body.__harness-picking, body.__harness-picking * { cursor: crosshair !important; }"
  ].join("\n");
  document.documentElement.appendChild(style);
  var selected = [];
  var enabled = false;
  var badges = [];

  function selectorFor(el) {
    if (el.id) return "#" + CSS.escape(el.id);
    var parts = [];
    var node = el;
    while (node && node.nodeType === 1 && parts.length < 5) {
      var part = node.tagName.toLowerCase();
      if (node.classList && node.classList.length) {
        part += "." + Array.prototype.slice.call(node.classList, 0, 2).map(function (c) { return CSS.escape(c); }).join(".");
      }
      var parent = node.parentElement;
      if (parent) {
        var same = Array.prototype.filter.call(parent.children, function (child) { return child.tagName === node.tagName; });
        if (same.length > 1) part += ":nth-of-type(" + (same.indexOf(node) + 1) + ")";
      }
      parts.unshift(part);
      node = parent;
    }
    return parts.join(" > ");
  }

  function post() {
    var payload = selected.map(function (el) {
      return { tag: el.tagName, selector: selectorFor(el), text: (el.innerText || el.value || "").slice(0, 140) };
    });
    if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.harness) {
      window.webkit.messageHandlers.harness.postMessage(JSON.stringify(payload));
    }
  }

  function draw() {
    badges.forEach(function (badge) { badge.remove(); });
    badges = [];
    selected.forEach(function (el, index) {
      var rect = el.getBoundingClientRect();
      var badge = document.createElement("div");
      badge.className = "__harness-badge";
      badge.textContent = String(index + 1);
      badge.style.left = (rect.left + window.scrollX) + "px";
      badge.style.top = (rect.top + window.scrollY - 9) + "px";
      document.body.appendChild(badge);
      badges.push(badge);
    });
  }

  function toggle(el) {
    var index = selected.indexOf(el);
    if (index >= 0) {
      selected.splice(index, 1);
      el.classList.remove("__harness-selected");
    } else {
      if (selected.length >= 12) return;
      selected.push(el);
      el.classList.add("__harness-selected");
    }
    post();
    draw();
  }

  function onClick(event) {
    if (!enabled) return;
    var target = event.target;
    if (target && target.closest && target.closest(".__harness-badge")) return;
    event.preventDefault();
    event.stopPropagation();
    if (target && target.nodeType === 1) toggle(target);
  }

  function onScroll() { if (enabled) draw(); }

  window.__harnessPicker = {
    enable: function () {
      enabled = true;
      document.body.classList.add("__harness-picking");
      document.addEventListener("click", onClick, true);
      window.addEventListener("scroll", onScroll, true);
      draw();
    },
    disable: function () {
      enabled = false;
      document.body.classList.remove("__harness-picking");
      document.removeEventListener("click", onClick, true);
      window.removeEventListener("scroll", onScroll, true);
      draw();
    },
    clear: function () {
      selected.forEach(function (el) { el.classList.remove("__harness-selected"); });
      selected = [];
      post();
      draw();
    }
  };
  window.__harnessPicker.enable();
}());
"""

CLEAR_SCRIPT = "window.__harnessPicker && window.__harnessPicker.clear();"
DISABLE_SCRIPT = "window.__harnessPicker && window.__harnessPicker.disable();"


def _format_size(size: int) -> str:
    """Tamanho curto em português: 812 B, 12 kB, 3,4 MB."""
    try:
        value = float(max(0, int(size)))
    except (TypeError, ValueError):
        return ""
    units = ("B", "kB", "MB", "GB")
    index = 0
    while value >= 1024 and index < len(units) - 1:
        value /= 1024
        index += 1
    if index == 0:
        return f"{int(value)} B"
    text = f"{value:.0f}" if value >= 10 else f"{value:.1f}".replace(".", ",")
    return f"{text} {units[index]}"


def _set_accessible_label(widget: Gtk.Widget, label: str) -> None:
    """Rótulo para leitores de tela em widgets só de ícone."""
    try:
        widget.update_property([Gtk.AccessibleProperty.LABEL], [label])
    except (AttributeError, TypeError, GLib.Error):  # pragma: no cover - defensivo
        pass


class WorkspacePanel(Gtk.Box):
    """Painel lateral com arquivos do projeto e preview selecionável."""

    def __init__(
        self,
        controller: WebController,
        on_selection: Callable[[str, list[dict[str, str]]], None],
        on_generate_theme: Callable[[], None],
        on_close: Callable[[], None],
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.add_css_class("workspace-panel")
        self.set_size_request(380, -1)
        self.set_hexpand(False)
        self.set_vexpand(True)

        self.controller = controller
        self.on_selection = on_selection
        self.on_generate_theme = on_generate_theme
        self.on_close = on_close
        self.workspace = Path(controller.workspace_root()).expanduser()
        self._workspace_key = str(self.workspace)
        self._relative = ""
        self._elements: list[dict[str, str]] = []
        self._selecting = False
        self._last_uri = ""
        self._webview = None
        self._content_manager = None

        if WebKit is not None:
            try:
                webview = WebKit.WebView()
                webview.set_hexpand(True)
                webview.set_vexpand(True)
                manager = webview.get_user_content_manager()
                manager.register_script_message_handler("harness")
                manager.connect("script-message-received::harness", self._on_selection_message)
                webview.connect("load-changed", self._on_load_changed)
                self._webview = webview
                self._content_manager = manager
            except Exception:  # pragma: no cover - depende do host
                self._webview = None
                self._content_manager = None

        self._stack = Adw.ViewStack()
        self._stack.set_vexpand(True)

        self._build_header()
        self.append(self._stack)

        files_page = self._stack.add_titled(self._build_files_page(), "files", "Arquivos")
        files_page.set_icon_name("folder-symbolic")
        preview_page = self._stack.add_titled(self._build_preview_page(), "preview", "Preview")
        preview_page.set_icon_name("video-display-symbolic")
        self._stack.set_visible_child_name("files")

        self.refresh_tree()

    # -------------------------------------------------------------- estrutura
    def _icon_button(self, name: str, tooltip: str, on_click: Callable[[], None], size: int = 14) -> Gtk.Button:
        button = Gtk.Button()
        button.add_css_class("icon-button")
        button.set_child(icon(name, size))
        button.set_tooltip_text(tooltip)
        button.set_valign(Gtk.Align.CENTER)
        _set_accessible_label(button, tooltip)
        button.connect("clicked", lambda _button: on_click())
        return button

    def _build_header(self) -> None:
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header.add_css_class("panel-header")

        switcher = Adw.ViewSwitcher()
        switcher.set_stack(self._stack)
        switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        switcher.set_hexpand(True)
        switcher.set_halign(Gtk.Align.CENTER)
        switcher.set_valign(Gtk.Align.CENTER)
        _set_accessible_label(switcher, "Alternar entre arquivos e preview")
        header.append(switcher)

        header.append(
            self._icon_button(
                "palette",
                "Gerar temas",
                self.show_theme_prompt,
            )
        )
        header.append(
            self._icon_button(
                "close",
                "Fechar painel (Ctrl+J)",
                lambda: self.on_close and self.on_close(),
                13,
            )
        )
        self.append(header)

    # ------------------------------------------------------------- arquivos
    def _build_files_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.add_css_class("panel-body")
        page.set_vexpand(True)

        self.files_stack = Gtk.Stack()
        self.files_stack.set_vexpand(True)
        self.files_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

        # --- lista -------------------------------------------------------
        list_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        list_page.set_vexpand(True)

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        toolbar.set_margin_top(5)
        toolbar.set_margin_bottom(5)
        toolbar.set_margin_start(6)
        toolbar.set_margin_end(8)

        self.up_button = self._icon_button("arrow-up", "Subir um nível", self._go_up, 13)
        self.up_button.set_sensitive(False)
        toolbar.append(self.up_button)

        self.path_label = Gtk.Label(label="")
        self.path_label.add_css_class("file-path")
        self.path_label.set_hexpand(True)
        self.path_label.set_halign(Gtk.Align.START)
        self.path_label.set_ellipsize(Pango.EllipsizeMode.START)
        self.path_label.set_single_line_mode(True)
        toolbar.append(self.path_label)

        self.refresh_button = self._icon_button("refresh", "Atualizar lista", self.refresh_tree, 13)
        toolbar.append(self.refresh_button)
        list_page.append(toolbar)

        self.list_placeholder = Gtk.Label(label="Esta pasta está vazia.")
        self.list_placeholder.add_css_class("dim-label")
        self.list_placeholder.set_wrap(True)
        self.list_placeholder.set_margin_top(18)
        self.list_placeholder.set_margin_bottom(18)
        self.list_placeholder.set_margin_start(14)
        self.list_placeholder.set_margin_end(14)

        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.listbox.set_activate_on_single_click(True)
        self.listbox.set_placeholder(self.list_placeholder)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.set_child(self.listbox)
        scroller.set_vexpand(True)
        list_page.append(scroller)
        self.files_stack.add_named(list_page, "list")

        # --- visualizador de arquivo --------------------------------------
        code_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        code_page.add_css_class("panel-body")

        code_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        code_header.add_css_class("panel-header")
        code_header.append(
            self._icon_button("chevron-left", "Voltar para a lista de arquivos", self._back_to_list, 13)
        )
        self.code_label = Gtk.Label(label="")
        self.code_label.add_css_class("file-path")
        self.code_label.set_hexpand(True)
        self.code_label.set_halign(Gtk.Align.START)
        self.code_label.set_ellipsize(Pango.EllipsizeMode.START)
        self.code_label.set_single_line_mode(True)
        code_header.append(self.code_label)
        code_page.append(code_header)

        self.code_note = Gtk.Label(label="")
        self.code_note.add_css_class("dim-label")
        self.code_note.set_halign(Gtk.Align.START)
        self.code_note.set_xalign(0.0)
        self.code_note.set_wrap(True)
        self.code_note.set_margin_top(6)
        self.code_note.set_margin_start(12)
        self.code_note.set_margin_end(12)
        self.code_note.set_visible(False)
        code_page.append(self.code_note)

        self.code_view = Gtk.TextView()
        self.code_view.add_css_class("code-view")
        self.code_view.set_editable(False)
        self.code_view.set_cursor_visible(False)
        self.code_view.set_monospace(True)
        self.code_view.set_wrap_mode(Gtk.WrapMode.NONE)
        self.code_view.set_left_margin(10)
        self.code_view.set_right_margin(10)
        self.code_view.set_top_margin(8)
        self.code_view.set_bottom_margin(8)
        _set_accessible_label(self.code_view, "Conteúdo do arquivo")

        code_scroller = Gtk.ScrolledWindow()
        code_scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        code_scroller.set_child(self.code_view)
        code_scroller.set_vexpand(True)

        self.code_status = Adw.StatusPage()
        self.code_status.set_icon_name("text-x-generic-symbolic")
        self.code_status.set_title("Arquivo não exibido")
        self.code_status.set_description("")
        self.code_status.set_vexpand(True)

        self.code_stack = Gtk.Stack()
        self.code_stack.set_vexpand(True)
        self.code_stack.add_named(code_scroller, "text")
        self.code_stack.add_named(self.code_status, "status")
        self.code_stack.set_visible_child_name("text")
        code_page.append(self.code_stack)

        self.files_stack.add_named(code_page, "code")
        self.files_stack.set_visible_child_name("list")
        page.append(self.files_stack)
        return page

    # ------------------------------------------------------------- preview
    def _build_preview_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        page.set_vexpand(True)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        bar.add_css_class("preview-bar")

        self.back_button = self._icon_button("chevron-left", "Voltar", lambda: self._nav("back"), 12)
        self.forward_button = self._icon_button("chevron-right", "Avançar", lambda: self._nav("forward"), 12)
        self.reload_button = self._icon_button("refresh", "Recarregar", lambda: self._nav("reload"), 12)
        for button in (self.back_button, self.forward_button, self.reload_button):
            button.set_sensitive(False)
            bar.append(button)

        self.url_entry = Gtk.Entry()
        self.url_entry.add_css_class("preview-url")
        self.url_entry.set_hexpand(True)
        # The panel can be as narrow as 330px: keep the URL field shrinkable so
        # the selection toggle is never clipped off the edge.
        self.url_entry.set_width_chars(6)
        self.url_entry.set_max_width_chars(28)
        self.url_entry.set_placeholder_text("http://localhost:5173 ou arquivo do workspace")
        self.url_entry.set_input_purpose(Gtk.InputPurpose.URL)
        self.url_entry.set_tooltip_text("Endereço do preview")
        _set_accessible_label(self.url_entry, "Endereço do preview")
        self.url_entry.connect("activate", self._url_entered)
        bar.append(self.url_entry)

        self.select_toggle = Gtk.ToggleButton()
        self.select_toggle.add_css_class("flat")
        self.select_toggle.add_css_class("icon-button")
        self.select_toggle.set_child(icon("edit-select-all-symbolic", 15))
        self.select_toggle.set_tooltip_text("Selecionar elementos da página")
        _set_accessible_label(self.select_toggle, "Selecionar elementos da página")
        self.select_toggle.set_sensitive(self._webview is not None)
        self.select_toggle.connect("toggled", self._toggle_selecting)
        bar.append(self.select_toggle)
        page.append(bar)

        self.preview_frame = Gtk.Box()
        self.preview_frame.add_css_class("preview-frame")
        self.preview_frame.set_vexpand(True)

        self.preview_stack = Gtk.Stack()
        self.preview_stack.set_vexpand(True)
        self.preview_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

        empty = Adw.StatusPage()
        empty.set_icon_name("video-display-symbolic")
        empty.set_title("Nada no preview")
        empty.set_description("Abra um HTML, uma imagem ou uma URL de desenvolvimento para ver aqui.")
        empty.set_vexpand(True)
        self.preview_stack.add_named(empty, "empty")

        self.picture = Gtk.Picture()
        self.picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self.picture.set_can_shrink(True)
        self.picture.set_vexpand(True)
        self.picture.set_hexpand(True)
        _set_accessible_label(self.picture, "Imagem do workspace")
        self.preview_stack.add_named(self.picture, "picture")

        if self._webview is not None:
            self.preview_stack.add_named(self._webview, "web")
            self.preview_stack.set_visible_child_name("empty")
        else:
            self.browser_button = Gtk.Button(label="Abrir no navegador")
            self.browser_button.add_css_class("pill")
            self.browser_button.set_halign(Gtk.Align.CENTER)
            self.browser_button.set_sensitive(False)
            self.browser_button.connect("clicked", lambda _button: self._launch_external())
            fallback = Adw.StatusPage()
            fallback.set_icon_name("applications-internet-symbolic")
            fallback.set_title("Preview embutido indisponível")
            fallback.set_description(
                "O painel precisa do WebKitGTK 6.0 para mostrar páginas embutidas. "
                "A lista de arquivos e o modo código continuam funcionando; "
                "a página pode ser aberta no navegador do sistema."
            )
            fallback.set_child(self.browser_button)
            fallback.set_vexpand(True)
            self.preview_stack.add_named(fallback, "fallback")
            self.preview_stack.set_visible_child_name("fallback")
        self.preview_frame.append(self.preview_stack)
        page.append(self.preview_frame)

        selection_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        selection_box.add_css_class("selection-bar")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.selection_count = Gtk.Label(label="Nenhum elemento selecionado")
        self.selection_count.add_css_class("selection-count")
        self.selection_count.set_hexpand(True)
        self.selection_count.set_halign(Gtk.Align.START)
        self.selection_count.set_ellipsize(Pango.EllipsizeMode.END)
        row.append(self.selection_count)

        self.clear_button = Gtk.Button(label="Limpar")
        self.clear_button.add_css_class("flat")
        self.clear_button.set_tooltip_text("Desmarcar os elementos do preview")
        self.clear_button.set_sensitive(False)
        self.clear_button.connect("clicked", lambda _button: self.clear_selection())
        row.append(self.clear_button)

        self.finish_button = Gtk.Button(label="Concluir")
        self.finish_button.add_css_class("selection-send")
        self.finish_button.set_tooltip_text("Enviar os elementos selecionados para o rascunho")
        self.finish_button.set_sensitive(False)
        self.finish_button.connect("clicked", lambda _button: self.finish_selection())
        row.append(self.finish_button)
        selection_box.append(row)

        self.selection_hint = Gtk.Label(
            label="Selecione os elementos; o agente recebe a lista numerada e você descreve o ajuste."
        )
        self.selection_hint.add_css_class("selection-hint")
        self.selection_hint.set_halign(Gtk.Align.START)
        self.selection_hint.set_xalign(0.0)
        self.selection_hint.set_wrap(True)
        selection_box.append(self.selection_hint)
        page.append(selection_box)
        return page

    # ------------------------------------------------------- arquivos (ação)
    def set_workspace(self, workspace: str | Path) -> None:
        """Troca a pasta exibida; chamado pelo controlador quando ela muda."""
        try:
            path = Path(workspace).expanduser()
        except (TypeError, ValueError):
            return
        key = str(path)
        if key == self._workspace_key:
            return
        self._workspace_key = key
        self.workspace = path
        self._relative = ""
        self.files_stack.set_visible_child_name("list")
        self.refresh_tree()

    def refresh_tree(self) -> None:
        """Relê a pasta atual pelo controlador (nunca pelo filesystem direto)."""
        self._clear_rows()
        try:
            listing = self.controller.list_dir(self._relative)
        except (WebError, OSError) as exc:
            if self._relative:
                self._relative = ""
                self.refresh_tree()
                return
            message = str(exc) or "Não foi possível listar a pasta."
            self.list_placeholder.set_text(message)
            self._sync_path_label()
            self.up_button.set_sensitive(False)
            return

        self._relative = self._clean_rel(listing.get("path"))
        self._sync_path_label()
        entries = listing.get("entries") or []
        if not entries:
            self.list_placeholder.set_text("Esta pasta está vazia.")
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            self.listbox.append(self._build_row(entry))
        self.up_button.set_sensitive(bool(self._relative))

    @staticmethod
    def _clean_rel(value: Any) -> str:
        """O controlador devolve ``"."`` para a raiz; o painel usa ``""``."""
        text = str(value or "").strip().strip("/")
        return "" if text in {"", "."} else text

    def _clear_rows(self) -> None:
        child = self.listbox.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.listbox.remove(child)
            child = nxt

    def _sync_path_label(self) -> None:
        root = Path(self.controller.workspace_root())
        name = root.name or str(root)
        text = name if not self._relative else f"{name} / {self._relative}"
        self.path_label.set_text(text)
        full = str(root / self._relative) if self._relative else str(root)
        self.path_label.set_tooltip_text(full)

    def _build_row(self, entry: dict[str, Any]) -> Gtk.ListBoxRow:
        name = str(entry.get("name") or "")
        relative = str(entry.get("path") or "")
        is_dir = entry.get("type") == "dir"
        hidden = bool(entry.get("hidden"))

        row = Gtk.ListBoxRow()
        row.set_activatable(True)
        row.set_tooltip_text(f"{relative or name}\n{'pasta' if is_dir else 'arquivo'}")
        row.connect(
            "activate",
            lambda _row, rel=relative, directory=is_dir: self._activate_row(rel, directory),
        )

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.set_margin_top(5)
        box.set_margin_bottom(5)
        box.set_margin_start(8)
        box.set_margin_end(10)
        box.append(icon("folder", 16, "secondary") if is_dir else self._file_icon(name))

        label = Gtk.Label(label=name)
        label.set_xalign(0.0)
        label.set_hexpand(True)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_single_line_mode(True)
        if hidden:
            label.add_css_class("dim-label")
        box.append(label)

        if not is_dir:
            size = Gtk.Label(label=_format_size(int(entry.get("size") or 0)))
            size.add_css_class("file-path")
            size.set_valign(Gtk.Align.CENTER)
            box.append(size)

        row.set_child(box)
        _set_accessible_label(row, f"{'Pasta' if is_dir else 'Arquivo'} {name}")
        return row

    def _file_icon(self, name: str) -> Gtk.Image:
        """Ícone simbólico do tipo de conteúdo vindo do tema do sistema."""
        candidates: list[str] = []
        try:
            content_type, _uncertain = Gio.content_type_guess(name, None)
            gicon = Gio.content_type_get_icon(content_type)
            get_names = getattr(gicon, "get_names", None)
            if callable(get_names):
                candidates = [str(item) for item in get_names() or []]
        except (AttributeError, TypeError, GLib.Error):  # pragma: no cover - defensivo
            candidates = []

        # Só nomes simbólicos: o painel nunca usa ícones coloridos de terceiros.
        symbolic = [item for item in candidates if item.endswith("-symbolic")]
        fallback = "text-x-generic-symbolic"
        chosen = ""
        display = Gdk.Display.get_default()
        theme = Gtk.IconTheme.get_for_display(display) if display is not None else None
        if theme is not None:
            chosen = next((item for item in symbolic if theme.has_icon(item)), "")
        elif symbolic:
            chosen = symbolic[0]
        if not chosen:
            chosen = fallback

        image = Gtk.Image.new_from_icon_name(chosen)
        image.set_pixel_size(16)
        return image

    def _activate_row(self, relative: str, is_dir: bool) -> None:
        if is_dir:
            self._navigate(relative)
        else:
            self._open_relative(relative)

    def _navigate(self, relative: str | None) -> None:
        preferred = relative if relative is not None else ""
        try:
            listing = self.controller.list_dir(preferred)
        except (WebError, OSError):
            return
        self._relative = self._clean_rel(listing.get("path"))
        self.refresh_tree()

    def _go_up(self) -> None:
        if not self._relative:
            return
        parent = Path(self._relative).parent
        self._navigate("" if str(parent) in {"", "."} else str(parent))

    def _back_to_list(self) -> None:
        self.files_stack.set_visible_child_name("list")

    def show_files(self) -> None:
        self._stack.set_visible_child_name("files")

    # ------------------------------------------------------- visualizador
    def open_file(self, path: str | Path) -> None:
        """Abre um arquivo do workspace na aba Arquivos ou no preview."""
        relative = self._relative_for(path)
        if not relative:
            return
        self._open_relative(relative)

    def _open_relative(self, relative: str) -> None:
        target = self._workspace_path(relative)
        if target is None or not target.is_file():
            # nomes soltos (ex.: digitados no campo de URL) resolvem na pasta atual
            if self._relative and "/" not in relative:
                nested = f"{self._relative}/{relative}"
                target = self._workspace_path(nested)
                if target is not None and target.is_file():
                    relative = nested
        if target is None or not target.is_file():
            return
        if is_html(target) or target.suffix.lower() in IMAGE_SUFFIXES:
            self.show_preview()
            self.load_uri(target.as_uri())
            return
        self._show_code(relative)

    def _show_code(self, relative: str) -> None:
        target = self._workspace_path(relative)
        if target is None or not target.is_file():
            return
        label = "/" + str(relative).lstrip("/")
        self.code_label.set_text(label)
        self.code_label.set_tooltip_text(str(target))
        try:
            payload = self.controller.read_file(relative)
        except WebError as exc:
            status = int(getattr(exc, "status", 400) or 400)
            if status == 415:
                self._show_code_warning(
                    "Arquivo binário",
                    "Este arquivo não é texto. Se for uma imagem ou documento, abra no preview.",
                )
            else:
                self._show_code_warning("Não foi possível abrir", str(exc) or "Falha ao ler o arquivo.")
            self.code_note.set_visible(False)
            self.show_files()
            self.files_stack.set_visible_child_name("code")
            return

        content = str(payload.get("content") or "")
        self.code_view.get_buffer().set_text(content)
        buffer = self.code_view.get_buffer()
        buffer.place_cursor(buffer.get_start_iter())
        note = _format_size(int(payload.get("size") or 0))
        if payload.get("truncated"):
            note = f"{note} · visualização parcial (arquivo grande)" if note else "visualização parcial"
        self.code_note.set_text(note)
        self.code_note.set_visible(bool(note))
        self.code_stack.set_visible_child_name("text")
        self.show_files()
        self.files_stack.set_visible_child_name("code")

    def _show_code_warning(self, title: str, description: str) -> None:
        self.code_stack.set_visible_child_name("status")
        self.code_status.set_title(title)
        self.code_status.set_description(description)

    # ------------------------------------------------------------- preview
    def show_preview(self) -> None:
        self._stack.set_visible_child_name("preview")

    def open_target(self, target: dict[str, Any]) -> None:
        """Abre ``{"kind": "url"|"html"|"file", "url": ..., "path": ...}``."""
        if not isinstance(target, dict):
            return
        kind = str(target.get("kind") or "")
        url = str(target.get("url") or "")
        path = str(target.get("path") or "")

        if kind == "url" or (url.startswith(("http://", "https://")) and not path):
            self.open_url(url)
            return
        if path:
            relative = self._relative_for(path)
            if relative:
                self._open_relative(relative)
            return
        if url.startswith("file://"):
            self.show_preview()
            self.load_uri(url)

    def open_url(self, url: str) -> None:
        uri = self._normalize_uri(url)
        if not uri:
            return
        self.show_preview()
        self.load_uri(uri)

    def load_uri(self, uri: str) -> None:
        value = str(uri or "").strip()
        if not value or not self._is_allowed_uri(value):
            return
        self._last_uri = value
        self.url_entry.set_text(self._display_location(value))
        self.url_entry.set_tooltip_text(value)
        parsed = urlparse(value)
        if parsed.scheme == "file":
            path = Path(url2pathname(unquote(parsed.path)))
            if path.suffix.lower() in IMAGE_SUFFIXES:
                try:
                    self.picture.set_file(Gio.File.new_for_path(str(path)))
                    self.preview_stack.set_visible_child_name("picture")
                    self._sync_browser_button()
                    return
                except GLib.Error:
                    pass
        if self._webview is None:
            self.preview_stack.set_visible_child_name("fallback")
            self._sync_browser_button()
            return
        self.preview_stack.set_visible_child_name("web")
        try:
            self._webview.load_uri(value)
        except GLib.Error:
            pass

    def _display_location(self, uri: str) -> str:
        """Caminho curto para arquivos do workspace; URL inteira para o resto."""
        try:
            parsed = urlparse(uri)
        except ValueError:
            return uri
        if parsed.scheme != "file":
            return uri
        path = Path(url2pathname(unquote(parsed.path)))
        relative = self.controller.relative_path(path)
        if relative and not str(relative).startswith(".."):
            return "/" + str(relative).lstrip("/")
        return uri

    def _normalize_uri(self, value: str, guess: bool = False) -> str:
        """Valida a URL; com ``guess`` assume http para hosts digitados."""
        text = str(value or "").strip()
        if not text:
            return ""
        parsed = urlparse(text)
        if parsed.scheme:
            return text if self._is_allowed_uri(text) else ""
        if not guess:
            return ""
        target = self._workspace_path(text)
        if target is not None and target.is_file():
            return target.as_uri()
        if " " in text:
            return ""
        return "http://" + text

    def _url_entered(self, entry: Gtk.Entry) -> None:
        text = entry.get_text().strip()
        if text.startswith("/"):
            # Absolute paths are workspace-relative here, never http:// hosts.
            self._open_relative(text.lstrip("/"))
            return
        uri = self._normalize_uri(text, guess=True)
        if not uri:
            return
        self.load_uri(uri)

    def _is_allowed_uri(self, uri: str) -> bool:
        """http(s) ou ``file://`` dentro do workspace."""
        try:
            parsed = urlparse(uri)
        except ValueError:
            return False
        if parsed.scheme in {"http", "https"}:
            return bool(parsed.netloc)
        if parsed.scheme != "file":
            return False
        try:
            path = Path(url2pathname(unquote(parsed.path))).resolve()
            root = Path(self.controller.workspace_root()).expanduser().resolve()
        except (OSError, ValueError):
            return False
        return path == root or root in path.parents

    def _launch_external(self) -> None:
        uri = self._last_uri
        if not uri or not self._is_allowed_uri(uri):
            return
        try:
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except GLib.Error:
            pass

    def _sync_browser_button(self) -> None:
        if self._webview is not None:
            return
        if getattr(self, "browser_button", None) is None:
            return
        self.browser_button.set_sensitive(bool(self._last_uri) and self._is_allowed_uri(self._last_uri))
        if self._last_uri:
            self.browser_button.set_tooltip_text(f"Abrir no navegador: {self._last_uri}")

    def _nav(self, action: str) -> None:
        if self._webview is None:
            return
        try:
            if action == "back" and self._webview.can_go_back():
                self._webview.go_back()
            elif action == "forward" and self._webview.can_go_forward():
                self._webview.go_forward()
            elif action == "reload":
                self._webview.reload()
        except GLib.Error:
            pass

    def _sync_nav(self) -> None:
        if self._webview is None:
            return
        try:
            self.back_button.set_sensitive(self._webview.can_go_back())
            self.forward_button.set_sensitive(self._webview.can_go_forward())
        except GLib.Error:  # pragma: no cover - defensivo
            pass

    def _on_load_changed(self, _webview, event) -> None:
        if WebKit is None:
            return
        if event != WebKit.LoadEvent.FINISHED:
            return
        try:
            uri = self._webview.get_uri() or ""
        except GLib.Error:  # pragma: no cover - defensivo
            uri = ""
        if uri:
            self._last_uri = uri
            self.url_entry.set_text(self._display_location(uri))
            self.url_entry.set_tooltip_text(uri)
        self._sync_nav()
        if self._selecting:
            self._eval(SELECT_SCRIPT)

    def _toggle_selecting(self, button: Gtk.ToggleButton) -> None:
        self._selecting = bool(button.get_active())
        if self._webview is None:
            self.select_toggle.set_sensitive(False)
            return
        self._eval(SELECT_SCRIPT if self._selecting else DISABLE_SCRIPT)

    def _eval(self, script: str) -> None:
        if self._webview is None:
            return
        try:
            self._webview.evaluate_javascript(script, -1, None, None, None, None, None)
        except (GLib.Error, TypeError):
            pass

    # ------------------------------------------------------------- seleção
    def start_selection(self) -> None:
        self.show_preview()
        if self._webview is None:
            self.selection_hint.set_text(
                "A seleção de elementos exige o preview embutido (WebKitGTK 6.0)."
            )
            self.select_toggle.set_sensitive(False)
            return
        self.selection_hint.set_text(
            "Selecione os elementos; o agente recebe a lista numerada e você descreve o ajuste."
        )
        self.select_toggle.set_active(True)

    def _on_selection_message(self, _manager, value) -> None:
        raw = ""
        for attribute, args in (("to_json", (0,)), ("to_string", ())):
            method = getattr(value, attribute, None)
            if not callable(method):
                continue
            try:
                raw = str(method(*args))
            except (TypeError, GLib.Error):
                continue
            if raw:
                break
        if not raw:
            return
        try:
            elements = parse_selection(raw)
        except PreviewError:
            return
        self._elements = elements
        try:
            self.controller.set_selection(elements)
        except WebError:
            pass
        self._update_selection_ui()

    def _update_selection_ui(self) -> None:
        count = len(self._elements)
        if count:
            self.selection_count.set_text(f"{count} elemento(s) selecionado(s) — #1 a #{count}")
        else:
            self.selection_count.set_text("Nenhum elemento selecionado")
        self.finish_button.set_sensitive(bool(count))
        self.clear_button.set_sensitive(bool(count))

    def clear_selection(self) -> None:
        self._elements = []
        try:
            self.controller.clear_selection()
        except WebError:
            pass
        self._eval(CLEAR_SCRIPT)
        self._update_selection_ui()

    def finish_selection(self) -> None:
        if not self._elements:
            return
        elements = list(self._elements)
        try:
            text = self.controller.selection.text()
        except (AttributeError, PreviewError):  # pragma: no cover - defensivo
            text = ""
        if not text:
            text = selection_text(elements)
        if not text:
            return
        self.on_selection(text, elements)
        self._elements = []
        try:
            self.controller.clear_selection()
        except WebError:
            pass
        self._eval(CLEAR_SCRIPT)
        self._update_selection_ui()
        if self.select_toggle.get_active():
            self.select_toggle.set_active(False)
        else:
            self._eval(DISABLE_SCRIPT)

    def show_theme_prompt(self) -> None:
        if self.on_generate_theme:
            self.on_generate_theme()

    # ------------------------------------------------------------ caminhos
    def _relative_for(self, value: str | Path) -> str:
        raw = str(value or "").strip()
        if not raw:
            return ""
        parsed = urlparse(raw)
        if parsed.scheme == "file":
            raw = url2pathname(unquote(parsed.path))
        candidate = Path(raw).expanduser()
        if candidate.is_absolute():
            return str(self.controller.relative_path(candidate))
        return raw.lstrip("/")

    def _workspace_path(self, relative: str | Path) -> Path | None:
        try:
            root = Path(self.controller.workspace_root()).expanduser().resolve()
        except (OSError, ValueError):
            return None
        raw = str(relative or "").strip()
        if urlparse(raw).scheme == "file":
            raw = url2pathname(unquote(urlparse(raw).path))
        try:
            candidate = (root / raw.lstrip("/")).resolve()
        except (OSError, ValueError):
            return None
        if candidate != root and root not in candidate.parents:
            return None
        return candidate
