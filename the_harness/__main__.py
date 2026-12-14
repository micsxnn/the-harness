"""Entry point for `python -m the_harness` and the release bundle.

The default window is the native GTK4/libadwaita application. ``--web`` keeps
the loopback web interface available (useful for remote previews, tests and
the historical browser workflow); ``--headless`` runs the same runtime in a
terminal.
"""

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

    if "--web" in argv:
        from .web.server import launch as web_launch

        return web_launch([arg for arg in argv if arg != "--web"])

    # Native window (the default). `--native` stays accepted for scripts that
    # predate 0.4.0.
    from .ui.app import main as native_main

    return native_main([sys.argv[0], *[arg for arg in argv if arg != "--native"]])


if __name__ == "__main__":
    raise SystemExit(main())
