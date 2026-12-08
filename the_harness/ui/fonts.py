"""Register the bundled Inter font with fontconfig (works before GTK starts)."""

from __future__ import annotations

import ctypes
from pathlib import Path

from ..paths import resource_path


def register_fonts() -> None:
    try:
        fontconfig = ctypes.CDLL("libfontconfig.so.1")
    except OSError:
        return
    try:
        fontconfig.FcInit()
        add_file = fontconfig.FcConfigAppFontAddFile
        add_file.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        add_file.restype = ctypes.c_bool
    except AttributeError:
        return
    folder: Path = resource_path("fonts")
    if not folder.is_dir():
        return
    for font in sorted(folder.glob("*.ttf")):
        add_file(None, str(font).encode())
