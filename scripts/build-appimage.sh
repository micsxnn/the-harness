#!/usr/bin/env bash
# Build the desktop release: Python runtime (PyInstaller onedir) + Electron shell.
set -euo pipefail

cd "$(dirname "$0")/.."

VERSION="$(python3 -c 'from the_harness.version import APP_VERSION; print(APP_VERSION)')"
APPIMAGE="dist/The-Harness-${VERSION}-x86_64.AppImage"
PYI=".build-venv/bin/pyinstaller"

echo "› The Harness ${VERSION} — release desktop"

if [ ! -x "$PYI" ]; then
    echo "› criando venv de build (PyInstaller)…"
    python3 -m venv --system-site-packages .build-venv
    .build-venv/bin/pip install --upgrade pip >/dev/null
    .build-venv/bin/pip install pyinstaller >/dev/null
fi

echo "› PyInstaller (runtime Python)…"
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

echo "› Electron shell…"
cd desktop
if [ ! -d node_modules ] || [ ! -x node_modules/.bin/electron-builder ]; then
    npm install --no-audit --no-fund
fi
rm -rf dist
npm run dist
cd ..

if [ ! -f "desktop/dist/The-Harness-${VERSION}-x86_64.AppImage" ]; then
    echo "AppImage não encontrada em desktop/dist" >&2
    exit 1
fi

cp "desktop/dist/The-Harness-${VERSION}-x86_64.AppImage" "$APPIMAGE"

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
