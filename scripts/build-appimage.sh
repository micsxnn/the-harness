#!/usr/bin/env bash
# Build the native desktop release: Python runtime + GTK4/libadwaita + AppImage.
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT="$(pwd)"
VERSION="$(python3 -c 'from the_harness.version import APP_VERSION; print(APP_VERSION)')"
APPIMAGE="dist/The-Harness-${VERSION}-x86_64.AppImage"
APPDIR="dist/AppDir"
PYI=".build-venv/bin/pyinstaller"
TRIPLET="x86_64-linux-gnu"

echo "› The Harness ${VERSION} — release nativa (GTK4/libadwaita)"

echo "› typelibs GTK4…"
scripts/get-gtk4-typelibs.sh
GIR="$ROOT/.build/gir/usr/lib/$TRIPLET/girepository-1.0"
export GI_TYPELIB_PATH="$GIR:${GI_TYPELIB_PATH:-}"

if [ ! -x "$PYI" ]; then
    echo "› criando venv de build (PyInstaller)…"
    python3 -m venv --system-site-packages .build-venv
    .build-venv/bin/pip install --upgrade pip >/dev/null
    .build-venv/bin/pip install pyinstaller >/dev/null
fi

echo "› PyInstaller (runtime Python + GTK4)…"
rm -rf dist/the-harness dist/AppDir
"$PYI" --noconfirm --clean --onedir --windowed \
    --name the-harness \
    --paths . \
    --distpath dist \
    --workpath .build/pyinstaller \
    --specpath .build/spec \
    --additional-hooks-dir scripts/pyinstaller-hooks \
    --add-data "$(pwd)/the_harness/resources:the_harness/resources" \
    --add-data "$(pwd)/the_harness/web/static:the_harness/web/static" \
    --hidden-import the_harness.web.server \
    --hidden-import the_harness.ui.app \
    --hidden-import gi.repository.Gtk \
    --hidden-import gi.repository.Adw \
    --hidden-import gi.repository.Gdk \
    --hidden-import gi.repository.Gio \
    --hidden-import gi.repository.GLib \
    --hidden-import gi.repository.Graphene \
    --hidden-import gi.repository.Gsk \
    --hidden-import gi.repository.Pango \
    --hidden-import gi.repository.PangoCairo \
    scripts/entrypoint.py

INTERNAL="dist/the-harness/_internal"

# Guarantee the GTK4 typelibs are present even if PyInstaller's dependency
# analysis skipped a namespace (the stock hook only knows GTK 3).
mkdir -p "$INTERNAL/gi_typelibs"
cp -a "$GIR"/*.typelib "$INTERNAL/gi_typelibs/" 2>/dev/null || true
rm -f "$INTERNAL"/gi_typelibs/Gtk-3.0.typelib \
      "$INTERNAL"/gi_typelibs/Gdk-3.0.typelib \
      "$INTERNAL"/gi_typelibs/GdkX11-3.0.typelib \
      "$INTERNAL"/gi_typelibs/GdkWayland-3.0.typelib 2>/dev/null || true

echo "› schemas GSettings…"
rm -rf "$INTERNAL/share/glib-2.0/schemas"
mkdir -p "$INTERNAL/share/glib-2.0"
cp -a /usr/share/glib-2.0/schemas "$INTERNAL/share/glib-2.0/schemas"
if command -v glib-compile-schemas >/dev/null; then
    glib-compile-schemas "$INTERNAL/share/glib-2.0/schemas"
fi

echo "› ícones Adwaita…"
if [ ! -d "$INTERNAL/share/icons/Adwaita" ] && [ -d /usr/share/icons/Adwaita ]; then
    mkdir -p "$INTERNAL/share/icons"
    cp -a /usr/share/icons/Adwaita "$INTERNAL/share/icons/"
fi

echo "› montando AppDir…"
mkdir -p "$APPDIR/usr/bin"
cp -a dist/the-harness/. "$APPDIR/usr/bin/"
cp the_harness/resources/icon.png "$APPDIR/the-harness.png"
chmod +x "$APPDIR/usr/bin/the-harness"

cat > "$APPDIR/AppRun" <<'APPRUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
export PATH="$HERE/usr/bin:$PATH"
export LD_LIBRARY_PATH="$HERE/usr/bin/_internal:${LD_LIBRARY_PATH:-}"
export GI_TYPELIB_PATH="$HERE/usr/bin/_internal/gi_typelibs:/usr/lib/x86_64-linux-gnu/girepository-1.0:/usr/lib/girepository-1.0:${GI_TYPELIB_PATH:-}"
export GSETTINGS_SCHEMA_DIR="$HERE/usr/bin/_internal/share/glib-2.0/schemas"
export XDG_DATA_DIRS="$HERE/usr/bin/_internal/share:$HERE/usr/share:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
exec "$HERE/usr/bin/the-harness" "$@"
APPRUN
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/the-harness.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=The Harness
Comment=Runtime de agentes local-first para Linux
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
Path(str(image) + ".sha256").write_text(
    hashlib.sha256(data).hexdigest() + "  " + image.name + "\n",
    encoding="utf-8",
)
print("sha512", sha)
print("bytes", len(data))
PY

echo ""
echo "  AppImage : $APPIMAGE"
echo "  SHA256   : ${APPIMAGE}.sha256"
echo "  Feed     : dist/latest-linux.yml"
du -h "$APPIMAGE"
