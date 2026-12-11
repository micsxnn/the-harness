"""Settings: appearance, agent policy and OpenAI-compatible providers."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk, Pango

from ..config import Config
from ..core.provider import ProviderError, make_provider
from ..version import APP_REPO, APP_VERSION
from .icons import icon
from .widgets import app_icon_image, pill
APPROVAL_OPTIONS = [
    ("ask", "Perguntar quando necessário"),
    ("auto", "Automático"),
    ("full", "Acesso total"),
]
THEMES = [("system", "Sistema"), ("light", "Claro"), ("dark", "Escuro")]
PROVIDER_KINDS = [("", "Compatível com OpenAI"), ("anthropic", "Anthropic nativa")]


class SettingsWindow(Gtk.Window):
    def __init__(
        self,
        parent: Gtk.Window,
        config: Config,
        on_apply_theme: Callable[[str], None],
        on_changed: Callable[[], None],
    ):
        super().__init__(transient_for=parent, modal=True, title="Ajustes")
        self.config = config
        self._on_apply_theme = on_apply_theme
        self._on_changed = on_changed
        self._provider_id: str | None = None
        self._provider_indexes: list[str] = []
        self.set_default_size(760, 780)
        self.set_size_request(620, 540)
        self.add_css_class("settings-page")

        header = Gtk.HeaderBar()
        header.set_show_title_buttons(False)
        header.set_title_widget(Gtk.Label(label="Ajustes"))
        close = Gtk.Button()
        close.set_has_frame(False)
        close.set_margin_end(3)
        close.set_margin_top(1)
        close.set_child(icon("x", 15, "white"))
        close.add_css_class("icon-button")
        close.connect("clicked", lambda _b: self.close())
        header.pack_end(close)
        self.set_titlebar(header)

        overlay = Adw.ToastOverlay()
        self.set_child(overlay)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        overlay.set_child(scroll)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(680)
        clamp.set_tightening_threshold(560)
        scroll.set_child(clamp)

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        page.set_margin_top(20)
        page.set_margin_bottom(28)
        page.set_margin_start(18)
        page.set_margin_end(18)
        clamp.set_child(page)
        self._toast_overlay = overlay

        self._build_agent(page)
        self._build_provider(page)
        self._build_about(page)

        self._refresh_providers()
        if self.config.active_provider:
            self._load_provider(self.config.active_provider.get("id", ""))

    # ------------------------------------------------------------- building
    def _section(self, page: Gtk.Box, title: str) -> Gtk.Box:
        label = Gtk.Label(label=title.upper())
        label.add_css_class("settings-section")
        label.set_xalign(0.0)
        label.set_margin_start(4)
        page.append(label)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.add_css_class("settings-card")
        page.append(card)
        return card

    def _row(self, label: str, subtitle: str | None, control: Gtk.Widget) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.add_css_class("settings-row")
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.set_hexpand(True)
        title = Gtk.Label(label=label)
        title.add_css_class("settings-label")
        title.set_xalign(0.0)
        text.append(title)
        if subtitle:
            hint = Gtk.Label(label=subtitle)
            hint.add_css_class("settings-hint")
            hint.set_xalign(0.0)
            hint.set_wrap(True)
            text.append(hint)
        row.append(text)
        control.set_valign(Gtk.Align.CENTER)
        row.append(control)
        return row

    def _field(self, label: str, hint: str | None = None) -> tuple[Gtk.Box, Gtk.Entry]:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        box.add_css_class("settings-row")
        title = Gtk.Label(label=label)
        title.add_css_class("settings-label")
        title.set_xalign(0.0)
        box.append(title)
        entry = Gtk.Entry()
        entry.set_hexpand(True)
        box.append(entry)
        if hint:
            note = Gtk.Label(label=hint)
            note.add_css_class("settings-hint")
            note.set_xalign(0.0)
            note.set_wrap(True)
            box.append(note)
        return box, entry

    def _block(self, label: str, hint: str | None, control: Gtk.Widget) -> Gtk.Box:
        """Vertical field for a non-entry control, matching the text-field rows."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        box.add_css_class("settings-row")
        title = Gtk.Label(label=label)
        title.add_css_class("settings-label")
        title.set_xalign(0.0)
        box.append(title)
        box.append(control)
        if hint:
            note = Gtk.Label(label=hint)
            note.add_css_class("settings-hint")
            note.set_xalign(0.0)
            note.set_wrap(True)
            box.append(note)
        return box

    def _build_appearance(self, page: Gtk.Box) -> None:
        card = self._section(page, "Aparência")
        segmented = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        segmented.add_css_class("segmented")
        self._theme_buttons: dict[str, Gtk.ToggleButton] = {}
        group: Gtk.ToggleButton | None = None
        for value, label in THEMES:
            button = Gtk.ToggleButton(label=label)
            if group is not None:
                button.set_group(group)
            else:
                group = button
            button.set_active(self.config.theme == value)
            button.connect("toggled", self._on_theme, value)
            segmented.append(button)
            self._theme_buttons[value] = button
        card.append(self._row("Tema", "Segue o sistema por padrão.", segmented))

    def _build_agent(self, page: Gtk.Box) -> None:
        card = self._section(page, "Agente")
        self.approval_dropdown = Gtk.DropDown.new_from_strings(
            [label for _value, label in APPROVAL_OPTIONS]
        )
        current = next(
            (index for index, (value, _l) in enumerate(APPROVAL_OPTIONS) if value == self.config.approval),
            0,
        )
        self.approval_dropdown.set_selected(current)
        self.approval_dropdown.connect("notify::selected", self._on_approval)
        card.append(
            self._row(
                "Nível de acesso",
                "Decide quando o agente pode escrever, rodar comandos e buscar URLs. "
                "Acesso total também libera arquivos fora da pasta de trabalho.",
                self.approval_dropdown,
            )
        )

        self.plan_switch = Gtk.Switch()
        self.plan_switch.set_valign(Gtk.Align.CENTER)
        self.plan_switch.set_active(self.config.plan_mode)
        self.plan_switch.connect("notify::active", self._on_plan)
        card.append(
            self._row(
                "Modo plano",
                "O agente só investiga e propõe um plano, sem alterar arquivos nem rodar comandos.",
                self.plan_switch,
            )
        )

        self.steps = Gtk.SpinButton.new_with_range(1, 100, 1)
        self.steps.set_value(self.config.max_steps)
        self.steps.connect("value-changed", self._on_steps)
        card.append(self._row("Máximo de passos", "Limite de idas e voltas por mensagem.", self.steps))

        self.workspace_value = Gtk.Label(label=self._compact_path(str(self.config.workspace)))
        self.workspace_value.add_css_class("readonly-field")
        self.workspace_value.set_ellipsize(Pango.EllipsizeMode.START)
        self.workspace_value.set_max_width_chars(48)
        self.workspace_value.set_xalign(0.0)
        self.workspace_value.set_hexpand(True)
        self.workspace_value.set_tooltip_text(str(self.config.workspace))
        choose = Gtk.Button(label="Escolher…")
        choose.add_css_class("secondary-button")
        choose.connect("clicked", self._choose_workspace)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.append(self.workspace_value)
        row.append(choose)
        card.append(
            self._row(
                "Workspace",
                "Pasta de trabalho do agente. Fora do modo Acesso total, as ferramentas ficam presas a ela.",
                row,
            )
        )

    def _build_provider(self, page: Gtk.Box) -> None:
        card = self._section(page, "Provedor")
        self.provider_dropdown = Gtk.DropDown.new_from_strings(["—"])
        self.provider_dropdown.connect("notify::selected", self._on_provider_selected)
        card.append(
            self._row(
                "Provedor ativo",
                "Qualquer API compatível com OpenAI — ou a API nativa da Anthropic.",
                self.provider_dropdown,
            )
        )

        box, self.name_entry = self._field("Nome")
        card.append(box)
        box, self.url_entry = self._field("Base URL", "Ex.: https://api.openai.com/v1")
        card.append(box)

        self.kind_dropdown = Gtk.DropDown.new_from_strings(
            [label for _value, label in PROVIDER_KINDS]
        )
        self.kind_dropdown.set_hexpand(True)
        card.append(
            self._block(
                "Tipo de API",
                "Anthropic usa a API nativa; os demais, o formato OpenAI.",
                self.kind_dropdown,
            )
        )

        self.budget_spin = Gtk.SpinButton.new_with_range(0, 1000, 10)
        self.budget_spin.set_hexpand(True)
        self.budget_spin.set_halign(Gtk.Align.FILL)
        self.budget_spin.set_tooltip_text("0 usa o padrão do app (60k tokens)")
        card.append(
            self._block(
                "Orçamento de contexto",
                "Em milhares de tokens. 0 = padrão (60k).",
                self.budget_spin,
            )
        )

        box, self.key_entry = self._field(
            "API key", "Fica salva só neste computador, em ~/.config/the-harness (0600)."
        )
        self.key_entry.set_visibility(False)
        self.key_entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.key_entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "th-key-round-symbolic")
        card.append(box)

        box, self.model_entry = self._field("Modelo", "Ex.: gpt-4o-mini ou deepseek/deepseek-v4.1-flash:free")
        card.append(box)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.add_css_class("settings-row")
        self.status_label = Gtk.Label(label="")
        self.status_label.add_css_class("settings-hint")
        self.status_label.set_xalign(0.0)
        self.status_label.set_hexpand(True)
        actions.append(self.status_label)

        self.fetch_button = Gtk.Button(label="Buscar modelos")
        self.fetch_button.add_css_class("secondary-button")
        self.fetch_button.connect("clicked", self._fetch_models)
        actions.append(self.fetch_button)

        save = Gtk.Button(label="Salvar provedor")
        save.add_css_class("primary-button")
        save.connect("clicked", lambda _b: self._save_provider(notify=True))
        actions.append(save)
        card.append(actions)

        self.models_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.models_box.add_css_class("settings-row")
        self.models_box.set_visible(False)
        card.append(self.models_box)

        manage = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        manage.add_css_class("settings-row")
        add = Gtk.Button(label="Adicionar provedor")
        add.add_css_class("secondary-button")
        add.connect("clicked", self._add_provider)
        manage.append(add)
        remove = Gtk.Button(label="Remover este provedor")
        remove.add_css_class("danger-button")
        remove.connect("clicked", self._remove_provider)
        manage.append(remove)
        card.append(manage)

    def _build_about(self, page: Gtk.Box) -> None:
        card = self._section(page, "Sobre")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.add_css_class("settings-row")
        row.append(app_icon_image(46))
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text.set_hexpand(True)
        title = Gtk.Label(label=f"The Harness {APP_VERSION}")
        title.add_css_class("settings-label")
        title.set_xalign(0.0)
        text.append(title)
        sub = Gtk.Label(label="Runtime de agentes para Linux · MIT")
        sub.add_css_class("settings-hint")
        sub.set_xalign(0.0)
        text.append(sub)
        row.append(text)
        link = Gtk.LinkButton.new_with_label(APP_REPO, "GitHub")
        link.set_valign(Gtk.Align.CENTER)
        row.append(link)
        card.append(row)

    # -------------------------------------------------------------- actions
    def _toast(self, text: str) -> None:
        toast = Adw.Toast.new(text)
        toast.set_timeout(2)
        self._toast_overlay.add_toast(toast)

    def _on_theme(self, button: Gtk.ToggleButton, value: str) -> None:
        if not button.get_active():
            return
        self.config.theme = value
        self._on_apply_theme(value)

    def _on_approval(self, dropdown: Gtk.DropDown, _param) -> None:
        index = dropdown.get_selected()
        if 0 <= index < len(APPROVAL_OPTIONS):
            self.config.approval = APPROVAL_OPTIONS[index][0]
            self._on_changed()

    def _on_plan(self, switch: Gtk.Switch, _param) -> None:
        if self.config.plan_mode != switch.get_active():
            self.config.plan_mode = switch.get_active()
            self._on_changed()

    def _on_steps(self, spin: Gtk.SpinButton) -> None:
        self.config.data["max_steps"] = int(spin.get_value())
        self.config.save()

    def _choose_workspace(self, _button: Gtk.Button) -> None:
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
        self.workspace_value.set_text(self._compact_path(str(self.config.workspace)))
        self.workspace_value.set_tooltip_text(str(self.config.workspace))
        self._on_changed()

    @staticmethod
    def _compact_path(path: str) -> str:
        home = str(Path.home())
        return path.replace(home, "~", 1) if path.startswith(home) else path

    # ------------------------------------------------------------ providers
    def _refresh_providers(self) -> None:
        providers = self.config.providers
        self._provider_indexes = [p.get("id", "") for p in providers]
        self.provider_dropdown.set_model(Gtk.StringList.new([p.get("name") or p.get("id") for p in providers]))
        active = self.config.data.get("active_provider")
        if active in self._provider_indexes:
            self.provider_dropdown.set_selected(self._provider_indexes.index(active))
        elif providers:
            self.provider_dropdown.set_selected(0)

    def _on_provider_selected(self, dropdown: Gtk.DropDown, _param) -> None:
        index = dropdown.get_selected()
        if 0 <= index < len(self._provider_indexes):
            self._load_provider(self._provider_indexes[index])

    def _load_provider(self, provider_id: str) -> None:
        provider = self.config.provider(provider_id)
        if provider is None:
            return
        self._provider_id = provider_id
        self.name_entry.set_text(provider.get("name") or provider_id)
        self.url_entry.set_text(provider.get("base_url") or "")
        kind = str(provider.get("kind") or "")
        self.kind_dropdown.set_selected(
            1 if kind == "anthropic" else 0
        )
        try:
            budget = int(provider.get("context_budget") or 0)
        except (TypeError, ValueError):
            budget = 0
        self.budget_spin.set_value(max(0, budget // 1000))
        self.key_entry.set_text(provider.get("api_key") or "")
        self.model_entry.set_text(
            self.config.active_model if provider_id == self.config.data.get("active_provider") else (
                (provider.get("models") or [""])[0]
            )
        )
        self.status_label.set_text("")
        self.models_box.set_visible(False)

    def _collect_provider(self) -> dict[str, Any]:
        index = self.kind_dropdown.get_selected()
        kind = PROVIDER_KINDS[index][0] if 0 <= index < len(PROVIDER_KINDS) else ""
        return {
            "name": self.name_entry.get_text().strip() or (self._provider_id or "Provedor"),
            "base_url": self.url_entry.get_text().strip(),
            "api_key": self.key_entry.get_text().strip(),
            "kind": kind,
            "context_budget": int(self.budget_spin.get_value()) * 1000,
            "models": [self.model_entry.get_text().strip()] if self.model_entry.get_text().strip() else [],
        }

    def _save_provider(self, notify: bool) -> bool:
        if not self._provider_id:
            return False
        values = self._collect_provider()
        if not values["base_url"]:
            self.status_label.set_text("Informe a base URL.")
            return False
        if not self.model_entry.get_text().strip():
            self.status_label.set_text("Informe o modelo.")
            return False
        self.config.update_provider(self._provider_id, **values)
        self.config.set_active(self._provider_id, self.model_entry.get_text().strip())
        self._on_changed()
        self._refresh_providers()
        self.status_label.set_text("Salvo.")
        if notify:
            self._toast("Provedor salvo")
        return True

    def _fetch_models(self, _button: Gtk.Button) -> None:
        if not self.url_entry.get_text().strip():
            self.status_label.set_text("Informe a base URL.")
            return
        self.fetch_button.set_sensitive(False)
        self.status_label.set_text("Buscando modelos…")
        base_url = self.url_entry.get_text().strip()
        key = self.key_entry.get_text().strip()
        index = self.kind_dropdown.get_selected()
        kind = PROVIDER_KINDS[index][0] if 0 <= index < len(PROVIDER_KINDS) else ""
        thread = threading.Thread(target=self._fetch_worker, args=(base_url, key, kind), daemon=True)
        thread.start()

    def _fetch_worker(self, base_url: str, key: str, kind: str = "") -> None:
        try:
            provider = make_provider({"kind": kind, "base_url": base_url, "api_key": key}, "")
            models = provider.list_models()
            GLib.idle_add(self._models_ready, models, None)
        except ProviderError as exc:
            GLib.idle_add(self._models_ready, [], str(exc))

    def _models_ready(self, models: list[str], error: str | None) -> bool:
        self.fetch_button.set_sensitive(True)
        while self.models_box.get_first_child() is not None:
            self.models_box.remove(self.models_box.get_first_child())
        if error:
            self.status_label.set_text(error[:160])
            self.models_box.set_visible(False)
            return False
        if not models:
            self.status_label.set_text("Nenhum modelo encontrado.")
            return False
        self.status_label.set_text(f"{len(models)} modelos encontrados. Clique para usar.")
        self.models_box.set_visible(True)
        for model in models[:40]:
            row = pill(model, "cpu", on_click=lambda m=model: self._pick_model(m))
            row.set_halign(Gtk.Align.START)
            self.models_box.append(row)
        return False

    def _pick_model(self, model: str) -> None:
        self.model_entry.set_text(model)
        self.status_label.set_text("Modelo selecionado. Clique em Salvar provedor.")

    def _add_provider(self, _button: Gtk.Button) -> None:
        index = len(self.config.providers) + 1
        provider = self.config.add_provider(
            {
                "id": f"custom-{index}",
                "name": f"Provedor {index}",
                "base_url": "https://",
                "api_key": "",
                "models": [],
            }
        )
        self._refresh_providers()
        self.provider_dropdown.set_selected(self._provider_indexes.index(provider["id"]))
        self._load_provider(provider["id"])
        self.name_entry.grab_focus()

    def _remove_provider(self, _button: Gtk.Button) -> None:
        if not self._provider_id:
            return
        if len(self.config.providers) <= 1:
            self.status_label.set_text("Mantenha pelo menos um provedor.")
            return
        self.config.remove_provider(self._provider_id)
        self._provider_id = None
        self._refresh_providers()
        if self._provider_indexes:
            self.provider_dropdown.set_selected(0)
            self._load_provider(self._provider_indexes[0])
        self._on_changed()
        self._toast("Provedor removido")
