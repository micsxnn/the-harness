"""Agent-made themes: validated colors, readable contrast and a small store.

The base palettes live here so the theme engine has no UI dependency and can be
tested (and used by the CLI) without a browser or a display.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

LIGHT = {
    "window": "#e9edf1",
    "chrome": "#f1f4f7",
    "sidebar": "#e1e6eb",
    "content": "#f4f6f8",
    "card": "#f4f6f8",
    "field": "#fafbfc",
    "code": "#0e1319",
    "hover": "rgba(16, 20, 24, 0.05)",
    "active": "rgba(16, 20, 24, 0.09)",
    "text": "#101418",
    "secondary": "#4e5862",
    "tertiary": "#5d6771",
    "border": "rgba(16, 20, 24, 0.15)",
    "border_strong": "rgba(16, 20, 24, 0.26)",
    "accent": "#1d4ed8",
    "accent_hover": "#1740b8",
    "accent_soft": "rgba(29, 78, 216, 0.09)",
    "accent_border": "rgba(29, 78, 216, 0.35)",
    "selection": "rgba(29, 78, 216, 0.18)",
    "danger": "#b42318",
    "danger_soft": "rgba(180, 35, 24, 0.10)",
    "success": "#147a4b",
    "warning": "#8a5a00",
    "warning_soft": "rgba(138, 90, 0, 0.10)",
    "warning_border": "rgba(138, 90, 0, 0.35)",
    "shadow": "rgba(16, 20, 24, 0.16)",
    "user_bubble": "#dce3ea",
    "user_text": "#101418",
}

DARK = {
    "window": "#0d1117",
    "chrome": "#121820",
    "sidebar": "#0f151c",
    "content": "#141b23",
    "card": "#141b23",
    "field": "#111820",
    "code": "#080c11",
    "hover": "rgba(232, 238, 245, 0.06)",
    "active": "rgba(232, 238, 245, 0.10)",
    "text": "#e8eef5",
    "secondary": "#a3afbc",
    "tertiary": "#8b98a6",
    "border": "rgba(232, 238, 245, 0.14)",
    "border_strong": "rgba(232, 238, 245, 0.26)",
    "accent": "#6ea8ff",
    "accent_hover": "#8bbaff",
    "accent_soft": "rgba(110, 168, 255, 0.12)",
    "accent_border": "rgba(110, 168, 255, 0.38)",
    "selection": "rgba(110, 168, 255, 0.24)",
    "danger": "#ff7b72",
    "danger_soft": "rgba(255, 123, 114, 0.14)",
    "success": "#5dd39e",
    "warning": "#e3b341",
    "warning_soft": "rgba(227, 179, 65, 0.10)",
    "warning_border": "rgba(227, 179, 65, 0.35)",
    "shadow": "rgba(0, 0, 0, 0.55)",
    "user_bubble": "#1a222c",
    "user_text": "#e8eef5",
}

COLOR_KEYS = (
    "window",
    "chrome",
    "sidebar",
    "content",
    "card",
    "field",
    "code",
    "text",
    "secondary",
    "accent",
    "user_bubble",
    "user_text",
)
# Keys the user (or the model) may set; everything else is derived.
THEME_KEYS = COLOR_KEYS + ("hover", "active", "border", "accent_hover", "danger")

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_RGB_RE = re.compile(
    r"^(?:rgb|rgba)\(\s*[0-9.]+%?(?:\s*,\s*[0-9.]+%?){2}(?:\s*,\s*[0-9.]+%?)?\s*\)$"
)
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")

COLORS_ORDER = (
    "window",
    "chrome",
    "sidebar",
    "content",
    "card",
    "field",
    "code",
    "hover",
    "active",
    "text",
    "secondary",
    "tertiary",
    "border",
    "border_strong",
    "accent",
    "accent_hover",
    "accent_soft",
    "accent_border",
    "selection",
    "danger",
    "danger_soft",
    "success",
    "warning",
    "warning_soft",
    "warning_border",
    "shadow",
    "user_bubble",
    "user_text",
)


class ThemeError(Exception):
    pass


def _valid_color(value: Any) -> str:
    text = str(value or "").strip()
    if not (_HEX_RE.match(text) or _RGB_RE.match(text)):
        raise ThemeError(f"cor inválida: {text!r}")
    return text


def _rgb(color: str) -> tuple[int, int, int, float]:
    text = color.strip()
    if text.startswith("#"):
        raw = text[1:]
        if len(raw) == 3:
            raw = "".join(char * 2 for char in raw)
        alpha = 1.0
        if len(raw) == 8:
            alpha = int(raw[6:8], 16) / 255
            raw = raw[:6]
        return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16), alpha
    numbers = re.findall(r"[0-9.]+", text)
    values = [float(number) for number in numbers[:4]]
    while len(values) < 4:
        values.append(1.0)
    return int(values[0]), int(values[1]), int(values[2]), min(1.0, max(0.0, values[3]))


def _hex(rgb: tuple[float, float, float, float]) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(part)))) for part in rgb[:3])


def _over_white(color: str) -> tuple[float, float, float, float]:
    red, green, blue, alpha = _rgb(color)
    return (
        red * alpha + 255 * (1 - alpha),
        green * alpha + 255 * (1 - alpha),
        blue * alpha + 255 * (1 - alpha),
        1.0,
    )


def relative_luminance(color: str) -> float:
    """WCAG relative luminance of a CSS color (alpha composited over white)."""
    red, green, blue, _alpha = _over_white(color)

    def channel(value: float) -> float:
        value = value / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def contrast_ratio(first: str, second: str) -> float:
    light, dark = sorted((relative_luminance(first), relative_luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _mix(first: str, second: str, amount: float) -> str:
    a, b = _rgb(first), _rgb(second)
    return _hex(tuple(a[index] + (b[index] - a[index]) * amount for index in range(4)))


def _readable(preferred: str, background: str) -> str:
    if contrast_ratio(preferred, background) >= 4.5:
        return preferred
    candidates = ("#111111", "#f5f5f7", "#ffffff")
    return max(candidates, key=lambda color: contrast_ratio(color, background))


def _valid_image(value: Any) -> str | None:
    if value in (None, ""):
        return None
    text = str(value).strip()
    if len(text) > 1000 or any(char in text for char in "\"'\n\r;)"):
        raise ThemeError("caminho de imagem inválido")
    if text.startswith(("http://", "https://", "file://")):
        return text
    path = Path(text).expanduser()
    if not path.is_absolute():
        raise ThemeError("a imagem de fundo precisa ser um caminho absoluto ou uma URL")
    return str(path)


def _valid_palette(value: Any) -> dict[str, str]:
    """The colours a photo handed to the theme (all optional)."""
    if not isinstance(value, dict):
        return {}
    palette: dict[str, str] = {}
    for key in ("dark", "light", "vivid", "average"):
        color = str(value.get(key) or "").strip()
        if re.match(r"^#[0-9a-fA-F]{6}$", color):
            palette[key] = color.lower()
    return palette


def _rgba(color: str, alpha: float) -> str:
    red, green, blue, _ = _rgb(color)
    return f"rgba({red}, {green}, {blue}, {alpha:.2f})"


def normalize_theme(spec: dict[str, Any] | None) -> dict[str, Any]:
    """Fill a short theme specification with derived, readable colors."""
    if not isinstance(spec, dict):
        raise ThemeError("o tema precisa ser um objeto")
    raw_name = str(spec.get("name") or "Tema personalizado").strip()
    if len(raw_name) > 60:
        raise ThemeError("nome do tema longo demais (máximo 60 caracteres)")
    name = raw_name or "Tema personalizado"
    description = str(spec.get("description") or "").strip()[:200]
    raw_colors = spec.get("colors") or {}
    if not isinstance(raw_colors, dict):
        raise ThemeError("colors precisa ser um objeto")

    colors: dict[str, str] = {}
    explicit = set(raw_colors)
    for key, value in raw_colors.items():
        if key not in THEME_KEYS:
            continue
        colors[key] = _valid_color(value)

    base = dict(DARK)
    content = colors.get("content")
    if content and relative_luminance(content) > 0.45:
        base = dict(LIGHT)
    # o que o tema escolheu (ou herdou da foto) sempre ganha dos padrões;
    # só o que ninguém definiu cai na paleta base.
    for key, value in base.items():
        if not colors.get(key):
            colors[key] = value

    # Derive a coherent surface scale from whatever the theme chose.
    content = colors["content"]
    text = colors["text"]
    colors["chrome"] = colors.get("chrome") or _mix(colors["window"], content, 0.35)
    colors["sidebar"] = colors.get("sidebar") or _mix(colors["window"], content, 0.45)
    colors["card"] = colors.get("card") or content
    colors["field"] = colors.get("field") or _mix(content, text, 0.05)
    colors["code"] = colors.get("code") or _mix(content, text, 0.035)
    dark_surface = relative_luminance(content) < 0.5
    colors["border"] = colors.get("border") or (
        "rgba(255, 255, 255, 0.12)" if dark_surface else "rgba(0, 0, 0, 0.12)"
    )
    colors["accent"] = colors.get("accent") or base["accent"]
    colors["accent_hover"] = colors.get("accent_hover") or (
        _mix(colors["accent"], "#ffffff", 0.16)
        if relative_luminance(colors["accent"]) < 0.5
        else _mix(colors["accent"], "#000000", 0.16)
    )
    colors["accent_soft"] = _rgba(colors["accent"], 0.14)
    colors["accent_border"] = _rgba(colors["accent"], 0.38)
    colors["selection"] = _rgba(colors["accent"], 0.12)
    colors["user_bubble"] = colors["user_bubble"] if "user_bubble" in explicit else colors["accent"]
    colors["user_text"] = (
        colors["user_text"] if "user_text" in explicit else _readable("#ffffff", colors["user_bubble"])
    )
    if contrast_ratio(colors["text"], content) < 4.5:
        colors["text"] = _readable(colors["text"], content)
    if contrast_ratio(colors["secondary"], content) < 2.2:
        colors["secondary"] = _mix(colors["text"], content, 0.45)

    dim = spec.get("background_dim", 0.25)
    try:
        dim = min(0.85, max(0.0, float(dim)))
    except (TypeError, ValueError) as exc:
        raise ThemeError("background_dim precisa ser um número entre 0 e 0.85") from exc

    record: dict[str, Any] = {
        "name": name,
        "description": description,
        "colors": {key: colors[key] for key in COLORS_ORDER if key in colors},
        "background_image": _valid_image(spec.get("background_image")),
        "background_dim": dim,
    }
    palette = _valid_palette(spec.get("palette"))
    if palette:
        record["palette"] = palette
    origin = str(spec.get("photo_origin") or "").strip()[:40]
    if origin:
        record["photo_origin"] = origin
    return record


def to_palette(spec: dict[str, Any] | None, dark: bool = True) -> dict[str, str]:
    """Full CSS palette for the current color scheme plus the custom overrides."""
    palette = dict(DARK if dark else LIGHT)
    if not spec:
        return palette
    colors = spec.get("colors") or {}
    palette.update({key: value for key, value in colors.items() if key in COLORS_ORDER})
    palette["user_text"] = _readable(palette.get("user_text") or "#ffffff", palette["user_bubble"])
    palette["background_image"] = str(spec.get("background_image") or "")
    palette["background_dim"] = str(spec.get("background_dim") or 0)
    return palette


def _slug(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
    return slug[:50] or "tema"


class ThemeStore:
    """Themes the agent created, stored as plain JSON next to the config."""

    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def _path(self, theme_id: str) -> Path:
        theme_id = str(theme_id or "")
        if not _ID_RE.match(theme_id):
            raise ThemeError("id de tema inválido")
        return self.directory / f"{theme_id}.json"

    def save(self, spec: dict[str, Any]) -> dict[str, Any]:
        theme = normalize_theme(spec)
        self.directory.mkdir(parents=True, exist_ok=True)
        explicit = str(spec.get("id") or "").strip()
        base = explicit if _ID_RE.match(explicit) else _slug(str(spec.get("id") or theme["name"]))
        theme_id = base
        suffix = 2
        # um tema da foto se sobrepõe ao anterior da mesma foto, em vez de criar
        # "meia-noite-2", "meia-noite-3"... a cada pedido
        while (self.directory / f"{theme_id}.json").exists() and not explicit:
            theme_id = f"{base}-{suffix}"
            suffix += 1
        record = {**theme, "id": theme_id}
        self._path(theme_id).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return record

    def load(self, theme_id: str) -> dict[str, Any] | None:
        path = self._path(theme_id)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        try:
            record = normalize_theme(data)
        except ThemeError:
            return None
        record["id"] = theme_id
        return record

    def list(self) -> list[dict[str, Any]]:
        if not self.directory.is_dir():
            return []
        records: list[dict[str, Any]] = []
        for path in sorted(self.directory.glob("*.json")):
            record = self.load(path.stem)
            if record is not None:
                records.append(record)
        return records

    def delete(self, theme_id: str) -> bool:
        path = self._path(theme_id)
        if not path.is_file():
            return False
        path.unlink()
        return True
