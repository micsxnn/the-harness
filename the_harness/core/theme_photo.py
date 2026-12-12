"""Themes built from a photo.

The agent, or the user, picks a picture — a landscape, a film still, a
wallpaper — and the app derives a theme from it: the surfaces take the shadow
tones of the image, the accent takes the colour that stands out, and the photo
behind the interface is the one that set the mood.

Everything here is standard library: a small PNG decoder (all five filters,
8-bit RGB/RGBA/grey/palette), a quantiser that finds the dominant colours and
the blueprints that turn them into themes that read well. JPEG files are not
decoded — for those the image still works as wallpaper, but the colours have to
come from the preset palette, and the docstring of :func:`read_image` says so.
"""

from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

__all__ = [
    "PhotoError",
    "Palette",
    "build_themes",
    "decode_image",
    "extract_palette",
    "preset_blueprints",
    "read_image",
]


class PhotoError(Exception):
    """Raised when an image cannot be read or decoded."""


# 12 MB: enough for a 4K screenshot, small enough to stay polite with memory.
DEFAULT_LIMIT = 12_000_000

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_HEX_RE = re.compile(r"^#[0-9a-f]{6}$")


# --------------------------------------------------------------------- decoding
def decode_image(data: bytes) -> tuple[int, int, list[tuple[int, int, int]]]:
    """Decode a PNG into ``(width, height, pixels)``.

    Supports every PNG bit depth of 8 bits, colour types 0 (grey), 2 (RGB),
    3 (palette) and 6 (RGBA), and the five scanline filters. Other formats raise
    :class:`PhotoError`.
    """
    if not data.startswith(_PNG_MAGIC):
        raise PhotoError("só é possível ler cores de imagens PNG")
    position = len(_PNG_MAGIC)
    header: tuple[int, int, int, int, int, int, int] | None = None
    palette: list[tuple[int, int, int]] = []
    compressed = bytearray()
    while position + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[position : position + 8])
        payload = data[position + 8 : position + 8 + length]
        position += 12 + length
        if len(payload) != length:
            raise PhotoError("PNG truncado")
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", payload)
        elif kind == b"PLTE":
            palette = [tuple(payload[i : i + 3]) for i in range(0, len(payload) - 2, 3)]
        elif kind == b"IDAT":
            compressed.extend(payload)
        elif kind == b"IEND":
            break
    if header is None:
        raise PhotoError("PNG sem cabeçalho")
    width, height, depth, color_type, _, _, interlace = header
    if width * height * 4 > 80_000_000:
        raise PhotoError("imagem grande demais para analisar")
    if depth != 8 or interlace or color_type not in (0, 2, 3, 6):
        raise PhotoError("formato de PNG não suportado (use 8 bits, sem entrelaçamento)")
    try:
        raw = zlib.decompress(bytes(compressed))
    except zlib.error as exc:
        raise PhotoError("PNG corrompido") from exc
    channels = {0: 1, 2: 3, 3: 1, 6: 4}[color_type]
    stride = width * channels
    if len(raw) < height * (stride + 1):
        raise PhotoError("PNG incompleto")
    pixels: list[tuple[int, int, int]] = []
    previous = bytearray(stride)
    offset = 0
    for _ in range(height):
        kind = raw[offset]
        row = bytearray(raw[offset + 1 : offset + 1 + stride])
        offset += stride + 1
        if kind == 1:
            for i in range(channels, stride):
                row[i] = (row[i] + row[i - channels]) & 0xFF
        elif kind == 2:
            for i in range(stride):
                row[i] = (row[i] + previous[i]) & 0xFF
        elif kind == 3:
            for i in range(stride):
                left = row[i - channels] if i >= channels else 0
                row[i] = (row[i] + ((left + previous[i]) >> 1)) & 0xFF
        elif kind == 4:
            for i in range(stride):
                left = row[i - channels] if i >= channels else 0
                up = previous[i]
                corner = previous[i - channels] if i >= channels else 0
                estimate = left + up - corner
                from_left = abs(estimate - left)
                from_up = abs(estimate - up)
                from_corner = abs(estimate - corner)
                if from_left <= from_up and from_left <= from_corner:
                    predictor = left
                elif from_up <= from_corner:
                    predictor = up
                else:
                    predictor = corner
                row[i] = (row[i] + predictor) & 0xFF
        elif kind != 0:
            raise PhotoError(f"filtro de PNG desconhecido: {kind}")
        previous = row
        if color_type == 2:
            pixels.extend(tuple(row[i : i + 3]) for i in range(0, stride, 3))
        elif color_type == 6:
            pixels.extend(tuple(row[i : i + 3]) for i in range(0, stride, 4))
        elif color_type == 0:
            pixels.extend((value, value, value) for value in row)
        else:
            for index in row:
                pixels.append(palette[index] if index < len(palette) else (0, 0, 0))
    return width, height, pixels


