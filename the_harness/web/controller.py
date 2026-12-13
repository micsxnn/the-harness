"""Headless controller shared by the web interface and its tests.

This module is the only bridge between the browser and the runtime: sessions,
provider selection, agent runs, approvals,
workspace browsing and themes all live here.
"""

from __future__ import annotations

import copy
import json
import queue
import re
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

from ..config import Config
from ..core.agent import APPROVAL_MODES, Agent, ApprovalGate
from ..core.context import context_budget_for
from ..core.plan import plan_from_messages
from ..core.preview import PreviewError, SelectionState, parse_selection, resolve_target
from ..core.provider import ProviderError, make_provider
from ..core.sessions import SessionStore, make_title
from ..core.theme import ThemeError, ThemeStore
from ..core.theme_photo import PhotoError, build_themes, extract_palette, read_image
from ..core.tools import Tools
from ..core.workspace import Workspace, WorkspaceError
from ..paths import data_dir, themes_dir
from ..version import APP_NAME, APP_VERSION


PHOTO_LIMIT = 8_000_000
PHOTO_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}


def photos_dir() -> Path:
    """Where uploaded wallpapers live (outside the config, next to the data)."""
    path = data_dir() / "theme-photos"
    path.mkdir(parents=True, exist_ok=True)
    return path


