"""The native window: sessions, conversation, composer and workspace panel.

The window is a GTK4/libadwaita front-end over :class:`WebController`, the
same headless controller used by the web interface. Every product behavior —
sessions, approvals, plan mode, context budget, previews and themes — lives in
the controller, so the native UI is only a new face on the same runtime.
"""

from __future__ import annotations

import queue
import time
from pathlib import Path
from typing import Any

import gi

gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from ..core.plan import plan_from_messages
from ..paths import resource_path
from ..version import APP_AUTHOR, APP_NAME, APP_REPO, APP_VERSION
from ..web.controller import WebController, WebError
from .chat import ChatView
from .composer import Composer
from .icons import icon
from .plan import PlanPanel
from .settings import SettingsDialog
from .sidebar import Sidebar
from .theme_picker import ThemePicker
from .workspace import WorkspacePanel


from .helpers import _short_model, provider_ready


class HarnessWindow(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application, controller: WebController, theme_manager):
        super().__init__(application=application, title=APP_NAME)
        self.controller = controller
        self.config = controller.config
        self.theme = theme_manager

        width = int(self.config.data.get("window_width") or 1280)
        height = int(self.config.data.get("window_height") or 840)
        self.set_default_size(width, height)
        self.set_size_request(1024, 640)

        self._state: dict[str, Any] = controller.state()
        self._channel = controller.bus.subscribe()
        self._settings: SettingsDialog | None = None
        self._theme_picker: ThemePicker | None = None
        self._model_popover: Gtk.Popover | None = None
        self._poll_source = GLib.timeout_add(35, self._poll_events)

        self._build_actions()
        self._build_ui()
        self._apply_state(self._state, render_session=True)
        self._apply_theme_record(self._state["config"].get("custom_theme_record"))

        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_destroy)

    # ------------------------------------------------------------- structure
    def _build_actions(self) -> None:
        actions = {
            "new-session": self.new_session,
            "settings": self.open_settings,
            "toggle-sidebar": self.toggle_sidebar,
            "toggle-workspace": self.toggle_workspace,
            "stop": self.stop,
            "focus-composer": lambda: self.composer.focus(),
            "about": self.show_about,
        }
        for name, callback in actions.items():
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _action, _params, cb=callback: cb())
            self.add_action(action)

    def _build_ui(self) -> None:
        self.toolbar = Adw.ToolbarView()
        self.set_content(self.toolbar)
        self.toast_overlay = Adw.ToastOverlay()
        self.toolbar.set_content(self.toast_overlay)

        self.sidebar = Sidebar(
            on_select=self.load_session,
            on_new=self.new_session,
            on_rename=self.rename_session,
            on_delete=self.delete_session,
            on_workspace=self.choose_workspace,
        )

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.set_hexpand(True)
        content.set_vexpand(True)

        self.chat = ChatView(on_prompt=self._use_prompt, on_open_settings=self.open_settings)
        self.chat.set_vexpand(True)
        content.append(self.chat)

        composer_clamp = Adw.Clamp()
        composer_clamp.set_maximum_size(840)
        composer_clamp.set_tightening_threshold(620)
        composer_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        composer_wrap.set_margin_bottom(14)
        composer_wrap.set_margin_start(18)
        composer_wrap.set_margin_end(18)
        self.plan_panel = PlanPanel()
        self.plan_panel.set_margin_bottom(8)
        composer_wrap.append(self.plan_panel)
        self.composer = Composer(
            on_send=self.send,
            on_stop=self.stop,
            on_approval_change=self._approval_changed,
            approval=self.config.approval,
            on_plan_change=self._plan_changed,
            plan=self.config.plan_mode,
        )
        composer_wrap.append(self.composer)
        composer_clamp.set_child(composer_wrap)
        content.append(composer_clamp)

        self.workspace_panel = WorkspacePanel(
            self.controller,
            self._selection_to_composer,
            self._generate_more_themes,
            self.toggle_workspace,
        )

        self.right_split = Adw.OverlaySplitView()
        self.right_split.set_sidebar(self.workspace_panel)
        self.right_split.set_content(content)
        self.right_split.set_sidebar_position(Gtk.PackType.END)
        self.right_split.set_min_sidebar_width(330)
        self.right_split.set_max_sidebar_width(460)
        self.right_split.set_show_sidebar(bool(self._state["config"].get("panel_visible", True)))
        self.right_split.set_hexpand(True)
        self.right_split.set_vexpand(True)

        self.main_split = Adw.OverlaySplitView()
        self.main_split.set_sidebar(self.sidebar)
        self.main_split.set_content(self.right_split)
        self.main_split.set_min_sidebar_width(230)
        self.main_split.set_max_sidebar_width(300)
        self.main_split.set_show_sidebar(bool(self.config.data.get("sidebar_visible", True)))
        self.main_split.set_hexpand(True)
        self.main_split.set_vexpand(True)
        self.main_split.connect("notify::show-sidebar", self._sidebar_visibility_changed)
        self.right_split.connect("notify::show-sidebar", self._workspace_visibility_changed)
        self.toast_overlay.set_child(self.main_split)

        self.toolbar.add_top_bar(self._build_header())

    def _build_header(self) -> Adw.HeaderBar:
        header = Adw.HeaderBar()

        self.sidebar_button = Gtk.Button()
        self.sidebar_button.set_child(icon("panel-left-open", 16))
        self.sidebar_button.set_tooltip_text("Mostrar ou ocultar sessões (Ctrl+B)")
        self.sidebar_button.add_css_class("flat")
        self.sidebar_button.connect("clicked", lambda _b: self.toggle_sidebar())
        header.pack_start(self.sidebar_button)

        new_button = Gtk.Button()
        new_button.set_child(icon("file-plus", 16))
        new_button.set_tooltip_text("Nova sessão (Ctrl+N)")
        new_button.add_css_class("flat")
        new_button.connect("clicked", lambda _b: self.new_session())
        header.pack_start(new_button)

        self.title = Adw.WindowTitle(title=APP_NAME, subtitle="")
        header.set_title_widget(self.title)

        self.workspace_button = Gtk.Button()
        self.workspace_button.set_child(icon("panel-right", 16))
        self.workspace_button.set_tooltip_text("Mostrar ou ocultar arquivos e preview (Ctrl+J)")
        self.workspace_button.add_css_class("flat")
        self.workspace_button.connect("clicked", lambda _b: self.toggle_workspace())
        header.pack_end(self.workspace_button)

        self.model_button = Gtk.Button()
        self.model_button.add_css_class("pill")
        self.model_button.set_tooltip_text("Trocar provedor e modelo")
        model_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        model_box.append(icon("cpu", 13, "secondary"))
        self.model_label = Gtk.Label(label="Modelo")
        self.model_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.model_label.set_max_width_chars(30)
        model_box.append(self.model_label)
        self.model_button.set_child(model_box)
        self.model_button.connect("clicked", lambda button: self._open_model_popover(button))
        header.pack_end(self.model_button)

        menu = Gio.Menu()
        primary = Gio.Menu()
        primary.append("Nova sessão", "win.new-session")
        primary.append("Ajustes", "win.settings")
        primary.append("Sobre o The Harness", "win.about")
        menu.append_section(None, primary)
        quit_section = Gio.Menu()
        quit_section.append("Sair", "app.quit")
        menu.append_section(None, quit_section)

        menu_button = Gtk.MenuButton()
        menu_button.set_icon_name("open-menu-symbolic")
        menu_button.set_tooltip_text("Menu principal")
        menu_button.set_menu_model(menu)
        menu_button.add_css_class("flat")
        header.pack_end(menu_button)
        return header

    # --------------------------------------------------------------- state
    def _apply_state(self, state: dict[str, Any], render_session: bool = False) -> None:
        self._state = state or self._state
        config = self._state.get("config") or {}
        session = self._state.get("session") or {}

        title = session.get("title") or APP_NAME
        workspace = config.get("workspace") or str(self.config.workspace)
        workspace_name = config.get("workspace_name") or Path(workspace).name or workspace
        self.title.set_title(str(title))
        self.title.set_subtitle(str(workspace_name))
        self.title.set_tooltip_text(str(workspace))

        provider_name = "Sem provedor"
        active = self._state.get("active_provider")
        for provider in self._state.get("providers") or []:
            if provider.get("id") == active:
                provider_name = str(provider.get("name") or active)
                break
        self.model_label.set_text(f"{provider_name} · {_short_model(str(self._state.get('active_model') or ''))}")

        self.sidebar.set_workspace(str(workspace))
        self.sidebar.set_sessions(
            list(self._state.get("sessions") or []),
            str(session.get("id") or "") or None,
        )
        self.composer.set_approval(str(config.get("approval") or "ask"))
        self.composer.set_plan(bool(config.get("plan_mode")))
        self.composer.set_running(bool(self._state.get("running")))

        budget = int(config.get("context_budget") or 0)
        usage = config.get("last_usage") or {}
        used = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0) if isinstance(usage, dict) else 0
        if used and budget:
            self.composer.set_usage(used, budget)

        if render_session:
            if session.get("messages"):
                self.chat.render_session(session)
            else:
                self.chat.show_empty(provider_ready(self._state))
            self.plan_panel.set_plan(plan_from_messages(session.get("messages") or []))

        self.main_split.set_show_sidebar(bool(self.config.data.get("sidebar_visible", True)))
        self.right_split.set_show_sidebar(bool(config.get("panel_visible", True)))
        if hasattr(self, "workspace_panel"):
            self.workspace_panel.set_workspace(str(workspace))

    def _sync_chrome(self) -> None:
        state = self.controller.state()
        self._apply_state(state, render_session=False)
        session = state.get("session") or {}
        self.plan_panel.set_plan(plan_from_messages(session.get("messages") or []))
        self.composer.set_running(bool(state.get("running")))

    def _apply_theme_record(self, record: dict[str, Any] | None) -> None:
        self.theme.set_custom(record)
        self.chat.set_wallpaper(self.theme.wallpaper)
        self.composer.set_approval(self.config.approval)

    def _toast(self, text: str) -> None:
        toast = Adw.Toast.new(text)
        toast.set_timeout(2)
        self.toast_overlay.add_toast(toast)

    # -------------------------------------------------------------- events
    def _poll_events(self) -> bool:
        while True:
            try:
                event = self._channel.get_nowait()
            except queue.Empty:
                break
            try:
                self._handle_event(event)
            except Exception as exc:  # keep the event loop alive
                self.chat.error(f"erro na interface: {exc}")
        return GLib.SOURCE_CONTINUE

    def _handle_event(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "user_message":
            self.chat.append_user(str(event.get("text") or ""), event.get("timestamp"))
            self._sync_chrome()
        elif kind == "run_state":
            running = bool(event.get("running"))
            self.composer.set_running(running)
            if running:
                self.chat.begin_run()
                self._sync_chrome()
        elif kind == "assistant_start":
            self.chat.assistant_start()
        elif kind == "assistant_delta":
            self.chat.assistant_delta(str(event.get("text") or ""))
        elif kind == "assistant_done":
            self.chat.assistant_done(event.get("message") or {})
        elif kind == "tool_start":
            self.chat.tool_start(event.get("call") or {})
        elif kind == "tool_end":
            self.chat.tool_end(event)
        elif kind == "usage":
            usage = event.get("usage") or {}
            used = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
            if used:
                if not self._state["config"].get("context_budget"):
                    self._sync_chrome()
                budget = int(self._state["config"].get("context_budget") or 0)
                if budget:
                    self.composer.set_usage(used, budget)
        elif kind == "context_compacted":
            pruned = int(event.get("pruned") or 0)
            noun = "saída de ferramenta encurtada" if pruned == 1 else "saídas de ferramenta encurtadas"
            self.chat.context_notice(
                "Contexto compactado",
                f"{pruned} {noun} para caber no orçamento." if pruned else "",
            )
        elif kind == "context_summarized":
            self.chat.context_notice(
                "Histórico resumido",
                "A parte antiga da conversa virou um resumo nesta chamada. O histórico salvo continua completo.",
            )
        elif kind == "context_retry":
            self.chat.context_notice(
                "Orçamento reduzido",
                "O provedor recusou o tamanho do contexto; tentando de novo com um limite menor.",
            )
        elif kind == "approval_request":
            call = event.get("call") or {}
            call_id = str(call.get("id") or "")
            self.chat.approval_request(
                call,
                lambda decision, cid=call_id: self.controller.resolve_approval(cid, decision),
                remember=bool(event.get("remember", True)),
            )
        elif kind == "preview_open":
            self._show_workspace_panel(True)
            self.workspace_panel.open_target(event.get("target") or {})
        elif kind == "browser_open":
            self._show_workspace_panel(True)
            self.workspace_panel.open_url(str(event.get("url") or ""))
        elif kind == "preview_select":
            self._show_workspace_panel(True)
            self.workspace_panel.start_selection()
        elif kind == "preview_clear":
            self.workspace_panel.clear_selection()
        elif kind == "theme_options":
            self._show_theme_options(event.get("themes") or [])
        elif kind == "theme_apply":
            record = event.get("theme") or {}
            if record.get("id"):
                self._apply_theme_record(record)
                self._toast(f"Tema aplicado: {record.get('name') or record['id']}")
        elif kind == "error":
            self.chat.error(str(event.get("message") or "Erro inesperado"))
        elif kind == "run_done":
            self.composer.set_running(False)
            self._sync_chrome()
            reason = str(event.get("reason") or "complete")
            if reason == "cancelled":
                self._toast("Execução interrompida")
            elif reason == "max_steps":
                self._toast("Limite de passos atingido")
        elif kind == "toast":
            self._toast(str(event.get("message") or ""))
        elif kind == "plan_changed":
            self.plan_panel.set_plan(event.get("plan") or [])
        elif kind == "sessions_changed":
            session = self._state.get("session") or {}
            self.sidebar.set_sessions(
                list(event.get("sessions") or []),
                str(session.get("id") or "") or None,
            )
        elif kind == "session_opened":
            state = self.controller.state()
            self._apply_state(state, render_session=True)
        elif kind == "config_changed":
            state = self.controller.state()
            self._apply_state(state, render_session=False)
            record = state["config"].get("custom_theme_record")
            if record is not self.theme.custom:
                self._apply_theme_record(record)
        elif kind == "preview_cleared":
            pass

    # ------------------------------------------------------------- actions
    def new_session(self) -> None:
        try:
            state = self.controller.new_session()
        except WebError as exc:
            self._toast(str(exc))
            return
        self._apply_state(state, render_session=True)
        self.composer.focus()

    def load_session(self, session_id: str) -> None:
        try:
            state = self.controller.open_session(session_id)
        except WebError as exc:
            self._toast(str(exc))
            return
        self._apply_state(state, render_session=True)
        self.composer.focus()

    def rename_session(self, session_id: str) -> None:
        session = self.controller.store.load(session_id)
        if session is None:
            return
        self._text_dialog(
            "Renomear sessão",
            str(session.get("title") or ""),
            "Salvar",
            lambda value: self._apply_rename(session_id, value),
        )

    def _apply_rename(self, session_id: str, title: str) -> None:
        try:
            self.controller.rename_session(session_id, title)
        except WebError as exc:
            self._toast(str(exc))
            return
        self._sync_chrome()

    def delete_session(self, session_id: str) -> None:
        session = self.controller.store.load(session_id)
        if session is None:
            return
        dialog = Gtk.AlertDialog()
        dialog.set_message("Apagar esta sessão?")
        dialog.set_detail(f"“{session.get('title') or 'Nova sessão'}” será removida deste computador.")
        dialog.set_buttons(["Cancelar", "Apagar"])
        dialog.set_cancel_button(0)
        dialog.set_default_button(0)
        dialog.choose(self, None, self._delete_finished, session_id)

    def _delete_finished(self, dialog: Gtk.AlertDialog, result, session_id: str) -> None:
        try:
            response = dialog.choose_finish(result)
        except GLib.Error:
            return
        if response != 1:
            return
        try:
            state = self.controller.delete_session(session_id)
        except WebError as exc:
            self._toast(str(exc))
            return
        self._apply_state(state, render_session=True)
        self._toast("Sessão apagada")

    def choose_workspace(self) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title("Escolher workspace")
        dialog.select_folder(self, None, self._workspace_chosen)

    def _workspace_chosen(self, dialog: Gtk.FileDialog, result) -> None:
        try:
            folder = dialog.select_folder_finish(result)
        except GLib.Error:
            return
        path = folder.get_path()
        if not path:
            return
        try:
            state = self.controller.update_settings({"workspace": path})
        except WebError as exc:
            self._toast(str(exc))
            return
        self._apply_state(state, render_session=True)
        self._toast("Workspace alterado")

    def send(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        state = self.controller.state()
        if not provider_ready(state):
            self.open_settings()
            self._toast("Configure um provedor e um modelo para começar.")
            return
        try:
            self.controller.send(text)
        except WebError as exc:
            self._toast(str(exc))
            if "provedor" in str(exc).lower() or "api key" in str(exc).lower():
                self.open_settings()
            return
        self.composer.clear()
        self._sync_chrome()

    def stop(self) -> None:
        try:
            self.controller.stop()
        except WebError:
            pass

    def _approval_changed(self, mode: str) -> None:
        try:
            self.controller.update_settings({"approval": mode})
        except WebError as exc:
            self._toast(str(exc))

    def _plan_changed(self, plan: bool) -> None:
        try:
            self.controller.update_settings({"plan_mode": bool(plan)})
        except WebError as exc:
            self._toast(str(exc))

    def _sidebar_visibility_changed(self, split, *_args) -> None:
        visible = bool(split.get_show_sidebar())
        if bool(self.config.data.get("sidebar_visible", True)) != visible:
            self.config.data["sidebar_visible"] = visible
            self.config.save()

    def _workspace_visibility_changed(self, split, *_args) -> None:
        visible = bool(split.get_show_sidebar())
        current = bool((self._state.get("config") or {}).get("panel_visible", True))
        if current != visible:
            try:
                self.controller.update_settings({"panel_visible": visible})
            except WebError:
                pass

    def toggle_sidebar(self) -> None:
        visible = not self.main_split.get_show_sidebar()
        self.main_split.set_show_sidebar(visible)
        self.config.data["sidebar_visible"] = visible
        self.config.save()

    def toggle_workspace(self) -> None:
        self._show_workspace_panel(not self.right_split.get_show_sidebar())

    def _show_workspace_panel(self, visible: bool) -> None:
        self.right_split.set_show_sidebar(visible)
        try:
            self.controller.update_settings({"panel_visible": visible})
        except WebError:
            pass

    def open_settings(self) -> None:
        if self._settings is not None:
            self._settings.present()
            return
        self._settings = SettingsDialog(
            self,
            self.controller,
            self.theme,
            on_changed=self._settings_changed,
            on_theme_options=self._show_theme_options,
            on_generate_themes=self._generate_more_themes,
        )
        self._settings.connect("closed", self._settings_closed)
        self._settings.present()

    def _settings_closed(self, *_args) -> None:
        self._settings = None

    def _settings_changed(self) -> None:
        state = self.controller.state()
        self._apply_state(state, render_session=False)
        if not (state.get("session") or {}).get("messages"):
            self.chat.show_empty(provider_ready(state))
        record = state["config"].get("custom_theme_record")
        self._apply_theme_record(record)
        self._toast("Ajustes salvos")

    def _use_prompt(self, prompt: str) -> None:
        self.composer.set_text(prompt)
        self.composer.focus()

    def _selection_to_composer(self, text: str, elements: list[dict[str, str]]) -> None:
        if not text:
            return
        existing = self.composer.text().strip()
        block = (existing + "\n\n" if existing else "") + text
        block += "\n\nDescreva o ajuste desejado para cada item acima."
        self.composer.set_text(block)
        self.composer.focus()
        self._toast(f"{len(elements)} elemento(s) enviados para o rascunho")

    # ------------------------------------------------------------- themes
    def _show_theme_options(self, themes: list[dict[str, Any]]) -> None:
        if not themes:
            return
        if self._theme_picker is None:
            self._theme_picker = ThemePicker(self, self._generate_more_themes)
        self._theme_picker.show_themes(themes, self._pick_theme)
        self._toast(f"{len(themes)} opções de tema prontas")

    def _pick_theme(self, theme_id: str) -> None:
        try:
            record = self.controller.apply_theme(theme_id)
        except WebError as exc:
            self._toast(str(exc))
            return
        self._apply_theme_record(record)
        self._toast(f"Tema aplicado: {record.get('name') or theme_id}")

    def _generate_more_themes(self) -> None:
        if self.controller.state().get("running"):
            self._toast("Pare a execução atual para gerar outros temas.")
            return
        prompt = (
            "Gere mais 4 opções de tema para o app. Pesquise referências reais (jogos, filmes, "
            "marcas ou paletas), monte cada opção com cores legíveis e, se fizer sentido, uma imagem "
            "de fundo; use a ferramenta theme com action=options e apresente as 4 opções no seletor."
        )
        try:
            self.controller.send(prompt)
        except WebError as exc:
            self._toast(str(exc))
            if "provedor" in str(exc).lower() or "api key" in str(exc).lower():
                self.open_settings()

    # --------------------------------------------------------------- model
    def _open_model_popover(self, button: Gtk.Button) -> None:
        state = self.controller.state()
        if self._model_popover is not None:
            self._model_popover.popdown()
            self._model_popover = None
            return
        popover = Gtk.Popover()
        popover.set_parent(button)
        self._model_popover = popover
        popover.connect("closed", self._model_closed)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)
        box.set_size_request(380, -1)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_max_content_height(430)
        scroll.set_propagate_natural_height(True)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        scroll.set_child(inner)
        box.append(scroll)

        active_provider = state.get("active_provider")
        active_model = state.get("active_model")
        providers = state.get("providers") or []
        if not providers:
            inner.append(Gtk.Label(label="Nenhum provedor configurado", xalign=0))
        for provider in providers:
            section = Gtk.Label(label=str(provider.get("name") or provider.get("id") or "").upper())
            section.add_css_class("caption")
            section.add_css_class("dim-label")
            section.set_xalign(0.0)
            section.set_margin_start(8)
            section.set_margin_top(7)
            section.set_margin_bottom(2)
            inner.append(section)
            models = [model for model in provider.get("models") or [] if model]
            if not models:
                empty = Gtk.Label(label="Sem modelos configurados", xalign=0)
                empty.add_css_class("dim-label")
                empty.set_margin_start(10)
                inner.append(empty)
            for model in models:
                inner.append(self._model_row(provider, model, active_provider, active_model, popover))

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        footer.set_margin_top(3)
        manage = Gtk.Button(label="Gerenciar provedores…")
        manage.add_css_class("suggested-action")
        manage.set_hexpand(True)
        manage.connect("clicked", lambda _b: (popover.popdown(), self.open_settings()))
        footer.append(manage)
        box.append(footer)

        popover.set_child(box)
        popover.popup()

    def _model_closed(self, *_args) -> None:
        if self._model_popover is not None:
            self._model_popover.unparent()
            self._model_popover = None

    def _model_row(
        self,
        provider: dict[str, Any],
        model: str,
        active_provider: str | None,
        active_model: str,
        popover: Gtk.Popover,
    ) -> Gtk.Widget:
        selected = provider.get("id") == active_provider and model == active_model
        row = Gtk.Button()
        row.add_css_class("flat")
        row.add_css_class("menu-row")
        if selected:
            row.add_css_class("selected")
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        content.append(icon("cpu", 14, "secondary"))
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        text.set_hexpand(True)
        title = Gtk.Label(label=model, xalign=0)
        title.add_css_class("menu-title")
        title.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        text.append(title)
        sub = Gtk.Label(label=str(provider.get("base_url") or ""), xalign=0)
        sub.add_css_class("menu-sub")
        sub.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        text.append(sub)
        content.append(text)
        if selected:
            content.append(icon("check", 14, "accent"))
        row.set_child(content)
        row.connect(
            "clicked",
            lambda _b: self._select_model(str(provider.get("id") or ""), model, popover),
        )
        return row

    def _select_model(self, provider_id: str, model: str, popover: Gtk.Popover) -> None:
        try:
            state = self.controller.update_settings({"provider": provider_id, "model": model})
        except WebError as exc:
            self._toast(str(exc))
            return
        popover.popdown()
        self._apply_state(state, render_session=False)
        self._toast(f"Modelo: {_short_model(model)}")

    # -------------------------------------------------------------- dialogs
    def show_about(self) -> None:
        kwargs = {
            "application_name": APP_NAME,
            "application_icon": str(resource_path("icon.png")),
            "version": APP_VERSION,
            "developer_name": APP_AUTHOR,
            "website": APP_REPO,
            "license_type": Gtk.License.MIT_X11,
            "comments": "Runtime de agentes local-first para Linux.",
        }
        try:
            dialog = Adw.AboutDialog(**kwargs)
            dialog.present(self)
        except Exception:
            window = Adw.AboutWindow(transient_for=self, **kwargs)
            window.present()

    def _text_dialog(self, title: str, value: str, action: str, on_confirm) -> None:
        window = Gtk.Window(transient_for=self, modal=True, title=title)
        window.set_default_size(430, 190)
        window.set_resizable(False)
        header = Gtk.HeaderBar()
        header.set_title_widget(Gtk.Label(label=title))
        window.set_titlebar(header)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        entry = Gtk.Entry()
        entry.set_text(value)
        entry.select_region(0, -1)
        box.append(entry)
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        buttons.set_halign(Gtk.Align.END)
        cancel = Gtk.Button(label="Cancelar")
        cancel.connect("clicked", lambda _b: window.close())
        confirm = Gtk.Button(label=action)
        confirm.add_css_class("suggested-action")
        confirm.connect("clicked", lambda _b: (on_confirm(entry.get_text()), window.close()))
        buttons.append(cancel)
        buttons.append(confirm)
        box.append(buttons)
        window.set_child(box)
        entry.connect("activate", lambda _e: (on_confirm(entry.get_text()), window.close()))
        window.present()
        entry.grab_focus()

    # --------------------------------------------------------------- close
    def _on_close_request(self, *_args) -> bool:
        if not self.is_maximized():
            self.config.data["window_width"] = self.get_width()
            self.config.data["window_height"] = self.get_height()
        self.config.save()
        return False

    def _on_destroy(self, *_args) -> None:
        if self._poll_source:
            GLib.source_remove(self._poll_source)
            self._poll_source = 0
        try:
            self.controller.bus.unsubscribe(self._channel)
        except Exception:
            pass