def read_image(path: Path, limit: int = DEFAULT_LIMIT) -> bytes:
    """Read an image file, refusing missing or very large files."""
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise PhotoError(f"não foi possível abrir {path.name}: {exc.strerror or exc}") from exc
    if size > limit:
        raise PhotoError(f"{path.name} é grande demais para analisar (máximo {limit // 1_000_000} MB)")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise PhotoError(f"não foi possível ler {path.name}") from exc


# -------------------------------------------------------------------- palette
@dataclass(frozen=True)
class Palette:
    """The four colours a photo hands to a theme."""

    dark: str
    light: str
    vivid: str
    average: str

    def as_dict(self) -> dict[str, str]:
        return {"dark": self.dark, "light": self.light, "vivid": self.vivid, "average": self.average}


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(part)))) for part in rgb)


def _rgb(color: str) -> tuple[float, float, float]:
    value = color.lstrip("#")
    return float(int(value[0:2], 16)), float(int(value[2:4], 16)), float(int(value[4:6], 16))


def _luminance(rgb: tuple[float, float, float]) -> float:
    def channel(value: float) -> float:
        value = value / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(rgb[0]) + 0.7152 * channel(rgb[1]) + 0.0722 * channel(rgb[2])


def _saturation(rgb: tuple[float, float, float]) -> float:
    high, low = max(rgb), min(rgb)
    return 0.0 if high == 0 else (high - low) / high


def _mix(first: tuple[float, float, float], second: tuple[float, float, float], amount: float):
    return tuple(first[i] + (second[i] - first[i]) * amount for i in range(3))


def _scale(rgb: tuple[float, float, float], factor: float) -> tuple[float, float, float]:
    return tuple(min(255.0, max(0.0, part * factor)) for part in rgb)


def _quantize(pixels: Iterable[tuple[int, int, int]], buckets: int = 12) -> list[tuple[tuple[float, float, float], int]]:
    """Group pixels into coarse RGB buckets and count them."""
    counts: dict[tuple[int, int, int], int] = {}
    for red, green, blue in pixels:
        key = (red >> 4, green >> 4, blue >> 4)
        counts[key] = counts.get(key, 0) + 1
    if not counts:
        raise PhotoError("a imagem não tem pixels")
    ranked = sorted(counts.items(), key=lambda item: item[1], reverse=True)[:buckets]
    # recompute the real average of each bucket from its own members
    sums: dict[tuple[int, int, int], list[float]] = {key: [0.0, 0.0, 0.0] for key, _ in ranked}
    for red, green, blue in pixels:
        key = (red >> 4, green >> 4, blue >> 4)
        bucket = sums.get(key)
        if bucket is not None:
            bucket[0] += red
            bucket[1] += green
            bucket[2] += blue
    return [((sums[key][0] / count, sums[key][1] / count, sums[key][2] / count), count) for key, count in ranked]


def _accent_score(rgb: tuple[float, float, float]) -> float:
    """How good a colour is as an accent, 0-1.

    Saturation leads; colours in the 0.15-0.6 luminance band score best because
    they stay legible as a fill under white or black text. Very dark or very
    pale tones lose points even when they are the most saturated pixel.
    """
    saturation = _saturation(rgb)
    luminance = _luminance(rgb)
    if luminance < 0.12:
        comfort = 0.35
    elif luminance > 0.82:
        comfort = 0.45
    else:
        comfort = 1.0 - abs(luminance - 0.34) * 0.9
    # um mínimo de presença: cinzas não viram acento
    return saturation * (0.3 + 0.7 * comfort)


