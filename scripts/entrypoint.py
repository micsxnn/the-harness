"""PyInstaller entry point (keeps imports inside the frozen bundle)."""

from the_harness.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
