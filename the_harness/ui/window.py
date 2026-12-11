"""Main window: header, sidebar, transcript and the running agent."""

from __future__ import annotations

import os
import queue
import threading
import time
from pathlib import Path
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk, Pango

from ..config import Config
from ..core.theme import ThemeStore
from ..core.agent import Agent, ApprovalGate
from ..core.context import context_budget_for
from ..core.plan import plan_from_arguments, plan_from_messages
from ..core.provider import make_provider
from ..core.sessions import SessionStore, make_title
from ..core.tools import Tools
from ..core.workspace import Workspace, WorkspaceError
from ..paths import themes_dir
from .chat import ChatView
from .composer import Composer
from .icons import icon
from .plan import PlanPanel
from .settings import SettingsWindow
from .sidebar import Sidebar
from .theme_picker import ThemePicker
from .widgets import icon_button
from .workspace import WorkspacePanel
from ..version import APP_NAME


class HarnessWindow(Gtk.ApplicationWindow):
    def __init__(self, application, config: Config, store: SessionStore, theme_manager):
        super().__init__(application=application, title=APP_NAME)
        self.config = config
        self.store = store
        self.theme = theme_manager
        self._session: dict[str, Any] | None = None
        self._running = False
        self._cancel = threading.Event()
        self._gate = ApprovalGate()
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self._allowlists: dict[str, set[str]] = {}
        self._settings_window: SettingsWindow | None = None
        self._context_budget = context_budget_for(config.active_provider)
        self._last_usage = 0
        self._theme_store = getattr(theme_manager, "store", None) or ThemeStore(themes_dir())
        self._theme_picker: ThemePicker | None = None
        self._theme_options: list[dict[str, Any]] = []

        width = int(config.data.get("window_width") or 1240)
        height = int(config.data.get("window_height") or 800)
        self.set_default_size(width, height)
        self.set_size_request(900, 600)

        self._build_header()
        self._build_body()
        self.connect("close-request", self._on_close)

        self.sidebar.set_workspace(str(config.workspace))
        self.composer.set_approval(config.approval)
        if not config.data.get("sidebar_visible", True):
            self.sidebar.set_visible(False)
        self.workspace_panel.set_visible(bool(config.data.get("workspace_panel_visible", True)))
        custom_id = str(config.data.get("custom_theme") or "")
        if custom_id:
            record = self._theme_store.load(custom_id)
            if record is not None:
                self.theme.set_custom(record)

        self._restore_session()
        GLib.timeout_add(45, self._drain_events)

    # ------------------------------------------------------------- building
    def _build_header(self) -> None:
        header = Gtk.HeaderBar()
        header.set_show_title_buttons(False)

        traffic = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        traffic.set_valign(Gtk.Align.CENTER)
        traffic.set_margin_start(8)
        traffic.set_margin_end(10)
        traffic.append(self._traffic_light("close", "Fechar", "x", self.close))
        traffic.append(self._traffic_light("minimize", "Minimizar", "minus", self.minimize))
        traffic.append(
            self._traffic_light(
                "maximize",
                "Expandir",
                "square",
                lambda: self.unmaximize() if self.is_maximized() else self.maximize(),
            )
        )
        header.pack_start(traffic)

        self.sidebar_button = icon_button(
            "panel-left-open", "Mostrar ou ocultar a barra lateral (Ctrl+B)", 17, self.toggle_sidebar
        )
        header.pack_start(self.sidebar_button)
        self.panel_button = icon_button(
            "panel-right", "Mostrar ou ocultar pastas e preview", 17, self.toggle_workspace_panel
        )
        header.pack_start(self.panel_button)

        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        title_box.set_valign(Gtk.Align.CENTER)
        self.title_label = Gtk.Label(label=APP_NAME)
        self.title_label.add_css_class("title-bar-title")
        self.title_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.title_label.set_max_width_chars(34)
        title_box.append(self.title_label)
        self.subtitle_label = Gtk.Label(label="")
        self.subtitle_label.add_css_class("title-bar-sub")
        self.subtitle_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.subtitle_label.set_max_width_chars(48)
        title_box.append(self.subtitle_label)
        header.set_title_widget(title_box)

        self.model_button = Gtk.Button()
        self.model_button.add_css_class("pill")
        self.model_button.set_tooltip_text("Trocar provedor e modelo")
        model_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        model_box.append(icon("cpu", 13, "secondary"))
        self.model_label = Gtk.Label(label="Modelo")
        self.model_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.model_label.set_max_width_chars(34)
        model_box.append(self.model_label)
        self.model_button.set_child(model_box)
        self.model_button.connect("clicked", lambda b: self._open_model_popover(b))
        header.pack_end(self.model_button)

        self.settings_button = icon_button("settings", "Ajustes (Ctrl+,)", 17, self.open_settings)
        header.pack_end(self.settings_button)
        self.new_button = icon_button("square-pen", "Nova sessão (Ctrl+N)", 17, self.new_session)
        header.pack_end(self.new_button)

        self.set_titlebar(header)

    def _traffic_light(self, css: str, tooltip: str, icon_name: str, action) -> Gtk.Box:
        dot = Gtk.Box()
        dot.add_css_class("traffic-light")
        dot.add_css_class(css)
        dot.set_size_request(13, 13)
        dot.set_valign(Gtk.Align.CENTER)
        dot.set_halign(Gtk.Align.CENTER)
        dot.set_tooltip_text(tooltip)
        dot.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        glyph = icon(icon_name, 8, "white")
        glyph.set_halign(Gtk.Align.CENTER)
        glyph.set_valign(Gtk.Align.CENTER)
        dot.append(glyph)
        click = Gtk.GestureClick()
        click.connect("released", lambda *_args: action())
        dot.add_controller(click)
        return dot

    def _build_body(self) -> None:
        self.toast_overlay = Adw.ToastOverlay()
        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        split.set_hexpand(True)
        split.set_vexpand(True)
        self.toast_overlay.set_child(split)
        self.set_child(self.toast_overlay)

        self.sidebar = Sidebar(
            on_select=self.load_session,
            on_new=self.new_session,
            on_rename=self.rename_session,
            on_delete=self.delete_session,
            on_workspace=self.choose_workspace,
        )
        split.append(self.sidebar)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.add_css_class("content")
        content.set_hexpand(True)
        split.append(content)

        self.chat = ChatView(
            on_prompt=self._use_prompt,
            on_open_settings=self.open_settings,
        )
        self.chat.set_vexpand(True)
        content.append(self.chat)

        composer_clamp = Adw.Clamp()
        composer_clamp.set_maximum_size(840)
        composer_clamp.set_tightening_threshold(620)
        composer_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        composer_wrap.set_margin_bottom(16)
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
            self._workspace_path(),
            self._selection_to_composer,
            on_generate_theme=self._ask_more_themes,
            on_close=self.toggle_workspace_panel,
        )
        split.append(self.workspace_panel)

    # --------------------------------------------------------------- helpers
    def _toast(self, text: str) -> None:
        toast = Adw.Toast.new(text)
        toast.set_timeout(2)
        self.toast_overlay.add_toast(toast)

    def _active_provider(self) -> dict[str, Any] | None:
        return self.config.active_provider

    def _has_provider(self) -> bool:
        provider = self._active_provider()
        if provider is None:
            return False
        if not provider.get("base_url") or not self.config.active_model:
            return False
        key = self.config.api_key_for(provider)
        base = str(provider.get("base_url") or "")
        local = "localhost" in base or "127.0.0.1" in base
        return bool(key) or local

    def _workspace_path(self) -> str:
        if self._session and self._session.get("workspace"):
            return str(self._session["workspace"])
        return str(self.config.workspace)

    def _update_header(self) -> None:
        title = (self._session or {}).get("title") or APP_NAME
        self.title_label.set_text(title)
        self.title_label.set_tooltip_text(title)
        workspace = Path(self._workspace_path())
        self.subtitle_label.set_text(workspace.name or str(workspace))

        provider = self._active_provider()
        provider_name = provider.get("name") if provider else "Sem provedor"
        model = self.config.active_model or "sem modelo"
        short = model.split("/")[-1]
        self.model_label.set_text(f"{provider_name} · {short}")

    def _refresh_sidebar(self) -> None:
        items = self.store.list()
        self.sidebar.set_sessions(items, self._session["id"] if self._session else None)

    def _render_current(self) -> None:
        if not self._session:
            return
        if self._session.get("messages"):
            self.chat.render_session(self._session)
        else:
            self.chat.show_empty(self._has_provider())
        self.plan_panel.set_plan(plan_from_messages(self._session.get("messages") or []))
        self._context_budget = context_budget_for(self._active_provider())
        self._update_header()
        self._refresh_sidebar()
        if hasattr(self, "workspace_panel"):
            self.workspace_panel.set_workspace(self._workspace_path())

    # -------------------------------------------------------------- sessions
    def _restore_session(self) -> None:
        if os.environ.get("HARNESS_START_NEW") == "1":
            self._create_session()
            return
        session = None
        last = self.config.data.get("last_session")
        if last:
            session = self.store.load(str(last))
        if session is None:
            session = self.store.last()
        if session is None:
            self._create_session()
            return
        self._session = session
        self._sync_model_from_session()
        self.config.data["last_session"] = session["id"]
        self.config.save()
        self._render_current()
        self.composer.focus()

    def _create_session(self) -> None:
        provider = self._active_provider()
        session = self.store.create(
            workspace=str(self.config.workspace),
            provider_id=provider.get("id") if provider else "",
            provider_name=provider.get("name") if provider else "",
            model=self.config.active_model,
        )
        self._session = session
        self.config.data["last_session"] = session["id"]
        self.config.save()
        self.plan_panel.clear()
        self.composer.clear_usage()
        self.chat.show_empty(self._has_provider())
        self._update_header()
        self._refresh_sidebar()
        self.composer.focus()

    def new_session(self) -> None:
        if self._running:
            self._toast("Pare a execução antes de criar outra sessão.")
            return
        self._create_session()

    def load_session(self, session_id: str) -> None:
        if self._running:
            self._toast("Pare a execução antes de trocar de sessão.")
            return
        session = self.store.load(session_id)
        if session is None:
            self._toast("Não foi possível abrir esta sessão.")
            return
        self._session = session
        self._sync_model_from_session()
        self.config.data["last_session"] = session_id
        self.config.save()
        self._render_current()
        self.composer.focus()

    def _sync_model_from_session(self) -> None:
        if not self._session:
            return
        provider_id = self._session.get("provider")
        provider = self.config.provider(provider_id)
        if provider is not None:
            model = self._session.get("model") or self.config.active_model
            self.config.data["active_provider"] = provider_id
            self.config.data["active_model"] = model
            self.config.save()
        self.composer.set_approval(self.config.approval)

    def rename_session(self, session_id: str) -> None:
        session = self.store.load(session_id)
        if session is None:
            return
        self._text_dialog(
            "Renomear sessão",
            str(session.get("title") or ""),
            "Salvar",
            lambda value: self._apply_rename(session_id, value),
        )

    def _apply_rename(self, session_id: str, title: str) -> None:
        updated = self.store.rename(session_id, title.strip())
        if updated and self._session and self._session["id"] == session_id:
            self._session["title"] = updated["title"]
            self._update_header()
        self._refresh_sidebar()

    def delete_session(self, session_id: str) -> None:
        session = self.store.load(session_id)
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
        self.store.delete(session_id)
        if self._session and self._session["id"] == session_id:
            self._session = None
            session = self.store.last()
            if session is not None:
                self._session = session
                self._sync_model_from_session()
                self.config.data["last_session"] = session["id"]
                self.config.save()
                self._render_current()
            else:
                self._create_session()
        else:
            self._refresh_sidebar()
        self._toast("Sessão apagada")

    # ------------------------------------------------------------ workspace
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
        self.config.workspace = path
        if self._session is not None:
            self._session["workspace"] = str(self.config.workspace)
            self.store.save(self._session)
        self.sidebar.set_workspace(str(self.config.workspace))
        self.workspace_panel.set_workspace(str(self.config.workspace))
        self._update_header()
        if not (self._session or {}).get("messages"):
            self.chat.show_empty(self._has_provider())
        self._toast("Workspace alterado")

    # --------------------------------------------------------------- settings
    def open_settings(self) -> None:
        if self._settings_window is not None:
            self._settings_window.present()
            return
        self._settings_window = SettingsWindow(
            self,
            self.config,
            on_apply_theme=self._apply_theme,
            on_changed=self._settings_changed,
        )
        self._settings_window.connect("destroy", self._settings_closed)
        self._settings_window.present()

    def _settings_closed(self, *_args) -> None:
        self._settings_window = None

    def _apply_theme(self, mode: str) -> None:
        self.theme.apply(mode)
        self.config.theme = mode

    def _settings_changed(self) -> None:
        self.composer.set_approval(self.config.approval)
        self.composer.set_plan(self.config.plan_mode)
        self.sidebar.set_workspace(str(self.config.workspace))
        self._context_budget = context_budget_for(self._active_provider())
        self.workspace_panel.set_workspace(str(self.config.workspace))
        self._update_header()
        if self._session is not None and not self._session.get("messages"):
            self.chat.show_empty(self._has_provider())
        self._refresh_sidebar()

    def _approval_changed(self, mode: str) -> None:
        self.config.approval = mode

    def _plan_changed(self, plan: bool) -> None:
        self.config.plan_mode = plan

    # ------------------------------------------------------------------ model
    def _open_model_popover(self, button: Gtk.Button) -> None:
        popover = Gtk.Popover()
        popover.set_parent(button)
        popover.connect("closed", lambda widget: widget.unparent())

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_size_request(360, -1)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_max_content_height(430)
        scroll.set_propagate_natural_height(True)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        scroll.set_child(inner)
        box.append(scroll)

        active_provider = self.config.data.get("active_provider")
        active_model = self.config.active_model
        for provider in self.config.providers:
            section = Gtk.Label(label=(provider.get("name") or provider.get("id") or "").upper())
            section.add_css_class("section-label")
            section.set_xalign(0.0)
            section.set_margin_start(10)
            section.set_margin_top(8)
            section.set_margin_bottom(2)
            inner.append(section)
            models = [m for m in provider.get("models") or [] if m]
            if not models:
                empty = Gtk.Label(label="Sem modelos configurados")
                empty.add_css_class("settings-hint")
                empty.set_xalign(0.0)
                empty.set_margin_start(10)
                empty.set_margin_bottom(4)
                inner.append(empty)
            for model in models:
                inner.append(self._model_row(provider, model, active_provider, active_model, popover))

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        footer.set_margin_start(8)
        footer.set_margin_end(8)
        manage = Gtk.Button(label="Gerenciar provedores…")
        manage.add_css_class("secondary-button")
        manage.set_hexpand(True)
        manage.connect("clicked", lambda _b: (popover.popdown(), self.open_settings()))
        footer.append(manage)
        box.append(footer)

        popover.set_child(box)
        popover.popup()

    def _model_row(
        self,
        provider: dict[str, Any],
        model: str,
        active_provider: str | None,
        active_model: str,
        popover: Gtk.Popover,
    ) -> Gtk.Button:
        row = Gtk.Button()
        row.add_css_class("menu-row")
        selected = provider.get("id") == active_provider and model == active_model
        if selected:
            row.add_css_class("selected")
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        content.append(icon("cpu", 14, "secondary"))
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        text.set_hexpand(True)
        title = Gtk.Label(label=model)
        title.add_css_class("menu-title")
        title.set_xalign(0.0)
        title.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        text.append(title)
        sub = Gtk.Label(label=str(provider.get("base_url") or ""))
        sub.add_css_class("menu-sub")
        sub.set_xalign(0.0)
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
        self.config.set_active(provider_id, model)
        if self._session is not None:
            self._session["provider"] = provider_id
            provider = self.config.provider(provider_id)
            self._session["provider_name"] = provider.get("name") if provider else ""
            self._session["model"] = model
            self.store.save(self._session)
        self._update_header()
        self._refresh_sidebar()
        popover.popdown()
        self._toast(f"Modelo: {model.split('/')[-1]}")

    # ------------------------------------------------------------------- run
    def send(self, text: str) -> None:
        text = text.strip()
        if not text or self._running:
            return
        provider = self._active_provider()
        if provider is None or not provider.get("base_url") or not self.config.active_model:
            self.open_settings()
            self._toast("Configure um provedor e um modelo para começar.")
            return
        key = self.config.api_key_for(provider)
        base = str(provider.get("base_url") or "")
        if not key and "localhost" not in base and "127.0.0.1" not in base:
            self.open_settings()
            self._toast("Adicione a API key do provedor.")
            return
        if self._session is None:
            self._create_session()
        session = self._session
        assert session is not None

        if session.get("title") in ("", "Nova sessão"):
            session["title"] = make_title(text)
        timestamp = time.time()
        session["messages"].append({"role": "user", "content": text, "timestamp": timestamp})
        session["provider"] = provider.get("id")
        session["provider_name"] = provider.get("name")
        session["model"] = self.config.active_model
        workspace = Workspace(self._workspace_path(), confined=self.config.approval != "full")
        session["workspace"] = str(workspace.root)
        self.store.save(session)

        self._context_budget = context_budget_for(provider)
        self._last_usage = 0
        self.plan_panel.clear()
        self.composer.clear_usage()

        self.chat.append_user(text, timestamp)
        self.chat.begin_run()
        self._update_header()
        self._refresh_sidebar()
        self.composer.set_running(True)
        self._running = True
        self._cancel = threading.Event()
        self._gate = ApprovalGate()

        allowlist = self._allowlists.setdefault(session["id"], set())
        tools = Tools(
            workspace,
            theme_store=self._theme_store,
            on_event=self._queue.put,
            selection=self.workspace_panel.selection_state,
        )
        agent = Agent(
            make_provider(provider, self.config.active_model, key),
            tools,
            emit=self._queue.put,
            cancel=self._cancel,
            approval_mode=self.config.approval,
            gate=self._gate,
            allowlist=allowlist,
            max_steps=self.config.max_steps,
            context_budget=context_budget_for(provider),
            plan_mode=self.config.plan_mode,
        )
        thread = threading.Thread(
            target=self._run_agent,
            args=(agent, session),
            name="harness-agent",
            daemon=True,
        )
        thread.start()

    @staticmethod
    def _run_agent(agent: Agent, session: dict[str, Any]) -> None:
        agent.run(session["messages"])

    def stop(self) -> None:
        if not self._running:
            return
        self._cancel.set()
        self._gate.deny_all()
        self._toast("Parando…")

    def _drain_events(self) -> bool:
        while True:
            try:
                event = self._queue.get_nowait()
            except queue.Empty:
                break
            self._handle_event(event)
        return True

    def _handle_event(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "assistant_start":
            self.chat.assistant_start()
        elif kind == "assistant_delta":
            self.chat.assistant_delta(str(event.get("text") or ""))
        elif kind == "assistant_done":
            self.chat.assistant_done(event.get("message") or {})
        elif kind == "tool_start":
            self.chat.tool_start(event.get("call") or {})
        elif kind == "tool_end":
            self.chat.tool_end(event)
            # Grava a cada ferramenta concluída: um crash perde no máximo o passo atual.
            if self._session is not None:
                self.store.save(self._session)
            if event.get("name") == "todo":
                self.plan_panel.set_plan(plan_from_arguments(event.get("arguments")))
        elif kind == "usage":
            usage = event.get("usage") or {}
            used = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
            if used:
                self._last_usage = used
                self.composer.set_usage(used, self._context_budget)
        elif kind == "context_compacted":
            pruned = int(event.get("pruned") or 0)
            noun = "saída de ferramenta encurtada" if pruned == 1 else "saídas de ferramenta encurtadas"
            detail = f"{pruned} {noun} para caber no orçamento." if pruned else ""
            self.chat.context_notice("Contexto compactado", detail)
        elif kind == "context_summarized":
            self.chat.context_notice(
                "Histórico resumido",
                "A parte antiga da conversa virou um resumo nesta chamada. "
                "O histórico salvo continua completo.",
            )
        elif kind == "context_retry":
            budget = int(event.get("budget") or 0)
            if budget:
                self._context_budget = budget
                self.composer.set_usage(self._last_usage, budget)
            self.chat.context_notice(
                "Orçamento reduzido",
                "O provedor recusou o tamanho do contexto; tentando de novo com um limite menor.",
            )
        elif kind == "approval_request":
            call = event.get("call") or {}
            call_id = str(call.get("id") or "")
            self.chat.approval_request(
                call,
                lambda decision, cid=call_id: self._gate.resolve(cid, decision),
                remember=bool(event.get("remember", True)),
            )
        elif kind == "preview_open":
            self.workspace_panel.set_visible(True)
            self.config.data["workspace_panel_visible"] = True
            self.workspace_panel.open_target(event.get("target") or {})
        elif kind == "browser_open":
            self.workspace_panel.set_visible(True)
            self.config.data["workspace_panel_visible"] = True
            self.workspace_panel.open_url(str(event.get("url") or ""))
        elif kind == "preview_select":
            self.workspace_panel.set_visible(True)
            self.workspace_panel.start_selection()
        elif kind == "preview_clear":
            self.workspace_panel.clear_selection()
        elif kind == "theme_options":
            self._show_theme_options(event.get("themes") or [])
        elif kind == "theme_apply":
            self._apply_theme_record(event.get("theme") or {})
        elif kind == "error":
            self.chat.error(str(event.get("message") or "Erro inesperado"))
        elif kind == "run_done":
            self._finish_run(str(event.get("reason") or "complete"))

    def _finish_run(self, reason: str) -> None:
        self._running = False
        self.composer.set_running(False)
        if self._session is not None:
            self.store.save(self._session)
        self._refresh_sidebar()
        self._update_header()
        if reason == "cancelled":
            self._toast("Execução interrompida")
        elif reason == "max_steps":
            self._toast("Limite de passos atingido")
        self.composer.focus()

    # ------------------------------------------------------------------- misc
    def toggle_sidebar(self) -> None:
        visible = not self.sidebar.get_visible()
        self.sidebar.set_visible(visible)
        self.config.data["sidebar_visible"] = visible
        self.config.save()

    def toggle_workspace_panel(self) -> None:
        visible = not self.workspace_panel.get_visible()
        self.workspace_panel.set_visible(visible)
        self.config.data["workspace_panel_visible"] = visible
        self.config.save()

    def _selection_to_composer(self, text: str, elements: list[dict[str, str]]) -> None:
        if not text:
            return
        existing = self.composer.text().strip()
        block = (existing + "\n\n" if existing else "") + text
        block += "\n\nDescreva o ajuste desejado para cada item acima."
        self.composer.set_text(block)
        self.composer.focus()
        self._toast(f"{len(elements)} elemento(s) enviados para o rascunho")

    def _show_theme_options(self, themes: list[dict[str, Any]]) -> None:
        if not themes:
            return
        self._theme_options = themes
        if self._theme_picker is None:
            self._theme_picker = ThemePicker(self, self._ask_more_themes)
        self._theme_picker.show_themes(themes, self._pick_theme)
        self._toast(f"{len(themes)} opções de tema prontas")

    def _pick_theme(self, theme_id: str) -> None:
        record = self._theme_store.load(theme_id)
        if record is None:
            self._toast("Não encontrei esse tema.")
            return
        self._apply_theme_record(record)

    def _apply_theme_record(self, record: dict[str, Any]) -> None:
        if not record or not record.get("id"):
            return
        self.theme.set_custom(record)
        self.config.data["custom_theme"] = record["id"]
        self.config.save()
        self._toast(f"Tema aplicado: {record.get('name') or record['id']}")

    def _ask_more_themes(self) -> None:
        if self._running:
            self._toast("Pare a execução atual para gerar outros temas.")
            return
        self.send(
            "Gere mais 4 opções de tema para o app. Pesquise referências reais (jogos, filmes, "
            "marcas ou paletas), monte cada opção com cores legíveis e, se fizer sentido, uma imagem "
            "de fundo; use a ferramenta theme com action=options e apresente as 4 opções no seletor."
        )

    def _use_prompt(self, prompt: str) -> None:
        self.composer.set_text(prompt)
        self.composer.focus()

    def _text_dialog(self, title: str, value: str, action: str, on_confirm) -> None:
        window = Gtk.Window(transient_for=self, modal=True, title=title)
        window.set_default_size(420, 150)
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
        cancel.add_css_class("secondary-button")
        cancel.connect("clicked", lambda _b: window.close())
        confirm = Gtk.Button(label=action)
        confirm.add_css_class("primary-button")
        confirm.connect("clicked", lambda _b: (on_confirm(entry.get_text()), window.close()))
        buttons.append(cancel)
        buttons.append(confirm)
        box.append(buttons)
        window.set_child(box)
        entry.connect("activate", lambda _e: (on_confirm(entry.get_text()), window.close()))
        window.present()
        entry.grab_focus()

    def _on_close(self, *_args) -> bool:
        if not self.is_maximized():
            width, height = self.get_default_size()
            self.config.data["window_width"] = width
            self.config.data["window_height"] = height
        self.config.save()
        if self._session is not None:
            self.store.save(self._session)
        self._cancel.set()
        self._gate.deny_all()
        return False
