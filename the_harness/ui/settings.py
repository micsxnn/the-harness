"""Ajustes nativos do The Harness: geral, provedores e aparência.

O diálogo é um ``Adw.PreferencesDialog``: nada aqui recria a aparência web
antiga. Cada mudança passa pelo ``WebController`` — o mesmo cérebro que a
interface web usava — para que sessões, provedor ativo e temas continuem
coerentes entre as duas superfícies.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from ..config import PROVIDER_PRESETS
from ..core.theme import relative_luminance
from ..paths import resource_path
from ..version import APP_AUTHOR, APP_ID, APP_NAME, APP_REPO, APP_VERSION
from ..web.controller import WebController, WebError
from .icons import icon
from .theme_picker import ThemeSwatch

PHOTO_LIMIT = 8_000_000
PHOTO_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif")

APPROVAL_ORDER = ("ask", "auto", "full")
APPROVAL_LABELS = (
    "Perguntar",
    "Automático",
    "Acesso total",
)

KIND_ORDER = ("openai", "anthropic")
KIND_LABELS = ("Compatível com OpenAI", "Anthropic nativa")

MAX_STEPS = (1, 100)
BUDGET_MAX_THOUSANDS = 2000


def _theme_subtitle(record: dict[str, Any]) -> str:
    """Honest subtitle for a dark-only window.

    Photo- and agent-generated themes may carry light surfaces; the native
    window keeps Adwaita dark and applies only the accent (plus a wallpaper),
    so a light record must not promise a light interface.
    """
    description = str(record.get("description") or "").strip()
    colors = record.get("colors") or {}
    surface = str(colors.get("content") or colors.get("window") or "")
    light = False
    if surface:
        try:
            light = relative_luminance(surface) > 0.5
        except Exception:
            light = False
    if light:
        description = "Acento claro sobre as superfícies escuras do Adwaita."
    elif not description:
        description = "Tema personalizado"
    if str(record.get("background_image") or "").strip():
        description = f"{description} · papel de parede"
    return description


def _compact_path(path: str | Path) -> str:
    """Caminho curto com ``~`` no lugar da pasta pessoal."""
    try:
        resolved = Path(str(path)).expanduser()
        home = Path.home()
        relative = resolved.relative_to(home)
    except (ValueError, RuntimeError, OSError):
        return str(path)
    text = str(relative)
    return "~" if text in ("", ".") else "~/" + text


def _read_text(widget: Any) -> str:
    try:
        return str(widget.get_text() or "").strip()
    except Exception:
        return ""


class SettingsDialog(Adw.PreferencesDialog):
    """Ajustes em três páginas: Geral, Provedores e Aparência."""

    def __init__(
        self,
        parent: Gtk.Window,
        controller: WebController,
        theme_manager,
        on_changed: Callable[[], None],
        on_theme_options: Callable[[list[dict]], None],
        on_generate_themes: Callable[[], None],
    ):
        super().__init__()
        self._parent = parent
        self._controller = controller
        self._themes = theme_manager
        self._on_changed = on_changed
        self._on_theme_options = on_theme_options
        self._on_generate_themes = on_generate_themes

        self.set_title("Ajustes")
        self.set_content_width(620)
        self.set_content_height(760)

        self._editing_id: str = str(controller.config.data.get("active_provider") or "")
        self._models: list[str] = []
        self._editor_rows: list[Gtk.Widget] = []
        self._model_rows: list[Gtk.Widget] = []
        self._theme_rows: list[Gtk.Widget] = []
        self._busy = False
        self._syncing = False
        self._photo_spinner: Gtk.Spinner | None = None
        self._photo_row: Adw.ActionRow | None = None
        self.pages: dict[str, Adw.PreferencesPage] = {}

        self._syncing = True
        try:
            self._build_general()
            self._build_providers()
            self._build_appearance()
        finally:
            self._syncing = False

    # ------------------------------------------------------------------ utils
    def present(self, parent: Gtk.Widget | None = None) -> None:  # type: ignore[override]
        parent = parent or self._parent
        try:
            super().present(parent)
        except TypeError:
            super().present()

    def _toast(self, message: str) -> None:
        toast = Adw.Toast.new(str(message))
        toast.set_timeout(4)
        self.add_toast(toast)

    def _notify_changed(self) -> None:
        try:
            self._on_changed()
        except Exception:
            pass

    def _state(self) -> dict[str, Any]:
        try:
            return dict(self._controller.state())
        except Exception:
            return {}

    def _config(self) -> dict[str, Any]:
        return dict(self._state().get("config") or {})

    def _providers(self) -> list[dict[str, Any]]:
        return list(self._state().get("providers") or [])

    def _provider(self, provider_id: str) -> dict[str, Any] | None:
        for provider in self._providers():
            if str(provider.get("id") or "") == provider_id:
                return provider
        return None

    def _raw_provider(self, provider_id: str) -> dict[str, Any]:
        """O dicionário salvo no config (``state()`` só expõe o padrão de contexto)."""
        if provider_id:
            try:
                found = self._controller.config.provider(provider_id)
            except Exception:
                found = None
            if isinstance(found, dict):
                return found
        return {}

    @staticmethod
    def _button(image_name: str, label: str | None = None) -> Gtk.Button:
        button = Gtk.Button()
        if label is None:
            button.set_child(icon(image_name, 14))
        else:
            button.set_child(SettingsDialog._button_box(image_name, label))
        return button

    @staticmethod
    def _button_box(image_name: str | None, label: str) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        if image_name:
            box.append(icon(image_name, 14))
        box.append(Gtk.Label(label=label))
        return box

    # ------------------------------------------------------------------ geral
    def _build_general(self) -> None:
        config = self._config()
        page = Adw.PreferencesPage(
            title="Geral",
            icon_name="preferences-system-symbolic",
        )
        self.add(page)
        self.pages["geral"] = page

        workspace = Adw.PreferencesGroup(
            title="Workspace",
            description="A pasta em que o agente pode ler e escrever.",
        )
        self._workspace_row = Adw.ActionRow(title="Pasta de trabalho")
        self._workspace_row.set_subtitle(_compact_path(config.get("workspace") or ""))
        pick = Gtk.Button(label="Escolher…")
        pick.set_valign(Gtk.Align.CENTER)
        pick.connect("clicked", lambda _button: self._choose_workspace())
        self._workspace_row.add_suffix(pick)
        workspace.add(self._workspace_row)
        page.add(workspace)

        behavior = Adw.PreferencesGroup(title="Comportamento")
        self._approval_row = Adw.ComboRow(
            title="Nível de acesso",
            subtitle="O que o agente pode fazer sem pedir permissão.",
        )
        self._approval_row.set_model(Gtk.StringList.new(list(APPROVAL_LABELS)))
        approval = str(config.get("approval") or "ask")
        self._approval_row.set_selected(
            APPROVAL_ORDER.index(approval) if approval in APPROVAL_ORDER else 0
        )
        self._approval_row.connect("notify::selected", self._on_approval)
        behavior.add(self._approval_row)

        self._plan_row = Adw.SwitchRow(
            title="Modo plano",
            subtitle="O agente investiga e propõe um plano, sem alterar arquivos.",
        )
        self._plan_row.set_active(bool(config.get("plan_mode")))
        self._plan_row.connect("notify::active", self._on_plan)
        behavior.add(self._plan_row)

        self._steps_row = Adw.SpinRow.new_with_range(MAX_STEPS[0], MAX_STEPS[1], 1)
        self._steps_row.set_title("Máximo de passos")
        self._steps_row.set_subtitle("Quantas ações o agente pode encadear por pedido.")
        self._steps_row.set_value(float(config.get("max_steps") or 24))
        self._steps_row.connect("notify::value", self._on_steps)
        behavior.add(self._steps_row)

        self._reasoning_row = Adw.SwitchRow(
            title="Mostrar raciocínio",
            subtitle="Exibe o resumo do raciocínio do modelo quando ele envia.",
        )
        self._reasoning_row.set_active(bool(config.get("show_reasoning")))
        self._reasoning_row.connect("notify::active", self._on_reasoning)
        behavior.add(self._reasoning_row)
        page.add(behavior)

        about_group = Adw.PreferencesGroup(title="Sobre")
        about_row = Adw.ActionRow(
            title="Sobre o The Harness",
            subtitle=f"Versão {APP_VERSION} · MIT",
            activatable=True,
        )
        about_row.add_suffix(icon("chevron-right", 14, "secondary"))
        about_row.connect("activated", lambda _row: self._show_about())
        about_group.add(about_row)
        page.add(about_group)

    def _choose_workspace(self) -> None:
        dialog = Gtk.FileDialog(title="Escolher a pasta de trabalho", modal=True)
        current = str(self._config().get("workspace") or "")
        if current and Path(current).is_dir():
            try:
                dialog.set_initial_folder(Gio.File.new_for_path(current))
            except Exception:
                pass
        dialog.select_folder(self._parent, None, self._workspace_chosen)

    def _workspace_chosen(self, dialog: Gtk.FileDialog, result) -> None:
        try:
            folder = dialog.select_folder_finish(result)
        except GLib.Error:
            return
        if folder is None:
            return
        path = folder.get_path() or ""
        if not path:
            return
        try:
            self._controller.update_settings({"workspace": path})
        except WebError as error:
            self._toast(str(error))
            return
        except Exception as error:  # pragma: no cover - last resort
            self._toast(f"Não foi possível trocar a pasta: {error}")
            return
        self._workspace_row.set_subtitle(_compact_path(path))
        self._toast("Workspace atualizado.")
        self._notify_changed()

    def _on_approval(self, row: Adw.ComboRow, _param) -> None:
        if self._syncing:
            return
        index = int(row.get_selected())
        value = APPROVAL_ORDER[index] if 0 <= index < len(APPROVAL_ORDER) else "ask"
        try:
            self._controller.update_settings({"approval": value})
        except WebError as error:
            self._toast(str(error))
            return
        self._notify_changed()

    def _on_plan(self, row: Adw.SwitchRow, _param) -> None:
        if self._syncing:
            return
        try:
            self._controller.update_settings({"plan_mode": bool(row.get_active())})
        except WebError as error:
            self._toast(str(error))
            return
        self._notify_changed()

    def _on_steps(self, row: Adw.SpinRow, _param) -> None:
        if self._syncing:
            return
        value = int(round(row.get_value()))
        try:
            self._controller.update_settings({"max_steps": value})
        except WebError as error:
            self._toast(str(error))
            return
        self._notify_changed()

    def _on_reasoning(self, row: Adw.SwitchRow, _param) -> None:
        if self._syncing:
            return
        try:
            self._controller.update_settings({"show_reasoning": bool(row.get_active())})
        except WebError as error:
            self._toast(str(error))
            return
        self._notify_changed()

    def _show_about(self) -> None:
        dialog = Adw.AboutDialog(
            application_name=APP_NAME,
            application_icon=APP_ID,
            version=APP_VERSION,
            developer_name=APP_AUTHOR,
            developers=[APP_AUTHOR],
            website=APP_REPO,
            issue_url=f"{APP_REPO}/issues",
            license_type=Gtk.License.MIT_X11,
            comments="Agente de programação para o seu desktop, com interface nativa GTK4.",
        )
        # O ícone do app é um arquivo empacotado; o GTK aceita caminho absoluto,
        # mas se não houver imagem usamos o nome de aplicativo registrado.
        icon_path = resource_path("icon.png")
        if icon_path.is_file():
            dialog.set_application_icon(str(icon_path))
        try:
            dialog.set_debug_info(f"GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}")
        except Exception:
            pass
        parent = self.get_root() or self._parent
        try:
            dialog.present(parent)
        except Exception:
            pass

    # -------------------------------------------------------------- provedores
    def _build_providers(self) -> None:
        page = Adw.PreferencesPage(title="Provedores", icon_name="applications-system-symbolic")
        self._provider_page = page
        self.add(page)
        self.pages["provedores"] = page

        chooser = Adw.PreferencesGroup(
            title="Provedor",
            description="Escolha qual provedor editar. O provedor em uso só muda ao salvar e ativar.",
        )
        self._provider_combo = Adw.ComboRow(title="Em edição")
        self._provider_combo.connect("notify::selected", self._on_provider_selected)
        chooser.add(self._provider_combo)
        page.add(chooser)
        self._chooser_group = chooser

        self._editor_group = Adw.PreferencesGroup(title="Dados do provedor")
        page.add(self._editor_group)

        self._models_group = Adw.PreferencesGroup(
            title="Modelos salvos",
            description="Clique em um modelo para colocá-lo no campo acima.",
        )
        page.add(self._models_group)

        self._actions_group = Adw.PreferencesGroup()
        self._actions_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._actions_box.set_halign(Gtk.Align.END)
        self._actions_box.set_margin_top(4)
        self._actions_box.set_margin_bottom(4)

        self._add_button = Gtk.Button(label="Adicionar provedor")
        self._add_button.connect("clicked", lambda _button: self._add_provider_dialog())
        self._actions_box.append(self._add_button)

        self._remove_button = Gtk.Button(label="Remover")
        self._remove_button.add_css_class("destructive-action")
        self._remove_button.connect("clicked", lambda _button: self._remove_provider())
        self._actions_box.append(self._remove_button)

        self._fetch_button = self._button("view-refresh-symbolic", "Buscar modelos")
        self._fetch_button.connect("clicked", lambda _button: self._fetch_models())
        self._actions_box.append(self._fetch_button)

        self._save_button = Gtk.Button(label="Salvar provedor")
        self._save_button.add_css_class("suggested-action")
        self._save_button.connect("clicked", lambda _button: self._save_provider(activate=True))
        self._actions_box.append(self._save_button)

        self._actions_group.add(self._actions_box)
        page.add(self._actions_group)

        self._refresh_provider_ui()

    def _refresh_provider_ui(self) -> None:
        providers = self._providers()
        ids = [str(provider.get("id") or "") for provider in providers]
        if self._editing_id not in ids:
            self._editing_id = ids[0] if ids else ""
        self._syncing = True
        try:
            self._provider_combo.set_model(
                Gtk.StringList.new([str(provider.get("name") or provider.get("id") or "") for provider in providers])
            )
            if self._editing_id in ids:
                self._provider_combo.set_selected(ids.index(self._editing_id))
        finally:
            self._syncing = False
        self._remove_button.set_sensitive(len(providers) > 1)
        self._rebuild_editor()

    def _on_provider_selected(self, row: Adw.ComboRow, _param) -> None:
        if self._syncing:
            return
        providers = self._providers()
        index = int(row.get_selected())
        if 0 <= index < len(providers):
            self._editing_id = str(providers[index].get("id") or "")
            self._rebuild_editor()

    def _clear_group(self, group: Adw.PreferencesGroup, rows: list[Gtk.Widget]) -> None:
        while rows:
            row = rows.pop()
            try:
                group.remove(row)
            except Exception:
                pass

    def _rebuild_editor(self) -> None:
        self._clear_group(self._editor_group, self._editor_rows)
        self._clear_group(self._models_group, self._model_rows)
        provider = self._provider(self._editing_id)
        if provider is None:
            self._editor_group.set_description("Nenhum provedor configurado.")
            return
        self._editor_group.set_description(
            "A chave fica só no seu computador; deixe o campo em branco para preservá-la."
        )
        self._models = [str(model) for model in provider.get("models") or []]
        active_id = str(self._state().get("active_provider") or "")
        active_model = str(self._state().get("active_model") or "")

        self._name_row = Adw.EntryRow(title="Nome")
        self._name_row.set_text(str(provider.get("name") or ""))
        self._add_editor_row(self._name_row)

        self._base_row = Adw.EntryRow(title="Base URL")
        self._base_row.set_text(str(provider.get("base_url") or ""))
        self._add_editor_row(self._base_row)

        self._kind_row = Adw.ComboRow(title="Tipo de API")
        self._kind_row.set_model(Gtk.StringList.new(list(KIND_LABELS)))
        kind = str(provider.get("kind") or "openai")
        self._kind_row.set_selected(KIND_ORDER.index(kind) if kind in KIND_ORDER else 0)
        self._add_editor_row(self._kind_row)

        raw_budget = self._raw_provider(self._editing_id).get("context_budget")
        try:
            budget = int(raw_budget)
        except (TypeError, ValueError):
            budget = 0
        self._budget_row = Adw.SpinRow.new_with_range(0, BUDGET_MAX_THOUSANDS, 1)
        self._budget_row.set_title("Orçamento de contexto")
        self._budget_row.set_subtitle("Em milhares de tokens · 0 usa o padrão")
        self._budget_row.set_value(float(round(budget / 1000)) if budget else 0.0)
        self._add_editor_row(self._budget_row)

        self._key_row = Adw.PasswordEntryRow(title="API key")
        self._key_row.set_show_apply_button(False)
        self._key_row.set_tooltip_text(
            "chave salva · deixe em branco para manter" if provider.get("has_key") else "cole a API key"
        )
        self._add_editor_row(self._key_row)

        self._clear_key_row = Adw.SwitchRow(
            title="Limpar chave salva",
            subtitle="Remove a chave guardada neste provedor ao salvar.",
        )
        self._add_editor_row(self._clear_key_row)

        self._model_row = Adw.EntryRow(title="Modelo em uso")
        default_model = active_model if active_id == self._editing_id else (self._models[0] if self._models else "")
        self._model_row.set_text(default_model)
        self._add_editor_row(self._model_row)

        if not self._models:
            empty = Adw.ActionRow(title="Nenhum modelo salvo")
            empty.set_subtitle("Busque os modelos do provedor ou digite um nome acima.")
            empty.set_activatable(False)
            self._add_model_row(empty)
        else:
            for model in self._models:
                in_use = active_id == self._editing_id and model == active_model
                row = Adw.ActionRow(title=model, activatable=True)
                if in_use:
                    row.set_subtitle("Em uso")
                    row.add_suffix(icon("check", 14, "accent"))
                else:
                    row.add_suffix(icon("chevron-right", 13, "secondary"))
                row.connect("activated", lambda _row, value=model: self._pick_model(value))
                self._add_model_row(row)

    def _add_editor_row(self, row: Gtk.Widget) -> None:
        self._editor_group.add(row)
        self._editor_rows.append(row)

    def _add_model_row(self, row: Gtk.Widget) -> None:
        self._models_group.add(row)
        self._model_rows.append(row)

    def _pick_model(self, model: str) -> None:
        try:
            self._model_row.set_text(model)
        except Exception:
            pass

    def _payload(self) -> dict[str, Any]:
        kind_index = int(self._kind_row.get_selected())
        kind = KIND_ORDER[kind_index] if 0 <= kind_index < len(KIND_ORDER) else "openai"
        payload: dict[str, Any] = {
            "name": _read_text(self._name_row),
            "base_url": _read_text(self._base_row),
            "kind": kind,
            "models": list(self._models),
        }
        thousands = int(round(self._budget_row.get_value()))
        payload["context_budget"] = thousands * 1000 if thousands > 0 else ""
        key = _read_text(self._key_row)
        if key:
            payload["api_key"] = key
        elif self._clear_key_row.get_active():
            payload["clear_key"] = True
        return payload

    def _save_provider(self, activate: bool = False, quiet: bool = False) -> bool:
        if not self._editing_id:
            self._toast("Escolha um provedor para salvar.")
            return False
        model = _read_text(self._model_row)
        if model and model not in self._models:
            self._models.append(model)
        payload = self._payload()
        try:
            self._controller.save_provider(self._editing_id, payload)
            if activate:
                chosen = model or (self._models[0] if self._models else "")
                if not chosen:
                    raise WebError("informe o modelo que deseja usar")
                self._controller.update_settings({"provider": self._editing_id, "model": chosen})
        except WebError as error:
            self._toast(str(error))
            return False
        except Exception as error:  # pragma: no cover - last resort
            self._toast(f"Não foi possível salvar: {error}")
            return False
        self._toast("Provedor salvo e ativado." if activate else "Provedor salvo.")
        self._refresh_provider_ui()
        self._notify_changed()
        return True

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        for widget in (
            self._save_button,
            self._fetch_button,
            self._add_button,
            self._remove_button,
        ):
            widget.set_sensitive(not busy)
        if not busy:
            self._remove_button.set_sensitive(len(self._providers()) > 1)
        if message:
            self._toast(message)

    def _fetch_models(self) -> None:
        if self._busy or not self._editing_id:
            return
        if not self._save_provider(activate=False):
            return
        provider_id = self._editing_id
        self._set_busy(True)
        self._fetch_button.set_child(self._button_box(None, "Buscando…"))
        self._spinner = Gtk.Spinner()
        self._spinner.start()
        self._actions_box.prepend(self._spinner)

        def worker() -> None:
            try:
                models = self._controller.fetch_models(provider_id)
            except WebError as error:
                GLib.idle_add(self._models_failed, str(error))
            except Exception as error:  # pragma: no cover - last resort
                GLib.idle_add(
                    self._models_failed,
                    f"Não foi possível buscar os modelos: {error}",
                )
            else:
                GLib.idle_add(self._models_ready, provider_id, list(models))

        threading.Thread(target=worker, name="harness-fetch-models", daemon=True).start()

    def _stop_spinner(self) -> None:
        spinner = getattr(self, "_spinner", None)
        if spinner is not None:
            try:
                spinner.stop()
                self._actions_box.remove(spinner)
            except Exception:
                pass
            self._spinner = None
        try:
            self._fetch_button.set_child(self._button_box("view-refresh-symbolic", "Buscar modelos"))
        except Exception:
            pass

    def _models_ready(self, provider_id: str, models: list[str]) -> bool:
        self._stop_spinner()
        self._set_busy(False)
        if provider_id != self._editing_id:
            return False
        self._refresh_provider_ui()
        if models:
            self._toast(f"{len(models)} modelos encontrados.")
        else:
            self._toast("O provedor não devolveu modelos.")
        self._notify_changed()
        return False

    def _models_failed(self, message: str) -> bool:
        self._stop_spinner()
        self._set_busy(False)
        self._toast(message or "Não foi possível buscar os modelos.")
        return False

    # --------------------------------------------------------- adicionar/remover
    def _add_provider_dialog(self) -> None:
        names = [str(preset.get("name") or preset.get("id") or "") for preset in PROVIDER_PRESETS]
        combo = Adw.ComboRow(title="Modelo de provedor")
        combo.set_model(Gtk.StringList.new(names))
        combo.set_selected(0)

        name_row = Adw.EntryRow(title="Nome")
        name_row.set_text(names[0] if names else "")
        base_row = Adw.EntryRow(title="Base URL")
        base_row.set_text(str(PROVIDER_PRESETS[0].get("base_url") or "") if PROVIDER_PRESETS else "")

        def on_preset(row: Adw.ComboRow, _param, *_args) -> None:
            index = int(row.get_selected())
            if 0 <= index < len(PROVIDER_PRESETS):
                preset = PROVIDER_PRESETS[index]
                name_row.set_text(str(preset.get("name") or ""))
                base_row.set_text(str(preset.get("base_url") or ""))

        combo.connect("notify::selected", on_preset)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.append(combo)
        box.append(name_row)
        box.append(base_row)
        hint = Gtk.Label(
            label="Para um provedor fora da lista, escolha “Personalizado” e edite a base URL."
        )
        hint.add_css_class("caption")
        hint.add_css_class("dim-label")
        hint.set_xalign(0.0)
        hint.set_wrap(True)
        box.append(hint)

        dialog = Adw.AlertDialog(
            heading="Adicionar provedor",
            body="Escolha um preset e ajuste o necessário.",
        )
        dialog.set_extra_child(box)
        dialog.add_response("cancel", "Cancelar")
        dialog.add_response("add", "Adicionar")
        dialog.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("add")
        dialog.set_close_response("cancel")

        def done(alert: Adw.AlertDialog, result) -> None:
            try:
                response = alert.choose_finish(result)
            except GLib.Error:
                return
            if response != "add":
                return
            preset_index = int(combo.get_selected())
            preset = (
                dict(PROVIDER_PRESETS[preset_index])
                if 0 <= preset_index < len(PROVIDER_PRESETS)
                else {}
            )
            name = _read_text(name_row) or str(preset.get("name") or "Personalizado")
            base_url = _read_text(base_row)
            self._create_provider(name, base_url, preset)

        dialog.choose(self._parent, None, done)

    def _create_provider(self, name: str, base_url: str, preset: dict[str, Any]) -> None:
        try:
            created = self._controller.add_provider({"name": name, "base_url": base_url})
        except WebError as error:
            self._toast(str(error))
            return
        except Exception as error:  # pragma: no cover - last resort
            self._toast(f"Não foi possível adicionar: {error}")
            return
        provider_id = str(created.get("id") or "")
        extra: dict[str, Any] = {}
        if preset.get("kind"):
            extra["kind"] = str(preset["kind"])
        if preset.get("models"):
            extra["models"] = [str(model) for model in preset["models"]]
        if preset.get("context_budget"):
            extra["context_budget"] = int(preset["context_budget"])
        if preset.get("api_key"):
            extra["api_key"] = str(preset["api_key"])
        if extra:
            try:
                self._controller.save_provider(provider_id, extra)
            except WebError as error:
                self._toast(str(error))
            except Exception:
                pass
        self._editing_id = provider_id
        self._refresh_provider_ui()
        self._toast(f"Provedor “{name}” adicionado.")
        self._notify_changed()

    def _remove_provider(self) -> None:
        provider = self._provider(self._editing_id)
        if provider is None:
            return
        if len(self._providers()) <= 1:
            self._toast("Mantenha pelo menos um provedor.")
            return
        name = str(provider.get("name") or provider.get("id") or "")
        dialog = Adw.AlertDialog(
            heading="Remover provedor?",
            body=f"“{name}” será removido da configuração. A chave salva também é apagada.",
        )
        dialog.add_response("cancel", "Cancelar")
        dialog.add_response("remove", "Remover")
        dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def done(alert: Adw.AlertDialog, result) -> None:
            try:
                response = alert.choose_finish(result)
            except GLib.Error:
                return
            if response != "remove":
                return
            try:
                self._controller.remove_provider(self._editing_id)
            except WebError as error:
                self._toast(str(error))
                return
            except Exception as error:  # pragma: no cover - last resort
                self._toast(f"Não foi possível remover: {error}")
                return
            self._editing_id = ""
            self._refresh_provider_ui()
            self._toast("Provedor removido.")
            self._notify_changed()

        dialog.choose(self._parent, None, done)

    # ---------------------------------------------------------------- aparência
    def _build_appearance(self) -> None:
        page = Adw.PreferencesPage(title="Aparência", icon_name="applications-graphics-symbolic")
        self._appearance_page = page
        self.add(page)
        self.pages["aparencia"] = page

        identity_group = Adw.PreferencesGroup(title="Aparência")
        identity_row = Adw.ActionRow(
            title="Tema escuro",
            subtitle="A interface nativa usa sempre o Adwaita escuro, com contraste único.",
            activatable=False,
        )
        identity_row.add_prefix(icon("weather-clear-night-symbolic", 16, "secondary"))
        identity_group.add(identity_row)
        page.add(identity_group)

        self._custom_group = Adw.PreferencesGroup(
            title="Temas personalizados",
            description=(
                "Temas mudam o acento e o papel de parede; os widgets continuam nativos do Adwaita."
            ),
        )
        self._theme_rows: list[Gtk.Widget] = []
        page.add(self._custom_group)

        source_group = Adw.PreferencesGroup(title="Criar temas")
        self._photo_row = Adw.ActionRow(
            title="Tema a partir de uma foto…",
            subtitle="As cores da imagem viram quatro variações de tema.",
            activatable=True,
        )
        self._photo_row.add_suffix(icon("folder-pictures", 16, "secondary"))
        self._photo_row.connect("activated", lambda _row: self._choose_photo())
        source_group.add(self._photo_row)

        self._photo_spinner = Gtk.Spinner()
        self._photo_spinner.set_visible(False)
        self._photo_row.add_suffix(self._photo_spinner)

        self._more_row = Adw.ActionRow(
            title="Gerar mais 4 temas",
            subtitle="Pede ao agente quatro novas propostas.",
            activatable=True,
        )
        self._more_row.add_suffix(icon("starred-symbolic", 16, "secondary"))
        self._more_row.connect("activated", lambda _row: self._generate_more())
        source_group.add(self._more_row)

        self._reset_row = Adw.ActionRow(
            title="Restaurar o tema padrão",
            subtitle="Volta ao Adwaita puro, sem acento personalizado.",
            activatable=True,
        )
        self._reset_row.add_suffix(icon("view-refresh-symbolic", 16, "secondary"))
        self._reset_row.connect("activated", lambda _row: self._reset_theme())
        source_group.add(self._reset_row)
        page.add(source_group)

        self._refresh_themes()

    def _custom_record(self) -> dict[str, Any] | None:
        theme_id = str(self._controller.config.data.get("custom_theme") or "")
        if not theme_id:
            return None
        try:
            return self._controller.theme_store.load(theme_id)
        except Exception:
            return None

    def _refresh_themes(self) -> None:
        self._clear_group(self._custom_group, self._theme_rows)
        try:
            records = list(self._controller.theme_store.list())
        except Exception:
            records = []
        current = str(self._controller.config.data.get("custom_theme") or "")
        if not records:
            empty = Adw.ActionRow(title="Nenhum tema personalizado")
            empty.set_subtitle(
                "Crie um a partir de uma foto ou peça ao agente para propor quatro."
            )
            empty.set_activatable(False)
            self._custom_group.add(empty)
            self._theme_rows.append(empty)
            return
        for record in records:
            theme_id = str(record.get("id") or "")
            title = str(record.get("name") or theme_id)
            subtitle = _theme_subtitle(record)
            row = Adw.ActionRow(title=title, subtitle=subtitle)
            row.add_prefix(ThemeSwatch(record.get("colors") or {}, 68, 44))

            use = Gtk.Button(label="Aplicar")
            use.add_css_class("flat")
            use.set_valign(Gtk.Align.CENTER)
            use.set_sensitive(bool(theme_id) and theme_id != current)
            use.connect("clicked", lambda _button, value=theme_id: self._apply_theme(value))
            row.add_suffix(use)

            if theme_id == current:
                row.add_suffix(icon("check", 14, "accent"))

            remove = Gtk.Button()
            remove.add_css_class("flat")
            remove.set_child(icon("trash", 14, "danger"))
            remove.set_tooltip_text("Remover tema")
            remove.set_valign(Gtk.Align.CENTER)
            remove.connect("clicked", lambda _button, value=theme_id, name=title: self._remove_theme(value, name))
            row.add_suffix(remove)
            self._custom_group.add(row)
            self._theme_rows.append(row)

    def _apply_theme(self, theme_id: str) -> None:
        if not theme_id:
            return
        try:
            record = self._controller.apply_theme(theme_id)
        except WebError as error:
            self._toast(str(error))
            return
        except Exception as error:  # pragma: no cover - last resort
            self._toast(f"Não foi possível aplicar: {error}")
            return
        try:
            self._themes.set_custom(record)
        except Exception:
            pass
        self._toast(f"Tema aplicado: {record.get('name') or theme_id}")
        self._refresh_themes()
        self._notify_changed()

    def _remove_theme(self, theme_id: str, name: str) -> None:
        dialog = Adw.AlertDialog(
            heading="Remover tema?",
            body=f"“{name}” será apagado. O papel de parede da foto não é apagado.",
        )
        dialog.add_response("cancel", "Cancelar")
        dialog.add_response("remove", "Remover")
        dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def done(alert: Adw.AlertDialog, result) -> None:
            try:
                response = alert.choose_finish(result)
            except GLib.Error:
                return
            if response != "remove":
                return
            was_active = str(self._controller.config.data.get("custom_theme") or "") == theme_id
            try:
                self._controller.theme_store.delete(theme_id)
            except Exception as error:  # pragma: no cover - last resort
                self._toast(f"Não foi possível remover: {error}")
                return
            if was_active:
                try:
                    self._controller.update_settings({"custom_theme": ""})
                except WebError as error:
                    self._toast(str(error))
                try:
                    self._themes.set_custom(None)
                except Exception:
                    pass
            self._toast("Tema removido.")
            self._refresh_themes()
            self._notify_changed()

        dialog.choose(self._parent, None, done)

    def _reset_theme(self) -> None:
        try:
            self._controller.update_settings({"custom_theme": ""})
        except WebError as error:
            self._toast(str(error))
            return
        try:
            self._themes.set_custom(None)
        except Exception:
            pass
        self._toast("Tema padrão restaurado.")
        self._refresh_themes()
        self._notify_changed()

    def _generate_more(self) -> None:
        self.close()
        try:
            self._on_generate_themes()
        except Exception:
            pass

    # ------------------------------------------------------------------- foto
    def _choose_photo(self) -> None:
        dialog = Gtk.FileDialog(title="Escolher uma foto", modal=True)
        images = Gtk.FileFilter()
        images.set_name("Imagens")
        images.add_mime_type("image/*")
        for suffix in ("png", "jpg", "jpeg", "webp", "gif", "avif"):
            images.add_suffix(suffix)
        dialog.set_default_filter(images)
        dialog.open(self._parent, None, self._photo_chosen)

    def _photo_chosen(self, dialog: Gtk.FileDialog, result) -> None:
        try:
            chosen = dialog.open_finish(result)
        except GLib.Error:
            return
        if chosen is None:
            return
        path = chosen.get_path() or ""
        if not path:
            self._toast("Escolha um arquivo de imagem do computador.")
            return
        self._ask_photo_name(Path(path))

    def _ask_photo_name(self, path: Path) -> None:
        entry = Adw.EntryRow(title="Nome do tema")
        entry.set_text(path.stem[:40] or "foto")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.append(entry)
        hint = Gtk.Label(
            label="Serve para reconhecer a foto depois; os temas gerados ganham nomes próprios."
        )
        hint.add_css_class("caption")
        hint.add_css_class("dim-label")
        hint.set_xalign(0.0)
        hint.set_wrap(True)
        box.append(hint)

        dialog = Adw.AlertDialog(
            heading="Temas a partir de uma foto",
            body="Dê um nome para esta foto.",
        )
        dialog.set_extra_child(box)
        dialog.add_response("cancel", "Cancelar")
        dialog.add_response("use", "Gerar temas")
        dialog.set_response_appearance("use", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("use")
        dialog.set_close_response("cancel")

        def done(alert: Adw.AlertDialog, result) -> None:
            try:
                response = alert.choose_finish(result)
            except GLib.Error:
                return
            if response != "use":
                return
            name = _read_text(entry) or path.stem or "foto"
            self._start_photo(path, name)

        dialog.choose(self._parent, None, done)

    def _start_photo(self, path: Path, name: str) -> None:
        try:
            with path.open("rb") as handle:
                data = handle.read(PHOTO_LIMIT + 1)
        except OSError as error:
            self._toast(f"Não foi possível ler a foto: {error}")
            return
        if not data:
            self._toast("A foto está vazia.")
            return
        if len(data) > PHOTO_LIMIT:
            self._toast("A foto é grande demais (máximo 8 MB).")
            return

        safe = "".join(char for char in name if char.isalnum() or char in "-_ ").strip() or "foto"
        suffix = path.suffix.lower()
        if suffix not in PHOTO_SUFFIXES:
            suffix = ".png"
        filename = f"{safe[:40]}{suffix}"

        self._set_photo_busy(True)

        def worker() -> None:
            try:
                records = self._controller.themes_from_photo(data, filename)
            except WebError as error:
                GLib.idle_add(self._photo_failed, str(error))
            except Exception as error:  # pragma: no cover - last resort
                GLib.idle_add(
                    self._photo_failed,
                    f"Não foi possível gerar os temas: {error}",
                )
            else:
                GLib.idle_add(self._photo_ready, list(records))

        threading.Thread(target=worker, name="harness-theme-photo", daemon=True).start()

    def _set_photo_busy(self, busy: bool) -> None:
        if self._photo_spinner is not None:
            self._photo_spinner.set_visible(busy)
            if busy:
                self._photo_spinner.start()
            else:
                self._photo_spinner.stop()
        self._more_row.set_sensitive(not busy)
        self._reset_row.set_sensitive(not busy)
        if busy:
            self._more_row.set_subtitle("Lendo as cores da foto…")
            try:
                self._photo_row.set_subtitle("Lendo as cores da foto…")
            except Exception:
                pass

    def _photo_ready(self, records: list[dict[str, Any]]) -> bool:
        self._set_photo_busy(False)
        try:
            self._photo_row.set_subtitle("As cores da imagem viram quatro variações de tema.")
            self._more_row.set_subtitle("Pede ao agente quatro novas propostas.")
        except Exception:
            pass
        self._refresh_themes()
        if not records:
            self._toast("A foto não gerou temas.")
            return False
        self._toast(f"{len(records)} temas prontos. Escolha um para aplicar.")
        try:
            self._on_theme_options([dict(record) for record in records])
        except Exception:
            pass
        self._notify_changed()
        return False

    def _photo_failed(self, message: str) -> bool:
        self._set_photo_busy(False)
        try:
            self._photo_row.set_subtitle("As cores da imagem viram quatro variações de tema.")
            self._more_row.set_subtitle("Pede ao agente quatro novas propostas.")
        except Exception:
            pass
        self._toast(message or "Não foi possível gerar os temas.")
        return False
