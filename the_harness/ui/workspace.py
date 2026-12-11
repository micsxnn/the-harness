"""Workspace panel: folder tree, code view and the selectable preview/browser."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango

try:
    gi.require_version("WebKit", "6.0")
    from gi.repository import WebKit  # type: ignore
except (ValueError, ImportError):  # pragma: no cover - depends on the host
    WebKit = None  # type: ignore

from ..core.preview import SelectionState, is_html, parse_selection, selection_text
from .icons import icon

SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
MAX_TREE_ENTRIES = 1500
MAX_CODE_BYTES = 1_500_000
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp"}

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


class WorkspacePanel(Gtk.Box):
    """Right-hand panel with the project tree and an in-app browser preview."""

    def __init__(
        self,
        workspace: str | Path,
        on_selection: Callable[[str, list[dict[str, str]]], None],
        on_generate_theme: Callable[[], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.add_css_class("workspace-panel")
        self.set_size_request(370, -1)
        self.set_vexpand(True)
        self.workspace = Path(workspace).expanduser().resolve()
        self.on_selection = on_selection
        self.on_generate_theme = on_generate_theme
        self.on_close = on_close
        self.selection_state = SelectionState()
        self._elements: list[dict[str, str]] = []
        self._tree_count = 0
        self._selecting = False
        self._webview = None
        self._content_manager = None
        try:
            if WebKit is not None:
                self._webview = WebKit.WebView()
                self._webview.set_hexpand(True)
                self._webview.set_vexpand(True)
                self._content_manager = self._webview.get_user_content_manager()
                self._content_manager.register_script_message_handler("harness")
                self._content_manager.connect("script-message-received::harness", self._on_selection_message)
                self._webview.connect("load-changed", self._on_load_changed)
        except Exception:
            self._webview = None
            self._content_manager = None

        self.stack = Gtk.Stack()
        self.stack.set_vexpand(True)
        self._build_header()
        self.append(self.stack)
        self.stack.add_named(self._build_files(), "files")
        self.stack.add_named(self._build_preview(), "preview")
        self.stack.set_visible_child_name("files")
        self.refresh_tree()

    # ------------------------------------------------------------- structure
    def _build_header(self) -> None:
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header.add_css_class("panel-header")
        title = Gtk.Label(label="WORKSPACE")
        title.add_css_class("panel-title")
        title.set_hexpand(True)
        title.set_halign(Gtk.Align.START)
        header.append(title)
        self.files_tab = Gtk.ToggleButton(label="Pastas")
        self.files_tab.add_css_class("panel-tab")
        self.files_tab.set_active(True)
        self.files_tab.connect("toggled", lambda b: b.get_active() and self.stack.set_visible_child_name("files"))
        self.preview_tab = Gtk.ToggleButton(label="Preview")
        self.preview_tab.add_css_class("panel-tab")
        self.preview_tab.set_group(self.files_tab)
        self.preview_tab.connect("toggled", lambda b: b.get_active() and self.stack.set_visible_child_name("preview"))
        header.append(self.files_tab)
        header.append(self.preview_tab)
        close = Gtk.Button()
        close.add_css_class("icon-button")
        close.set_child(icon("x", 13))
        close.set_tooltip_text("Fechar painel")
        close.connect("clicked", lambda _b: self.on_close and self.on_close())
        header.append(close)
        self.append(header)

    def _build_files(self) -> Gtk.Widget:
        self.files_stack = Gtk.Stack()
        self.files_stack.set_vexpand(True)
        tree_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        tree_page.add_css_class("panel-body")
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        toolbar.set_margin_top(5)
        toolbar.set_margin_bottom(5)
        toolbar.set_margin_start(7)
        toolbar.set_margin_end(7)
        self.folder_label = Gtk.Label(label=self.workspace.name or str(self.workspace))
        self.folder_label.add_css_class("file-path")
        self.folder_label.set_hexpand(True)
        self.folder_label.set_halign(Gtk.Align.START)
        self.folder_label.set_ellipsize(Pango.EllipsizeMode.END)
        toolbar.append(self.folder_label)
        refresh = Gtk.Button()
        refresh.add_css_class("icon-button")
        refresh.set_child(icon("history", 13))
        refresh.set_tooltip_text("Atualizar árvore de arquivos")
        refresh.connect("clicked", lambda _b: self.refresh_tree())
        toolbar.append(refresh)
        tree_page.append(toolbar)
        self.tree_store = Gtk.TreeStore(str, str, bool)
        self.tree_view = Gtk.TreeView(model=self.tree_store)
        self.tree_view.add_css_class("file-tree")
        self.tree_view.set_headers_visible(False)
        renderer = Gtk.CellRendererText()
        renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
        column = Gtk.TreeViewColumn("Arquivos", renderer, text=0)
        column.set_expand(True)
        self.tree_view.append_column(column)
        self.tree_view.connect("row-activated", self._row_activated)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(self.tree_view)
        scroll.set_vexpand(True)
        tree_page.append(scroll)
        self.files_stack.add_named(tree_page, "tree")

        code_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        code_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        code_header.add_css_class("panel-header")
        back = Gtk.Button()
        back.add_css_class("icon-button")
        back.set_child(icon("chevron-right", 13))
        back.set_tooltip_text("Voltar para a árvore")
        back.connect("clicked", lambda _b: self.files_stack.set_visible_child_name("tree"))
        code_header.append(back)
        self.code_label = Gtk.Label(label="")
        self.code_label.add_css_class("file-path")
        self.code_label.set_hexpand(True)
        self.code_label.set_halign(Gtk.Align.START)
        self.code_label.set_ellipsize(Pango.EllipsizeMode.END)
        code_header.append(self.code_label)
        code_page.append(code_header)
        self.code_view = Gtk.TextView()
        self.code_view.add_css_class("code-view")
        self.code_view.set_editable(False)
        self.code_view.set_monospace(True)
        self.code_view.set_wrap_mode(Gtk.WrapMode.NONE)
        code_scroll = Gtk.ScrolledWindow()
        code_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        code_scroll.set_child(self.code_view)
        code_scroll.set_vexpand(True)
        code_page.append(code_scroll)
        self.files_stack.add_named(code_page, "code")
        self.files_stack.set_visible_child_name("tree")
        return self.files_stack

    def _build_preview(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        bar.add_css_class("preview-bar")
        for name, tooltip, callback in (
            ("corner-down-left", "Voltar", lambda: self._nav("back")),
            ("chevron-right", "Avançar", lambda: self._nav("forward")),
            ("history", "Recarregar", lambda: self._nav("reload")),
        ):
            button = Gtk.Button()
            button.add_css_class("icon-button")
            button.set_child(icon(name, 12))
            button.set_tooltip_text(tooltip)
            button.connect("clicked", lambda _b, cb=callback: cb())
            bar.append(button)
        self.url_entry = Gtk.Entry()
        self.url_entry.add_css_class("preview-url")
        self.url_entry.set_hexpand(True)
        self.url_entry.set_placeholder_text("http://localhost:5173 ou página aberta…")
        self.url_entry.connect("activate", self._url_entered)
        bar.append(self.url_entry)
        self.select_toggle = Gtk.ToggleButton(label="Selecionar")
        self.select_toggle.add_css_class("select-toggle")
        self.select_toggle.set_tooltip_text("Clique nos elementos da página para selecioná-los")
        self.select_toggle.set_sensitive(self._webview is not None)
        self.select_toggle.connect("toggled", self._toggle_selecting)
        bar.append(self.select_toggle)
        page.append(bar)
        self.preview_frame = Gtk.Box()
        self.preview_frame.add_css_class("preview-frame")
        self.preview_frame.set_vexpand(True)
        if self._webview is not None:
            self.preview_frame.append(self._webview)
        else:
            fallback = Gtk.Label(
                label="WebKitGTK 6 não está instalado.\nA árvore de pastas e o modo código continuam disponíveis."
            )
            fallback.add_css_class("preview-empty")
            fallback.set_wrap(True)
            self.preview_frame.append(fallback)
        page.append(self.preview_frame)
        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        bottom.add_css_class("selection-bar")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.selection_count = Gtk.Label(label="Nenhum elemento selecionado")
        self.selection_count.add_css_class("selection-count")
        self.selection_count.set_hexpand(True)
        self.selection_count.set_halign(Gtk.Align.START)
        row.append(self.selection_count)
        clear = Gtk.Button(label="Limpar")
        clear.add_css_class("flat")
        clear.connect("clicked", lambda _b: self.clear_selection())
        row.append(clear)
        self.finish_button = Gtk.Button(label="Concluir")
        self.finish_button.add_css_class("selection-send")
        self.finish_button.set_sensitive(False)
        self.finish_button.connect("clicked", lambda _b: self.finish_selection())
        row.append(self.finish_button)
        bottom.append(row)
        hint = Gtk.Label(label="Selecione os elementos; o agente recebe a lista numerada e você descreve o ajuste.")
        hint.add_css_class("selection-hint")
        hint.set_halign(Gtk.Align.START)
        hint.set_wrap(True)
        bottom.append(hint)
        page.append(bottom)
        return page

    # ----------------------------------------------------------------- files
    def set_workspace(self, workspace: str | Path) -> None:
        self.workspace = Path(workspace).expanduser().resolve()
        self.folder_label.set_text(self.workspace.name or str(self.workspace))
        self.refresh_tree()

    def refresh_tree(self) -> None:
        self.tree_store.clear()
        self._tree_count = 0
        if not self.workspace.is_dir():
            return
        root_iter = self.tree_store.append(None, ["▸ " + (self.workspace.name or str(self.workspace)), str(self.workspace), True])
        self._fill(root_iter, self.workspace, 0)
        self.tree_view.expand_row(Gtk.TreePath.new_first(), True)

    def _fill(self, parent, directory: Path, depth: int) -> None:
        if depth > 10 or self._tree_count >= MAX_TREE_ENTRIES:
            return
        try:
            entries = sorted(
                directory.iterdir(),
                key=lambda item: (item.is_file(), item.name.casefold()),
            )
        except OSError:
            return
        for entry in entries:
            if self._tree_count >= MAX_TREE_ENTRIES:
                return
            if entry.name.startswith(".") or entry.name in SKIP_DIRS:
                continue
            try:
                is_dir = entry.is_dir() and not entry.is_symlink()
            except OSError:
                continue
            label = ("▸ " if is_dir else "   ") + entry.name
            row = self.tree_store.append(parent, [label, str(entry), is_dir])
            self._tree_count += 1
            if is_dir:
                self._fill(row, entry, depth + 1)

    def _row_activated(self, _view, path: Gtk.TreePath, _column) -> None:
        row = self.tree_store.get_iter(path)
        value = self.tree_store.get_value(row, 1)
        is_dir = bool(self.tree_store.get_value(row, 2))
        if is_dir:
            if self.tree_view.row_expanded(path):
                self.tree_view.collapse_row(path)
            else:
                self.tree_view.expand_row(path, False)
            return
        self.open_file(value)

    def open_file(self, path: str | Path) -> None:
        file = Path(path).expanduser().resolve()
        if not file.is_relative_to(self.workspace) or not file.is_file():
            return
        if is_html(file) or file.suffix.lower() in IMAGE_SUFFIXES:
            self.show_preview()
            self.load_uri(file.as_uri())
            self.url_entry.set_text(str(file))
            return
        try:
            raw = file.read_bytes()[:MAX_CODE_BYTES]
        except OSError:
            return
        if b"\x00" in raw:
            text = "(arquivo binário; visualize-o no preview)"
        else:
            text = raw.decode("utf-8", errors="replace")
        self.code_label.set_text(str(file.relative_to(self.workspace)))
        self.code_view.get_buffer().set_text(text)
        self.files_stack.set_visible_child_name("code")
        self.show_files()

    # --------------------------------------------------------------- preview
    def show_files(self) -> None:
        self.files_tab.set_active(True)
        self.stack.set_visible_child_name("files")

    def show_preview(self) -> None:
        self.preview_tab.set_active(True)
        self.stack.set_visible_child_name("preview")

    def open_target(self, target: dict[str, Any]) -> None:
        self.show_preview()
        url = str(target.get("url") or "")
        if target.get("kind") == "url" or is_html(target.get("path") or ""):
            self.load_uri(url)
        elif target.get("path"):
            self.open_file(target["path"])

    def open_url(self, url: str) -> None:
        self.show_preview()
        self.load_uri(url)

    def load_uri(self, uri: str) -> None:
        if not uri:
            return
        parsed = urlparse(uri)
        if parsed.scheme == "file":
            path = Path(url2pathname(unquote(parsed.path))).resolve()
            if not path.is_relative_to(self.workspace):
                return
        elif parsed.scheme not in {"http", "https"}:
            return
        self.url_entry.set_text(uri)
        if self._webview is not None:
            try:
                self._webview.load_uri(uri)
            except Exception:
                pass

    def _url_entered(self, entry: Gtk.Entry) -> None:
        value = entry.get_text().strip()
        if not value:
            return
        if not value.startswith(("http://", "https://", "file://")):
            candidate = Path(value).expanduser()
            if candidate.is_file():
                value = candidate.resolve().as_uri()
            else:
                value = "http://" + value
        self.load_uri(value)

    def _nav(self, action: str) -> None:
        if self._webview is None:
            return
        if action == "back":
            self._webview.go_back()
        elif action == "forward":
            self._webview.go_forward()
        elif action == "reload":
            self._webview.reload()

    def _on_load_changed(self, _webview, event) -> None:
        if WebKit is None:
            return
        if event == WebKit.LoadEvent.FINISHED:
            try:
                uri = self._webview.get_uri() or ""
                if uri:
                    self.url_entry.set_text(uri)
            except Exception:
                pass
            if self._selecting:
                self._eval(SELECT_SCRIPT)

    def _toggle_selecting(self, button: Gtk.ToggleButton) -> None:
        self._selecting = bool(button.get_active())
        if self._webview is None:
            return
        self._eval(SELECT_SCRIPT if self._selecting else DISABLE_SCRIPT)

    def start_selection(self) -> None:
        self.show_preview()
        self.select_toggle.set_active(True)

    def _eval(self, script: str) -> None:
        if self._webview is None:
            return
        try:
            self._webview.evaluate_javascript(script, -1, None, None, None, None, None)
        except Exception:
            pass

    def _on_selection_message(self, _manager, value) -> None:
        try:
            if hasattr(value, "to_json"):
                raw = value.to_json(0)
            elif hasattr(value, "to_string"):
                raw = value.to_string()
            else:
                raw = str(value)
            elements = parse_selection(raw)
        except Exception:
            return
        self._elements = elements
        self.selection_state.update(elements)
        count = len(elements)
        if count:
            self.selection_count.set_text(f"{count} elemento(s) selecionado(s) — #1 a #{count}")
        else:
            self.selection_count.set_text("Nenhum elemento selecionado")
        self.finish_button.set_sensitive(bool(elements))

    def clear_selection(self) -> None:
        self._elements = []
        self.selection_state.update([])
        self.selection_count.set_text("Nenhum elemento selecionado")
        self.finish_button.set_sensitive(False)
        self._eval(CLEAR_SCRIPT)

    def finish_selection(self) -> None:
        if not self._elements:
            return
        text = selection_text(self._elements)
        self.on_selection(text, list(self._elements))
        self._elements = []
        self.selection_count.set_text("Nenhum elemento selecionado")
        self.finish_button.set_sensitive(False)
        self._eval(CLEAR_SCRIPT)
        self.select_toggle.set_active(False)
        self._eval(DISABLE_SCRIPT)

    def show_theme_prompt(self) -> None:
        if self.on_generate_theme:
            self.on_generate_theme()