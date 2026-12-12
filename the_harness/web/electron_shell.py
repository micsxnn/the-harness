from __future__ import annotations

import base64
import json
import struct
import zlib

SHELL_COLOR_HEX = "#0A0C10"


def shell_png(width: int, height: int, hex_color: str = SHELL_COLOR_HEX) -> bytes:
    value = hex_color.lstrip("#")
    red, green, blue = (int(value[index : index + 2], 16) for index in (0, 2, 4))
    row = struct.pack(">B", 0) + bytes((red, green, blue, 255)) * width
    raw = row * height

    def chunk(kind: bytes, payload: bytes) -> bytes:
        body = kind + payload
        crc = zlib.crc32(body) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + body + struct.pack(">I", crc)

    signature = bytes((137, 80, 78, 71, 13, 10, 26, 10))
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return signature + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def shell_script(shell_color: str = SHELL_COLOR_HEX) -> str:
    color = json.dumps(shell_color)
    quote = chr(39)
    return (
        "(function(){const d=document.documentElement;"
        "d.classList.add(" + quote + "in-shell" + quote + ");"
        "d.style.setProperty(" + quote + "--shell-color" + quote + ", " + color + ");"
        "d.dataset.shell=1;})();"
    )


def shell_data_url(shell_color: str = SHELL_COLOR_HEX) -> str:
    encoded = base64.b64encode(shell_png(8, 8, shell_color)).decode("ascii")
    return "data:image/png;base64," + encoded
