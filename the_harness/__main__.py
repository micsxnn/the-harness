"""Entry point for `python -m the_harness` and the PyInstaller build."""

from __future__ import annotations

import os
import sys


def main() -> int:
    argv = sys.argv[1:]
    has_display = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))

    if "--version" in argv:
        from .version import APP_VERSION

        print(f"The Harness {APP_VERSION}")
        return 0

    if "--headless" in argv or not has_display:
        from .cli import main as headless

        return headless(argv)

    from .ui.fonts import register_fonts

    register_fonts()
    from .ui.app import main as gui

    return gui([sys.argv[0]])


if __name__ == "__main__":
    raise SystemExit(main())