class WebError(Exception):
    """An error the HTTP layer can show to the user without a traceback."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class EventBus:
    """Fan-out for SSE clients, with a small replay buffer for reconnects."""

    def __init__(self, history: int = 400) -> None:
        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue[dict[str, Any]]] = set()
        self._history: deque[dict[str, Any]] = deque(maxlen=history)
        self._sequence = 0

    def publish(self, event: dict[str, Any]) -> dict[str, Any]:
        payload = dict(event)
        with self._lock:
            self._sequence += 1
            payload["seq"] = self._sequence
            self._history.append(payload)
            subscribers = list(self._subscribers)
        for channel in subscribers:
            try:
                channel.put_nowait(payload)
            except queue.Full:
                pass
        return payload

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        channel: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1200)
        with self._lock:
            self._subscribers.add(channel)
        return channel

    def unsubscribe(self, channel: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers.discard(channel)

    def current(self) -> int:
        with self._lock:
            return self._sequence

    def since(self, sequence: int) -> list[dict[str, Any]]:
        with self._lock:
            return [item for item in self._history if int(item.get("seq") or 0) > sequence]


def _slug(value: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return clean[:48] or "provedor"


def _atomic_copy(value: Any) -> Any:
    """A JSON-safe snapshot; sessions only contain JSON by design."""
    return json.loads(json.dumps(value, ensure_ascii=False))


class WebController:
    def __init__(
        self,
        config: Config | None = None,
        store: SessionStore | None = None,
        theme_store: ThemeStore | None = None,
        agent_factory: Callable[..., Any] = Agent,
        provider_factory: Callable[..., Any] = make_provider,
    ) -> None:
        self.config = config or Config.load()
        self.store = store or SessionStore()
        self.theme_store = theme_store or ThemeStore(themes_dir())
        self.agent_factory = agent_factory
        self.provider_factory = provider_factory
        self.bus = EventBus()
        self.selection = SelectionState()
        self._lock = threading.RLock()
        self._session: dict[str, Any] | None = None
        self._running = False
        self._cancel = threading.Event()
        self._gate = ApprovalGate()
        self._thread: threading.Thread | None = None
        self._allowlists: dict[str, set[str]] = {}
        self._last_usage: dict[str, Any] = {}
        self._context_budget = context_budget_for(self.config.active_provider)
        self._preview: dict[str, Any] | None = None
        self._panel_visible = bool(self.config.data.get("workspace_panel_visible", True))
        self._theme_options: list[dict[str, Any]] = []
        self._restore_session()

    # ------------------------------------------------------------- snapshots
    def _restore_session(self) -> None:
        session = None
        last = self.config.data.get("last_session")
        if last:
            session = self.store.load(str(last))
        if session is None:
            session = self.store.last()
        if session is None:
            session = self._create_session()
        else:
            self._session = session
            self._sync_model_from_session()
            self.config.data["last_session"] = session["id"]
            self.config.save()

    def _create_session(self) -> dict[str, Any]:
        provider = self.config.active_provider
        session = self.store.create(
            workspace=str(self.config.workspace),
            provider_id=str(provider.get("id") or "") if provider else "",
            provider_name=str(provider.get("name") or "") if provider else "",
            model=self.config.active_model,
        )
        self._session = session
        self.config.data["last_session"] = session["id"]
        self.config.save()
        return session

    def _public_provider(self, provider: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(provider.get("id") or ""),
            "name": str(provider.get("name") or provider.get("id") or ""),
            "kind": str(provider.get("kind") or "openai"),
            "base_url": str(provider.get("base_url") or ""),
            "models": [str(model) for model in provider.get("models") or []],
            "has_key": bool(self.config.api_key_for(provider)),
            "context_budget": context_budget_for(provider),
        }

    def _config_snapshot(self) -> dict[str, Any]:
        custom_id = str(self.config.data.get("custom_theme") or "")
        record = self.theme_store.load(custom_id) if custom_id else None
        return {
            "approval": self.config.approval,
            "plan_mode": self.config.plan_mode,
            "max_steps": self.config.max_steps,
            "show_reasoning": bool(self.config.data.get("show_reasoning", False)),
            "workspace": str(self.workspace_root()),
            "workspace_name": Path(self.workspace_root()).name or str(self.workspace_root()),
            "theme": self.config.theme,
            "custom_theme": custom_id,
            "custom_theme_record": record,
            "panel_visible": self._panel_visible,
            "context_budget": self._context_budget,
            "last_usage": self._last_usage,
        }

    def state(self) -> dict[str, Any]:
        with self._lock:
            session = _atomic_copy(self._session) if self._session else None
            running = self._running
            preview = _atomic_copy(self._preview)
            options = _atomic_copy(self._theme_options)
        return {
            "app": {"name": APP_NAME, "version": APP_VERSION},
            "seq": self.bus.current(),
            "config": self._config_snapshot(),
            "providers": [self._public_provider(p) for p in self.config.providers],
            "active_provider": self.config.data.get("active_provider"),
            "active_model": self.config.active_model,
            "sessions": self.store.list(),
            "session": session,
            "running": running,
            "preview": preview,
            "themes": self.theme_store.list(),
            "theme_options": options,
            "selection": list(self.selection.elements),
            "selection_text": self.selection.text(),
        }

    def session_payload(self) -> dict[str, Any]:
        with self._lock:
            return _atomic_copy(self._session) if self._session else {}

    # ------------------------------------------------------------- settings
    def update_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise WebError("configuração inválida")
        changed = False
        if "approval" in payload:
            approval = str(payload.get("approval") or "")
            if approval not in APPROVAL_MODES:
                raise WebError("nível de acesso inválido")
            self.config.data["approval"] = approval
            changed = True
        if "plan_mode" in payload:
            self.config.data["plan_mode"] = bool(payload.get("plan_mode"))
            changed = True
        if "show_reasoning" in payload:
            self.config.data["show_reasoning"] = bool(payload.get("show_reasoning"))
            changed = True
        if "max_steps" in payload:
            try:
                self.config.data["max_steps"] = max(1, min(100, int(payload.get("max_steps"))))
            except (TypeError, ValueError) as exc:
                raise WebError("limite de passos inválido") from exc
            changed = True
        if "workspace" in payload:
            root = Path(str(payload.get("workspace") or "")).expanduser().resolve()
            if not root.is_dir():
                raise WebError(f"pasta inexistente: {root}")
            self.config.workspace = root
            if self._session is not None:
                self._session["workspace"] = str(root)
                self.store.save(self._session)
            changed = True
        if "panel_visible" in payload:
            self._panel_visible = bool(payload.get("panel_visible"))
            self.config.data["workspace_panel_visible"] = self._panel_visible
            changed = True
        if "custom_theme" in payload:
            custom_theme = str(payload.get("custom_theme") or "").strip()
            if custom_theme:
                record = self.theme_store.load(custom_theme)
                if record is None:
                    raise WebError("tema não encontrado", 404)
                self.config.data["custom_theme"] = record["id"]
            else:
                self.config.data["custom_theme"] = ""
            changed = True
        if "provider" in payload or "model" in payload:
            provider_id = str(payload.get("provider") or self.config.data.get("active_provider") or "")
            provider = self.config.provider(provider_id)
            if provider is None:
                raise WebError("provedor não encontrado")
            model = str(payload.get("model") or self.config.active_model or "").strip()
            if not model or len(model) > 200:
                raise WebError("modelo inválido")
            self.config.set_active(provider_id, model)
            if self._session is not None:
                self._session["provider"] = provider_id
                self._session["provider_name"] = provider.get("name") or ""
                self._session["model"] = model
                self.store.save(self._session)
            changed = True
        if changed:
            self.config.save()
            self.bus.publish({"type": "config_changed", "config": self._config_snapshot()})
        return self.state()

    def save_provider(self, provider_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        provider = self.config.provider(provider_id)
        if provider is None:
            raise WebError("provedor não encontrado", 404)
        if not isinstance(payload, dict):
            raise WebError("provedor inválido")
        if "name" in payload:
            name = str(payload.get("name") or "").strip()[:80]
            if not name:
                raise WebError("o provedor precisa de um nome")
            provider["name"] = name
        if "base_url" in payload:
            base_url = str(payload.get("base_url") or "").strip().rstrip("/")
            if base_url and not re.match(r"^https?://", base_url):
                raise WebError("a base URL precisa começar com http:// ou https://")
            provider["base_url"] = base_url
        if "kind" in payload:
            kind = str(payload.get("kind") or "openai")
            if kind not in {"openai", "anthropic"}:
                raise WebError("tipo de API inválido")
            provider["kind"] = kind
        if "models" in payload:
            models = payload.get("models")
            if not isinstance(models, list):
                raise WebError("models precisa ser uma lista")
            provider["models"] = [str(model).strip()[:200] for model in models if str(model).strip()]
        if "context_budget" in payload:
            raw = payload.get("context_budget")
            if raw in (None, ""):
                provider.pop("context_budget", None)
            else:
                try:
                    provider["context_budget"] = max(1_000, min(2_000_000, int(raw)))
                except (TypeError, ValueError) as exc:
                    raise WebError("orçamento de contexto inválido") from exc
        if "api_key" in payload:
            key = str(payload.get("api_key") or "").strip()
            if key:
                provider["api_key"] = key
        elif payload.get("clear_key"):
            provider["api_key"] = ""
        self.config.save()
        self.bus.publish({"type": "config_changed", "config": self._config_snapshot()})
        return self._public_provider(provider)

    def add_provider(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = str((payload or {}).get("name") or "").strip() or "Personalizado"
        base_url = str((payload or {}).get("base_url") or "").strip().rstrip("/")
        if not re.match(r"^https?://", base_url):
            raise WebError("informe uma base URL http(s)")
        base = _slug(name)
        ids = {str(provider.get("id") or "") for provider in self.config.providers}
        provider_id = base
        suffix = 2
        while provider_id in ids:
            provider_id = f"{base}-{suffix}"
            suffix += 1
        provider = self.config.add_provider(
            {
                "id": provider_id,
                "name": name,
                "base_url": base_url,
                "kind": "openai",
                "models": [],
                "api_key": "",
            }
        )
        self.bus.publish({"type": "config_changed", "config": self._config_snapshot()})
        return self._public_provider(provider)

    def remove_provider(self, provider_id: str) -> dict[str, Any]:
        if len(self.config.providers) <= 1:
            raise WebError("não é possível remover o último provedor")
        self.config.remove_provider(provider_id)
        self.bus.publish({"type": "config_changed", "config": self._config_snapshot()})
        return self.state()

    def fetch_models(self, provider_id: str) -> list[str]:
        provider = self.config.provider(provider_id)
        if provider is None:
            raise WebError("provedor não encontrado", 404)
        client = self.provider_factory(provider, self.config.active_model or "", self.config.api_key_for(provider))
        try:
            models = client.list_models()
        except ProviderError as exc:
            raise WebError(str(exc), 502) from exc
        provider["models"] = models
        self.config.save()
        self.bus.publish({"type": "config_changed", "config": self._config_snapshot()})
        return models

    # -------------------------------------------------------------- sessions
    def _assert_idle(self) -> None:
        if self._running:
            raise WebError("pare a execução atual antes de trocar de sessão", 409)

    def new_session(self) -> dict[str, Any]:
        self._assert_idle()
        with self._lock:
            session = self._create_session()
        self.bus.publish({"type": "session_opened", "session_id": session["id"]})
        return self.state()

    def open_session(self, session_id: str) -> dict[str, Any]:
        self._assert_idle()
        session = self.store.load(session_id)
        if session is None:
            raise WebError("sessão não encontrada", 404)
        with self._lock:
            self._session = session
            self._sync_model_from_session()
            self.config.data["last_session"] = session["id"]
            self.config.save()
            self._preview = None
        self.bus.publish({"type": "session_opened", "session_id": session["id"]})
        return self.state()

    def rename_session(self, session_id: str, title: str) -> dict[str, Any]:
        updated = self.store.rename(session_id, str(title or "").strip())
        if updated is None:
            raise WebError("sessão não encontrada", 404)
        if self._session and self._session.get("id") == session_id:
            self._session["title"] = updated["title"]
        self.bus.publish({"type": "sessions_changed", "sessions": self.store.list()})
        return {"id": session_id, "title": updated["title"]}

    def delete_session(self, session_id: str) -> dict[str, Any]:
        self._assert_idle()
        self.store.delete(session_id)
        if self._session and self._session.get("id") == session_id:
            with self._lock:
                self._session = self.store.last() or self._create_session()
                self._sync_model_from_session()
                self.config.data["last_session"] = self._session["id"]
                self.config.save()
                self._preview = None
        self.bus.publish({"type": "sessions_changed", "sessions": self.store.list()})
        return self.state()

    def _sync_model_from_session(self) -> None:
        if not self._session:
            return
        provider = self.config.provider(self._session.get("provider"))
        if provider is not None:
            self.config.data["active_provider"] = provider.get("id")
            self.config.data["active_model"] = self._session.get("model") or self.config.active_model
            self._context_budget = context_budget_for(provider)
            self.config.save()

    # ------------------------------------------------------------------- run
    def _provider_ready(self) -> dict[str, Any]:
        provider = self.config.active_provider
        if provider is None or not provider.get("base_url") or not self.config.active_model:
            raise WebError("Configure um provedor e um modelo para começar.")
        key = self.config.api_key_for(provider)
        base = str(provider.get("base_url") or "")
        if not key and "localhost" not in base and "127.0.0.1" not in base:
            raise WebError("Adicione a API key do provedor.")
        return provider

    def send(self, text: str) -> dict[str, Any]:
        text = str(text or "").strip()
        if not text:
            raise WebError("escreva uma mensagem")
        if self._running:
            raise WebError("o agente já está executando", 409)
        provider = self._provider_ready()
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
        workspace = Workspace(self.workspace_root(), confined=self.config.approval != "full")
        session["workspace"] = str(workspace.root)
        self.store.save(session)

        self._context_budget = context_budget_for(provider)
        self._last_usage = {}
        self._running = True
        self._cancel = threading.Event()
        self._gate = ApprovalGate()
        allowlist = self._allowlists.setdefault(str(session["id"]), set())
        tools = Tools(
            workspace,
            theme_store=self.theme_store,
            on_event=self._agent_emit,
            selection=self.selection,
        )
        agent = self.agent_factory(
            self.provider_factory(provider, self.config.active_model, self.config.api_key_for(provider)),
            tools,
            emit=self._agent_emit,
            cancel=self._cancel,
            approval_mode=self.config.approval,
            gate=self._gate,
            allowlist=allowlist,
            max_steps=self.config.max_steps,
            context_budget=self._context_budget,
            plan_mode=self.config.plan_mode,
        )
        self.bus.publish({"type": "user_message", "text": text, "timestamp": timestamp})
        self.bus.publish({"type": "sessions_changed", "sessions": self.store.list()})
        self.bus.publish({"type": "run_state", "running": True})
        self._thread = threading.Thread(target=self._run_agent, args=(agent, session), name="harness-web-agent", daemon=True)
        self._thread.start()
        return {"ok": True}

    def _run_agent(self, agent: Any, session: dict[str, Any]) -> None:
        try:
            agent.run(session["messages"])
        except Exception as exc:  # the agent already emits its own failures; this is a last resort
            self.bus.publish({"type": "error", "message": f"erro inesperado: {exc}"})
            self.bus.publish({"type": "run_done", "reason": "error"})
            with self._lock:
                self._running = False
                self.store.save(session)
            self.bus.publish({"type": "run_state", "running": False})

    def stop(self) -> dict[str, Any]:
        if not self._running:
            return {"ok": True}
        self._cancel.set()
        self._gate.deny_all()
        self.bus.publish({"type": "toast", "message": "Parando…"})
        return {"ok": True}

    def resolve_approval(self, call_id: str, decision: str) -> dict[str, Any]:
        if decision not in {"allow", "always", "deny"}:
            raise WebError("decisão inválida")
        self._gate.resolve(str(call_id or ""), decision)
        return {"ok": True}

    def _agent_emit(self, event: dict[str, Any]) -> None:
        payload = dict(event)
        kind = payload.get("type")
        with self._lock:
            if kind == "assistant_done" or kind == "tool_end":
                if self._session is not None:
                    self.store.save(self._session)
            elif kind == "usage":
                usage = payload.get("usage") or {}
                used = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
                if used:
                    self._last_usage = usage
            elif kind == "preview_open":
                self._panel_visible = True
                self.config.data["workspace_panel_visible"] = True
                try:
                    self._preview = self._preview_from_target(payload.get("target") or {})
                except WebError:
                    self._preview = None
                self.config.save()
            elif kind == "browser_open":
                self._panel_visible = True
                self.config.data["workspace_panel_visible"] = True
                url = str(payload.get("url") or "")
                self._preview = {"kind": "url", "url": url, "name": url.split("/")[2] if "//" in url else url}
                self.config.save()
            elif kind == "theme_options":
                self._theme_options = [dict(theme) for theme in payload.get("themes") or []]
            elif kind == "theme_apply":
                theme = payload.get("theme") or {}
                if theme.get("id"):
                    self.config.data["custom_theme"] = str(theme["id"])
                    self.config.save()
            elif kind == "run_done":
                self._running = False
                if self._session is not None:
                    self.store.save(self._session)
        self.bus.publish(payload)
        if kind == "run_done":
            self.bus.publish({"type": "run_state", "running": False})
            self.bus.publish({"type": "sessions_changed", "sessions": self.store.list()})
        elif kind == "tool_end" and payload.get("name") == "todo":
            self.bus.publish({"type": "plan_changed", "plan": plan_from_messages(self._session.get("messages") or [])})

    # ------------------------------------------------------------- workspace
    def workspace_root(self) -> str:
        if self._session and self._session.get("workspace"):
            return str(self._session["workspace"])
        return str(self.config.workspace)

    def _safe_path(self, relative: str | None) -> Path:
        root = Path(self.workspace_root()).expanduser().resolve()
        raw = str(relative or "").strip() or "."
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = root / candidate
        try:
            resolved = candidate.resolve()
        except OSError as exc:
            raise WebError(f"caminho inválido: {raw}") from exc
        if resolved != root and root not in resolved.parents:
            raise WebError("caminho fora do workspace")
        return resolved

    def relative_path(self, path: Path | str) -> str:
        try:
            return str(Path(path).resolve().relative_to(Path(self.workspace_root()).resolve()))
        except ValueError:
            return ""

    def list_dir(self, relative: str = "") -> dict[str, Any]:
        target = self._safe_path(relative)
        if not target.is_dir():
            raise WebError("a pasta não existe", 404)
        skip = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv"}
        entries = []
        try:
            for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
                if item.name in skip:
                    continue
                try:
                    stat = item.stat()
                except OSError:
                    continue
                entries.append(
                    {
                        "name": item.name,
                        "path": self.relative_path(item),
                        "type": "dir" if item.is_dir() else "file",
                        "size": stat.st_size,
                        "hidden": item.name.startswith("."),
                    }
                )
                if len(entries) >= 600:
                    break
        except OSError as exc:
            raise WebError(f"não foi possível listar: {exc}") from exc
        return {"path": self.relative_path(target), "name": target.name or str(target), "entries": entries}

    def read_file(self, relative: str, limit: int = 600_000) -> dict[str, Any]:
        target = self._safe_path(relative)
        if not target.is_file():
            raise WebError("arquivo não encontrado", 404)
        data = target.read_bytes()
        truncated = len(data) > limit
        data = data[:limit]
        if b"\x00" in data[:4096]:
            raise WebError("arquivo binário", 415)
        text = data.decode("utf-8", "replace")
        return {
            "path": self.relative_path(target),
            "name": target.name,
            "content": text,
            "truncated": truncated,
            "size": target.stat().st_size,
            "extension": target.suffix.lower(),
        }

    def _preview_from_target(self, target: dict[str, Any]) -> dict[str, Any]:
        kind = str(target.get("kind") or "")
        if kind == "url":
            url = str(target.get("url") or "")
            if not re.match(r"^https?://", url):
                raise WebError("URL de preview inválida")
            return {"kind": "url", "url": url, "name": str(target.get("name") or url)}
        raw = str(target.get("path") or target.get("url") or "")
        resolved = resolve_target(self.workspace_root(), raw)
        return self.preview_payload(resolved)

    def preview_payload(self, target: dict[str, Any]) -> dict[str, Any]:
        if target.get("kind") == "url":
            return {"kind": "url", "url": str(target.get("url") or ""), "name": str(target.get("name") or "")}
        path = Path(str(target.get("path") or ""))
        rel = self.relative_path(path)
        if not rel:
            raise WebError("o preview só abre arquivos dentro do workspace")
        suffix = path.suffix.lower()
        html = suffix in {".html", ".htm", ".xhtml", ".svg"}
        return {
            "kind": "html" if html else "file",
            "path": rel,
            "name": path.name,
            "url": f"/preview/{rel}" if html else f"/workspace/{rel}",
        }

    def open_preview(self, target: str) -> dict[str, Any]:
        try:
            resolved = resolve_target(self.workspace_root(), target)
        except PreviewError as exc:
            raise WebError(str(exc)) from exc
        preview = self.preview_payload(resolved)
        with self._lock:
            self._preview = preview
            self._panel_visible = True
            self.config.data["workspace_panel_visible"] = True
            self.config.save()
        self.bus.publish({"type": "preview_open", "target": preview})
        return preview

    def clear_preview(self) -> dict[str, Any]:
        with self._lock:
            self._preview = None
        self.bus.publish({"type": "preview_cleared"})
        return {"ok": True}

    def set_selection(self, elements: Any) -> dict[str, Any]:
        try:
            text = self.selection.update(elements)
        except PreviewError as exc:
            raise WebError(str(exc)) from exc
        return {"elements": list(self.selection.elements), "text": text}

    def clear_selection(self) -> dict[str, Any]:
        self.selection.update([])
        return {"elements": [], "text": ""}

    def browse_dirs(self, path: str | None = None) -> dict[str, Any]:
        base = Path(path or Path.home()).expanduser().resolve()
        if not base.is_dir():
            base = base.parent
        entries = []
        try:
            for item in sorted(base.iterdir(), key=lambda p: p.name.lower()):
                if item.name.startswith("."):
                    continue
                try:
                    if item.is_dir():
                        entries.append({"name": item.name, "path": str(item)})
                except OSError:
                    continue
                if len(entries) >= 400:
                    break
        except OSError as exc:
            raise WebError(f"não foi possível abrir a pasta: {exc}") from exc
        return {"path": str(base), "parent": str(base.parent) if base.parent != base else None, "entries": entries}

    # ----------------------------------------------------------------- themes
    def apply_theme(self, theme_id: str) -> dict[str, Any]:
        record = self.theme_store.load(theme_id)
        if record is None:
            raise WebError("tema não encontrado", 404)
        self.config.data["custom_theme"] = record["id"]
        self.config.save()
        self.bus.publish({"type": "theme_apply", "theme": record})
        return record

    def theme_options(self) -> list[dict[str, Any]]:
        return self.theme_store.list()

    def themes_from_photo(self, data: bytes, filename: str, count: int = 4, dim: float = 0.55) -> list[dict[str, Any]]:
        """Turn an uploaded picture into Apple-style themes and offer them.

        The photo stays in ``theme-photos/`` under the app's data directory, so
        the wallpaper keeps working after the browser closes.
        """
        if not data:
            raise WebError("nenhuma imagem recebida")
        if len(data) > PHOTO_LIMIT:
            raise WebError("a foto é grande demais (máximo 8 MB)", 413)
        try:
            palette = extract_palette(data)
        except PhotoError as exc:
            raise WebError(str(exc)) from exc
        suffix = Path(filename or "foto.png").suffix.lower()
        if suffix not in PHOTO_SUFFIXES:
            suffix = ".png"
        stem = re.sub(r"[^a-zA-Z0-9._-]+", "-", Path(filename or "foto").stem)[:40] or "foto"
        photo_dir = photos_dir()
        target = photo_dir / f"{stem}-{int(time.time())}{suffix}"
        try:
            target.write_bytes(data)
        except OSError as exc:
            raise WebError(f"não foi possível guardar a foto: {exc}", 500) from exc
        themes = build_themes(palette, photo=str(target), count=count, background_dim=dim)
        records = [
            self.theme_store.save({**item, "palette": palette.as_dict(), "photo_origin": "upload"})
            for item in themes
        ]
        self._theme_options = [dict(record) for record in records]
        self.bus.publish({"type": "theme_options", "themes": records, "palette": palette.as_dict()})
        return records
