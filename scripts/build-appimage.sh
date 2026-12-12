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

echo "› renderizando ícones…"
python3 scripts/render_icons.py >/dev/null

echo "› PyInstaller…"
rm -rf dist/the-harness
"$PYI" --noconfirm --clean --onedir --windowed \
    --name the-harness \
    --paths . \
    --distpath dist \
    --workpath .build/pyinstaller \
    --specpath .build/spec \
    --add-data "$(pwd)/the_harness/resources:the_harness/resources" \
    --add-data "$(pwd)/the_harness/web/static:the_harness/web/static" \
    --hidden-import the_harness.web.server \
    --hidden-import gi.repository.Adw \
    --hidden-import gi.repository.Gtk \
    --hidden-import gi.repository.Gdk \
    --hidden-import gi.repository.Gio \
    --hidden-import gi.repository.GLib \
    --hidden-import gi.repository.Pango \
    scripts/entrypoint.py

INTERNAL="dist/the-harness/_internal"
echo "› enxugando o bundle…"
rm -rf "$INTERNAL/share/icons" "$INTERNAL/share/locale" 2>/dev/null || true
rm -f "$INTERNAL"/libgtk-3.so.* "$INTERNAL"/libgdk-3.so.* 2>/dev/null || true
rm -f "$INTERNAL"/gi_typelibs/Gtk-3.0.typelib \
      "$INTERNAL"/gi_typelibs/Gdk-3.0.typelib \
      "$INTERNAL"/gi_typelibs/GdkX11-3.0.typelib \
      "$INTERNAL"/gi_typelibs/GdkWayland-3.0.typelib 2>/dev/null || true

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
export GTK_THEME="Adwaita:dark"
export LD_LIBRARY_PATH="$HERE/usr/bin/_internal:${LD_LIBRARY_PATH:-}"
export XDG_DATA_DIRS="$HERE/usr/share:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
export GSETTINGS_SCHEMA_DIR="$HERE/usr/bin/_internal/share/glib-2.0/schemas:${GSETTINGS_SCHEMA_DIR:-}"
export GI_TYPELIB_PATH="$HERE/usr/bin/_internal/gi_typelibs:${GI_TYPELIB_PATH:-}"
exec "$HERE/usr/bin/the-harness" "$@"
APPRUN
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/the-harness.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=The Harness
Comment=Native agent runtime for Linux
Exec=the-harness
Icon=the-harness
Terminal=false
Categories=Development;Utility;
StartupWMClass=com.micsxnn.TheHarness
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
