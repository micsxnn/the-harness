#!/usr/bin/env bash
# Fetch the GTK4 / libadwaita / WebKit typelibs needed to run and freeze the
# native UI, without requiring root. On Debian/Ubuntu the packages contain
# only .typelib files; the shared libraries are already installed.
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT="$(pwd)"
DEST="$ROOT/.build/gir"
TRIPLET="x86_64-linux-gnu"

if python3 - <<'PY' >/dev/null 2>&1
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Gtk, Adw
PY
then
    echo "› GTK4/libadwaita typelibs já disponíveis no sistema"
    exit 0
fi

if [ -f "$DEST/usr/lib/$TRIPLET/girepository-1.0/Gtk-4.0.typelib" ]; then
    echo "› typelibs locais já extraídos em .build/gir"
    exit 0
fi

if ! command -v apt-get >/dev/null || ! command -v dpkg-deb >/dev/null; then
    echo "Instale gir1.2-gtk-4.0 e gir1.2-adw-1 (ou o equivalente da sua distro)." >&2
    exit 1
fi

mkdir -p "$ROOT/.build/typelib-debs"
cd "$ROOT/.build/typelib-debs"
apt-get download \
    gir1.2-gtk-4.0 \
    gir1.2-adw-1 \
    gir1.2-graphene-1.0 \
    gir1.2-javascriptcoregtk-6.0 \
    gir1.2-webkit-6.0 2>/dev/null || {
        echo "Não foi possível baixar os typelibs; instale os pacotes acima com o gerenciador da distro." >&2
        exit 1
    }

mkdir -p "$DEST"
for package in *.deb; do
    dpkg-deb -x "$package" "$DEST"
done

echo "› typelibs em $DEST"
echo "  use: export GI_TYPELIB_PATH=$DEST/usr/lib/$TRIPLET/girepository-1.0:\$GI_TYPELIB_PATH"
