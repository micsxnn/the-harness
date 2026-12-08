"""Persistent chat sessions stored as one JSON file each."""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from ..paths import sessions_dir

ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def make_title(text: str, limit: int = 56) -> str:
    clean = " ".join((text or "").split())
    if not clean:
        return "Nova sessão"
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


class SessionStore:
    def __init__(self, directory: Path | None = None):
        self.directory = directory or sessions_dir()
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, session_id: str) -> Path:
        if not ID_RE.match(session_id or ""):
            raise ValueError("id de sessão inválido")
        return self.directory / f"{session_id}.json"

    def create(
        self,
        workspace: str,
        provider_id: str,
        provider_name: str,
        model: str,
        title: str | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        session = {
            "id": time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6],
            "title": title or "Nova sessão",
            "created": now,
            "updated": now,
            "workspace": str(workspace),
            "provider": provider_id,
            "provider_name": provider_name,
            "model": model,
            "messages": [],
        }
        self.save(session)
        return session

    def load(self, session_id: str) -> dict[str, Any] | None:
        path = self._path(session_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict) or not isinstance(data.get("messages"), list):
            return None
        return data

    def save(self, session: dict[str, Any]) -> None:
        session["updated"] = time.time()
        path = self._path(str(session.get("id", "")))
        self._atomic_write(path, json.dumps(session, ensure_ascii=False) + "\n")

    @staticmethod
    def _atomic_write(path: Path, payload: str) -> None:
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".session-", text=True)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    def list(self) -> list[dict[str, Any]]:
        items = []
        for path in self.directory.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(data, dict) or not data.get("id"):
                continue
            messages = data.get("messages") or []
            items.append(
                {
                    "id": data["id"],
                    "title": data.get("title") or "Nova sessão",
                    "updated": float(data.get("updated") or 0),
                    "created": float(data.get("created") or 0),
                    "workspace": data.get("workspace") or "",
                    "model": data.get("model") or "",
                    "provider_name": data.get("provider_name") or "",
                    "message_count": len(messages),
                }
            )
        items.sort(key=lambda item: item["updated"], reverse=True)
        return items

    def delete(self, session_id: str) -> None:
        try:
            self._path(session_id).unlink()
        except FileNotFoundError:
            pass

    def rename(self, session_id: str, title: str) -> dict[str, Any] | None:
        session = self.load(session_id)
        if session is None:
            return None
        session["title"] = make_title(title) if len(title) > 56 else title.strip() or "Nova sessão"
        self.save(session)
        return session

    def last(self) -> dict[str, Any] | None:
        items = self.list()
        return self.load(items[0]["id"]) if items else None
