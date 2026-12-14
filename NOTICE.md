# Third-party notices

The Harness is MIT-licensed. The optional web interface bundles the following
assets; the native window bundles no fonts or icons and uses the system theme:

- **Source Serif 4** — Copyright (c) 2014-2025 Adobe (http://www.adobe.com/).
  Licensed under the SIL Open Font License 1.1.
  https://github.com/adobe-fonts/source-serif

- **Archivo** — Copyright (c) 2017 Omnibus-Type.
  Licensed under the SIL Open Font License 1.1.
  https://github.com/Omnibus-Type/Archivo

- **Bricolage Grotesque** — Copyright (c) 2022 Mathieu Triay.
  Licensed under the SIL Open Font License 1.1.
  https://github.com/ateliertriay/bricolage

- **JetBrains Mono** — Copyright (c) 2020 JetBrains s.r.o.
  Licensed under the SIL Open Font License 1.1.
  https://github.com/JetBrains/JetBrainsMono

- **Lucide icons** — Copyright (c) 2022 Lucide Contributors.
  Licensed under the ISC License.
  https://github.com/lucide-icons/lucide

The native AppImage bundles the Python runtime plus the GTK4/Gdk/Gsk/Pango,
libadwaita and WebKitGTK typelibs needed to start the window. Those libraries
are dynamically linked from the host system and keep their own licenses:

- **GTK / GDK / GSK** — LGPL-2.1-or-later (https://www.gtk.org).
- **libadwaita** — LGPL-2.1-or-later (https://gitlab.gnome.org/GNOME/libadwaita).
- **PyGObject** — LGPL-2.1-or-later (https://pygobject.gnome.org).
- **WebKitGTK** — LGPL-2.1-or-later; optional, used only for the HTML preview.
- **PyInstaller** — GPL-2.0-or-later with the bootloader exception
  (https://pyinstaller.org), used only to assemble the release bundle.
- **Adwaita icon theme** — LGPL-3.0-or-later / CC-BY-SA-3.0
  (https://gitlab.gnome.org/GNOME/adwaita-icon-theme); the AppImage carries a
  copy of the host theme so the window never renders without icons.

The interface talks only to the provider the user configures and to explicit
`webfetch`/`browser` requests. The optional web server binds to loopback.
