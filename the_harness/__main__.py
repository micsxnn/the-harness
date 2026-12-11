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

    if "--headless" in argv:
        from .cli import main as headless

        return headless([arg for arg in argv if arg != "--headless"])

    # A interface web é o padrão: roda em qualquer máquina com navegador e mantém
    # a janela nativa GTK4 disponível por trás de --native.
    if "--native" in argv:
        if not has_display:
            print("--native precisa de uma sessão gráfica (DISPLAY/WAYLAND_DISPLAY).", file=sys.stderr)
            print("Use a interface web: python -m the_harness --web", file=sys.stderr)
            return 1
        from .ui.fonts import register_fonts

        register_fonts()
        from .ui.app import main as gui

        return gui([sys.argv[0]])

    from .web.server import launch as web_launch

    return web_launch([arg for arg in argv if arg != "--web"])


if __name__ == "__main__":
    raise SystemExit(main())