def extract_palette(data: bytes) -> Palette:
    """Pick the dominant colours of an image."""
    width, height, pixels = decode_image(data)
    # sample at most ~40k pixels so big screenshots stay fast
    step = max(1, int((width * height / 40_000) ** 0.5))
    if step > 1:
        width, height, pixels = decode_image(data)
        sampled = [pixels[y * width + x] for y in range(0, height, step) for x in range(0, width, step)]
    else:
        sampled = pixels
    if not sampled:
        raise PhotoError("a imagem não tem pixels")
    buckets = _quantize(sampled)
    total = sum(count for _, count in buckets)

    average = (
        sum(bucket[0] * count for bucket, count in buckets) / total,
        sum(bucket[1] * count for bucket, count in buckets) / total,
        sum(bucket[2] * count for bucket, count in buckets) / total,
    )
    dominant = buckets[0][0]
    dark = min((bucket for bucket, count in buckets if count / total >= 0.02), key=lambda rgb: _luminance(rgb), default=dominant)
    light = max((bucket for bucket, count in buckets if count / total >= 0.02), key=lambda rgb: _luminance(rgb), default=dominant)
    # O acento é a cor com que a foto "se anuncia": saturação pesa, mas um
    # tom muito escuro ou quase branco não serve como acento e perde pontos.
    vivid = max(
        (bucket for bucket, count in buckets if count / total >= 0.01),
        key=_accent_score,
        default=dominant,
    )
    # a nearly grey "vivid" is useless as an accent; fall back to the average
    if _saturation(vivid) < 0.12:
        vivid = _mix(dominant, (255.0, 255.0, 255.0), 0.25)
    # make the accent actually usable on a dark or light surface
    if _luminance(vivid) < 0.08:
        vivid = _mix(vivid, (255.0, 255.0, 255.0), 0.35)
    return Palette(
        dark=_hex(_scale(dark, 0.35)),
        light=_hex(_scale(light, 1.0)),
        vivid=_hex(vivid),
        average=_hex(average),
    )


# ------------------------------------------------------------------ blueprints
def preset_blueprints() -> list[dict[str, Any]]:
    """The theme families offered for a photo, in the order they are shown.

    The names describe the mood, the description says what changes. ``light``
    blueprints start from the bright colours of the photo.
    """
    return [
        {
            "id": "meia-noite",
            "name": "Meia-noite",
            "description": "Superfícies quase pretas com o acento direto da foto.",
            "light": False,
            "depth": 0.10,
            "accent_from": "vivid",
        },
        {
            "id": "grafite",
            "name": "Grafite",
            "description": "Cinza neutro como o de uma janela desfocada ao fundo.",
            "light": False,
            "depth": 0.16,
            "accent_from": "vivid",
        },
        {
            "id": "mare",
            "name": "Maré",
            "description": "Mantém o tom frio da imagem e deixa o acento mais suave.",
            "light": False,
            "depth": 0.13,
            "accent_from": "average",
        },
        {
            "id": "luz",
            "name": "Luz do dia",
            "description": "Versão clara: papel quente e texto escuro.",
            "light": True,
            "depth": 0.06,
            "accent_from": "vivid",
        },
        {
            "id": "papel",
            "name": "Papel",
            "description": "Claro e discreto, com as bordas mais visíveis.",
            "light": True,
            "depth": 0.10,
            "accent_from": "average",
        },
        {
            "id": "vinho",
            "name": "Vinho",
            "description": "Escuro com a cor quente da foto no acento.",
            "light": False,
            "depth": 0.08,
            "accent_from": "warm",
        },
    ]


def _warm(palette: Palette) -> str:
    """The warmest valid colour of the palette, falling back to the accent."""
    candidates = (palette.vivid, palette.average, palette.dark)
    valid = [color for color in candidates if _HEX_RE.match(color)]
    if not valid:
        return "#c2703f"
    return max(valid, key=lambda color: _rgb(color)[0] - _rgb(color)[2])


