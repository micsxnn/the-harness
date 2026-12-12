"""Configuration store for The Harness.

The config lives in ~/.config/the-harness/config.json with mode 0600 because it
can hold API keys. Every write is atomic and re-applies the permissions.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from .core.agent import APPROVAL_MODES
from .paths import config_dir

CONFIG_FILE = "config.json"

PROVIDER_PRESETS: list[dict[str, Any]] = [
    {
        "id": "numes",
        "name": "Numes",
        "group": "cloud",
        "base_url": "https://api.numes.ai/api/v1",
        "models": ["deepseek/deepseek-v4.1-flash:free"],
        "api_key": "",
    },
    {
        "id": "openai",
        "name": "OpenAI",
        "group": "cloud",
        "base_url": "https://api.openai.com/v1",
        "models": [],
        "api_key": "",
    },
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "group": "cloud",
        "base_url": "https://api.deepseek.com/v1",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "api_key": "",
    },
    {
        "id": "google",
        "name": "Google Gemini",
        "group": "cloud",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "models": [],
        "api_key": "",
    },
    {
        "id": "openrouter",
        "name": "OpenRouter",
        "group": "cloud",
        "base_url": "https://openrouter.ai/api/v1",
        "models": [],
        "api_key": "",
    },
    {
        "id": "groq",
        "name": "Groq",
        "group": "cloud",
        "base_url": "https://api.groq.com/openai/v1",
        "models": [],
        "api_key": "",
    },
    {
        "id": "mistral",
        "name": "Mistral",
        "group": "cloud",
        "base_url": "https://api.mistral.ai/v1",
        "models": [],
        "api_key": "",
    },
    {
        "id": "xai",
        "name": "xAI (Grok)",
        "group": "cloud",
        "base_url": "https://api.x.ai/v1",
        "models": [],
        "api_key": "",
    },
    {
        "id": "together",
        "name": "Together AI",
        "group": "cloud",
        "base_url": "https://api.together.xyz/v1",
        "models": [],
        "api_key": "",
    },
    {
        "id": "cerebras",
        "name": "Cerebras",
        "group": "cloud",
        "base_url": "https://api.cerebras.ai/v1",
        "models": [],
        "api_key": "",
    },
    {
        "id": "fireworks",
        "name": "Fireworks AI",
        "group": "cloud",
        "base_url": "https://api.fireworks.ai/inference/v1",
        "models": [],
        "api_key": "",
    },
    {
        "id": "deepinfra",
        "name": "DeepInfra",
        "group": "cloud",
        "base_url": "https://api.deepinfra.com/v1/openai",
        "models": [],
        "api_key": "",
    },
    {
        "id": "perplexity",
        "name": "Perplexity",
        "group": "cloud",
        "base_url": "https://api.perplexity.ai",
        "models": [],
        "api_key": "",
    },
    {
        "id": "anthropic",
        "name": "Anthropic",
        "group": "cloud",
        "kind": "anthropic",
        "context_budget": 120_000,
        "base_url": "https://api.anthropic.com",
        "models": ["claude-sonnet-4-5", "claude-opus-4-1", "claude-haiku-4-5"],
        "api_key": "",
    },
    {
        "id": "ollama",
        "name": "Ollama (local)",
        "group": "local",
        "base_url": "http://localhost:11434/v1",
        "models": [],
        "api_key": "ollama",
    },
    {
        "id": "lmstudio",
        "name": "LM Studio (local)",
        "group": "local",
        "base_url": "http://localhost:1234/v1",
        "models": [],
        "api_key": "lm-studio",
    },
    {
        "id": "custom",
        "name": "Personalizado",
        "group": "custom",
        "base_url": "https://api.example.com/v1",
        "models": [],
        "api_key": "",
    },
]

DEFAULT_CONFIG: dict[str, Any] = {
    "version": 1,
    "providers": PROVIDER_PRESETS,
    "active_provider": "numes",
    "active_model": "deepseek/deepseek-v4.1-flash:free",
    "approval": "ask",
    "plan_mode": False,
    "theme": "system",
    "workspace": str(Path.home()),
    "max_steps": 24,
    "show_reasoning": False,
    "sidebar_visible": True,
    "workspace_panel_visible": True,
    "custom_theme": None,
    "last_session": None,
}


def _slug(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").upper()


def _atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


class Config:
    def __init__(self, data: dict[str, Any] | None = None, path: Path | None = None):
        self.path = path or (config_dir() / CONFIG_FILE)
        self.data = data if data is not None else self._defaults()

    # ------------------------------------------------------------------ loading
    def _defaults(self) -> dict[str, Any]:
        data = json.loads(json.dumps(DEFAULT_CONFIG))
        return data

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        target = path or (config_dir() / CONFIG_FILE)
        if not target.exists():
            cfg = cls(path=target)
            cfg.save()
            return cfg
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}
        cfg = cls(data={}, path=target)
        merged = cfg._defaults()
        merged.update(raw if isinstance(raw, dict) else {})
        # "readonly" was the old name for plan mode; keep those users in the same place.
        if merged.get("approval") == "readonly":
            merged["approval"] = "ask"
            merged["plan_mode"] = True
        # The Anthropic preset used to point at OpenRouter; it now speaks the native API.
        for entry in merged.get("providers", []):
            if (
                isinstance(entry, dict)
                and entry.get("id") == "anthropic"
                and "kind" not in entry
                and "openrouter.ai" in str(entry.get("base_url") or "")
            ):
                entry["kind"] = "anthropic"
                entry["base_url"] = "https://api.anthropic.com"
        if merged.get("approval") not in APPROVAL_MODES:
            merged["approval"] = "ask"
        merged["plan_mode"] = bool(merged.get("plan_mode"))
        # make sure every built-in provider exists, preserving user edits
        existing = {p.get("id") for p in merged.get("providers", []) if isinstance(p, dict)}
        for preset in PROVIDER_PRESETS:
            if preset["id"] not in existing:
                merged["providers"].append(json.loads(json.dumps(preset)))
        # quem já usava o app ganha o grupo (nuvem/local/personalizado) sem
        # perder a chave nem a URL que configurou
        groups = {preset["id"]: preset.get("group", "cloud") for preset in PROVIDER_PRESETS}
        for entry in merged.get("providers", []):
            if isinstance(entry, dict) and not entry.get("group"):
                entry["group"] = groups.get(str(entry.get("id")), "custom")
        cfg.data = merged
        return cfg

    # ------------------------------------------------------------------ saving
    def save(self) -> None:
        _atomic_write(self.path, json.dumps(self.data, indent=2, ensure_ascii=False) + "\n")

    # --------------------------------------------------------------- providers
    @property
    def providers(self) -> list[dict[str, Any]]:
        return self.data.setdefault("providers", [])

    def provider(self, provider_id: str | None = None) -> dict[str, Any] | None:
        target = provider_id or self.data.get("active_provider")
        for provider in self.providers:
            if provider.get("id") == target:
                return provider
        return None

    @property
    def active_provider(self) -> dict[str, Any] | None:
        return self.provider(self.data.get("active_provider"))

    @property
    def active_model(self) -> str:
        return self.data.get("active_model") or ""

    def set_active(self, provider_id: str, model: str) -> None:
        self.data["active_provider"] = provider_id
        self.data["active_model"] = model
        self.save()

    def update_provider(self, provider_id: str, **fields: Any) -> dict[str, Any] | None:
        provider = self.provider(provider_id)
        if provider is None:
            return None
        provider.update(fields)
        self.save()
        return provider

    def add_provider(self, provider: dict[str, Any]) -> dict[str, Any]:
        base = {"id": "", "name": "", "base_url": "", "api_key": "", "models": []}
        base.update(provider)
        if not base["id"]:
            base["id"] = "custom-" + str(len(self.providers) + 1)
        self.providers.append(base)
        self.save()
        return base

    def remove_provider(self, provider_id: str) -> None:
        self.data["providers"] = [p for p in self.providers if p.get("id") != provider_id]
        if self.data.get("active_provider") == provider_id:
            first = self.providers[0] if self.providers else None
            self.data["active_provider"] = first.get("id") if first else None
            self.data["active_model"] = (first.get("models") or [""])[0] if first else ""
        self.save()

    def add_model(self, provider_id: str, model: str) -> None:
        provider = self.provider(provider_id)
        if provider is None or not model:
            return
        models = provider.setdefault("models", [])
        if model not in models:
            models.append(model)
        self.save()

    def api_key_for(self, provider: dict[str, Any]) -> str:
        key = (provider.get("api_key") or "").strip()
        if key:
            return key
        env_name = f"{_slug(provider.get('id', ''))}_API_KEY"
        return os.environ.get(env_name, "") or os.environ.get("HARNESS_API_KEY", "")

    # ---------------------------------------------------------------- settings
    @property
    def workspace(self) -> Path:
        return Path(self.data.get("workspace") or Path.home()).expanduser().resolve()

    @workspace.setter
    def workspace(self, value: str | Path) -> None:
        self.data["workspace"] = str(Path(value).expanduser().resolve())
        self.save()

    @property
    def approval(self) -> str:
        return self.data.get("approval", "ask")

    @approval.setter
    def approval(self, value: str) -> None:
        self.data["approval"] = value
        self.save()

    @property
    def plan_mode(self) -> bool:
        return bool(self.data.get("plan_mode", False))

    @plan_mode.setter
    def plan_mode(self, value: bool) -> None:
        self.data["plan_mode"] = bool(value)
        self.save()

    @property
    def theme(self) -> str:
        return self.data.get("theme", "system")

    @theme.setter
    def theme(self, value: str) -> None:
        self.data["theme"] = value
        self.save()

    @property
    def max_steps(self) -> int:
        try:
            return max(1, min(100, int(self.data.get("max_steps", 24))))
        except (TypeError, ValueError):
            return 24
