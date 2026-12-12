"""Paths and resource lookup that work both in development and in a PyInstaller bundle."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_SLUG = "the-harness"


def _xdg(env: str, fallback: str) -> Path:
    base = os.environ.get(env)
    if base:
        return Path(base).expanduser()
    return Path(fallback).expanduser()


def config_dir() -> Path:
    path = _xdg("XDG_CONFIG_HOME", "~/.config") / APP_SLUG
    path.mkdir(parents=True, exist_ok=True)
    return path


def data_dir() -> Path:
    path = _xdg("XDG_DATA_HOME", "~/.local/share") / APP_SLUG
    path.mkdir(parents=True, exist_ok=True)
    return path


def sessions_dir() -> Path:
    path = data_dir() / "sessions"
    path.mkdir(parents=True, exist_ok=True)
    return path


def themes_dir() -> Path:
    path = config_dir() / "themes"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_path(*parts: str) -> Path:
    """Resolve a file inside the bundled resources directory."""
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "the_harness" / "resources")
        candidates.append(Path(meipass) / "resources")
    candidates.append(Path(__file__).resolve().parent / "resources")
    for base in candidates:
        candidate = base.joinpath(*parts)
        if candidate.exists():
            return candidate
    return candidates[-1].joinpath(*parts)
