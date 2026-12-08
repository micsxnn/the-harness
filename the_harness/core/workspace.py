"""Workspace sandbox: every file tool is confined to the selected folder."""

from __future__ import annotations

from pathlib import Path


class WorkspaceError(Exception):
    pass


class Workspace:
    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve()
        if not self.root.exists():
            self.root.mkdir(parents=True, exist_ok=True)
        if not self.root.is_dir():
            raise WorkspaceError(f"não é uma pasta: {self.root}")

    def resolve(self, value: str | None) -> Path:
        raw = (value or ".").strip() or "."
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = self.root / candidate
        try:
            resolved = candidate.resolve()
        except OSError as exc:
            raise WorkspaceError(f"caminho inválido: {raw} ({exc})") from exc
        if resolved != self.root and self.root not in resolved.parents:
            raise WorkspaceError(
                f"caminho fora do workspace: {raw}. O workspace é {self.root}"
            )
        return resolved

    def relative(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.root))
        except ValueError:
            return str(path)
