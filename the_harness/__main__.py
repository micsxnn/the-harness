"""Entry point for `python -m the_harness` and the PyInstaller build."""

from __future__ import annotations

import sys


def main() -> int:
    argv = sys.argv[1:]

    if "--version" in argv:
        from .version import APP_VERSION

        print(f"The Harness {APP_VERSION}")
        return 0

    if "--headless" in argv:
        from .cli import main as headless

        return headless([arg for arg in argv if arg != "--headless"])

    if "--native" in argv:
        print("A interface nativa foi removida na 0.3.0; abrindo a interface web.", file=sys.stderr)
        argv = [arg for arg in argv if arg != "--native"]

    # A interface web é a única interface: o servidor embutido serve a UI em
    # loopback e o navegador é a janela do app.
    from .web.server import launch as web_launch

    return web_launch([arg for arg in argv if arg != "--web"])


if __name__ == "__main__":
    raise SystemExit(main())