def _blueprint_colors(palette: Palette, blueprint: dict[str, Any]) -> dict[str, str]:
    accent_key = blueprint.get("accent_from", "vivid")
    table = palette.as_dict()
    accent = _warm(palette) if accent_key == "warm" else table.get(accent_key, palette.vivid)
    if not _HEX_RE.match(accent):
        accent = "#7c9cff"
    accent_rgb = _rgb(accent)
    if blueprint["light"]:
        # Papel: o branco domina e a foto entra só como tinta (8-12%).
        # Sem isso uma foto quente dava um rosa forte, longe de uma interface.
        paper = (250.0, 249.0, 247.0)
        tint = _rgb(palette.light)
        depth = float(blueprint.get("depth", 0.08))
        ink = min(0.14, 0.06 + depth * 0.5)
        window = _hex(_mix(paper, tint, ink))
        content = _hex(_mix(paper, tint, ink * 0.55))
        sidebar = _hex(_mix(paper, tint, ink * 0.9))
        chrome = _hex(_mix(paper, tint, ink * 0.85))
        card = _hex(_mix(paper, tint, ink * 0.3))
        field = _hex(_mix(paper, (tint[0], tint[1], tint[2]), ink * 1.4))
        code = _hex(_mix(_rgb(content), (255.0, 255.0, 255.0), 0.35))
        text = "#1b1d22"
        secondary = "#5f6470"
        border = "rgba(0, 0, 0, 0.12)"
    else:
        depth = float(blueprint.get("depth", 0.12))
        window = _hex(_mix(_rgb(palette.dark), (0.0, 0.0, 0.0), 0.42))
        content = _hex(_mix(_rgb(palette.dark), (0.0, 0.0, 0.0), 0.34))
        sidebar = _hex(_mix(_rgb(palette.dark), (0.0, 0.0, 0.0), 0.50))
        chrome = _hex(_mix(_rgb(palette.dark), (0.0, 0.0, 0.0), 0.46))
        card = _hex(_mix(_rgb(content), (255.0, 255.0, 255.0), 0.06))
        field = _hex(_mix(_rgb(content), (255.0, 255.0, 255.0), 0.09))
        code = _hex(_mix(_rgb(content), (255.0, 255.0, 255.0), 0.04))
        text = "#f2f4f9"
        secondary = "#a2a8b8"
        border = "rgba(255, 255, 255, 0.12)"
        # keep the mood of the photo: tint the surfaces a little towards it
        window = _hex(_mix(_rgb(window), _rgb(palette.average), depth))
        content = _hex(_mix(_rgb(content), _rgb(palette.average), depth * 0.8))
    # accent must stay visible against its own surface
    if _luminance(accent_rgb) < 0.12:
        accent = _hex(_mix(accent_rgb, (255.0, 255.0, 255.0), 0.45))
    return {
        "window": window,
        "chrome": chrome,
        "sidebar": sidebar,
        "content": content,
        "card": card,
        "field": field,
        "code": code,
        "text": text,
        "secondary": secondary,
        "border": border,
        "accent": accent,
    }


def build_themes(
    palette: Palette,
    photo: str | None = None,
    count: int = 4,
    background_dim: float = 0.55,
) -> list[dict[str, Any]]:
    """Turn a palette into complete themes ready for :func:`normalize_theme`.

    ``photo`` is the source of ``background_image`` (URL or absolute path).
    ``count`` is clamped to 1–6; the themes come in the blueprint order.
    """
    try:
        wanted = int(count)
    except (TypeError, ValueError) as exc:
        raise PhotoError("quantidade de temas inválida") from exc
    wanted = max(1, min(6, wanted))
    themes: list[dict[str, Any]] = []
    for blueprint in preset_blueprints()[:wanted]:
        theme: dict[str, Any] = {
            "id": blueprint["id"],
            "name": blueprint["name"],
            "description": blueprint["description"],
            "colors": _blueprint_colors(palette, blueprint),
        }
        if photo:
            theme["background_image"] = photo
            theme["background_dim"] = background_dim
        themes.append(theme)
    return themes
