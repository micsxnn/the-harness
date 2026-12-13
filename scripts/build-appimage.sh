#!/usr/bin/env bash
# Build a self-contained AppImage for The Harness.
set -euo pipefail

cd "$(dirname "$0")/.."

VERSION="$(python3 -c 'from the_harness.version import APP_VERSION; print(APP_VERSION)')"
APPDIR="dist/AppDir"
APPIMAGE="dist/The-Harness-${VERSION}-x86_64.AppImage"
PYI=".build-venv/bin/pyinstaller"

echo "› The Harness ${VERSION}"

if [ ! -x "$PYI" ]; then
    echo "› criando venv de build (PyInstaller)…"
    python3 -m venv --system-site-packages .build-venv
    .build-venv/bin/pip install --upgrade pip >/dev/null
    .build-venv/bin/pip install pyinstaller >/dev/null
fi

echo "› PyInstaller…"
rm -rf dist/the-harness
"$PYI" --noconfirm --clean --onedir \
    --name the-harness \
    --paths . \
    --distpath dist \
    --workpath .build/pyinstaller \
    --specpath .build/spec \
    --add-data "$(pwd)/the_harness/resources:the_harness/resources" \
    --add-data "$(pwd)/the_harness/web/static:the_harness/web/static" \
    --hidden-import the_harness.web.server \
    scripts/entrypoint.py

echo "› montando AppDir…"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin"
cp -a dist/the-harness/. "$APPDIR/usr/bin/"
cp the_harness/resources/icon.png "$APPDIR/the-harness.png"
chmod +x "$APPDIR/usr/bin/the-harness"

cat > "$APPDIR/AppRun" <<'APPRUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
export PATH="$HERE/usr/bin:$PATH"
export LD_LIBRARY_PATH="$HERE/usr/bin/_internal:${LD_LIBRARY_PATH:-}"
exec "$HERE/usr/bin/the-harness" "$@"
APPRUN
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/the-harness.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=The Harness
Comment=Local-first agent runtime for Linux
Exec=the-harness
Icon=the-harness
Terminal=false
Categories=Development;Utility;
DESKTOP

if [ ! -x .build/appimagetool ]; then
    echo "› baixando appimagetool…"
    curl -fL --retry 3 \
        "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage" \
        -o .build/appimagetool
    chmod +x .build/appimagetool
fi

echo "› gerando ${APPIMAGE}…"
rm -f "$APPIMAGE"
ARCH=x86_64 .build/appimagetool --no-appstream "$APPDIR" "$APPIMAGE"

echo "› gerando latest-linux.yml…"
python3 - "$APPIMAGE" <<'PY'
import base64
import hashlib
import sys
import time
from pathlib import Path

image = Path(sys.argv[1])
data = image.read_bytes()
sha = base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")
date = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
version = image.name.removeprefix("The-Harness-").split("-x86_64")[0]
Path("dist/latest-linux.yml").write_text(
    f"version: {version}\n"
    f"files:\n"
    f"  - url: {image.name}\n"
    f"    sha512: {sha}\n"
    f"    size: {len(data)}\n"
    f"path: {image.name}\n"
    f"sha512: {sha}\n"
    f"releaseDate: '{date}'\n",
    encoding="utf-8",
)
print("sha512", sha)
print("bytes", len(data))
PY

echo ""
echo "  AppImage : $APPIMAGE"
echo "  Feed     : dist/latest-linux.yml"
du -h "$APPIMAGE"
