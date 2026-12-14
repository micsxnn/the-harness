"""PyInstaller hook: collect GTK 4 (PyInstaller's stock hook only knows GTK 3)."""

from __future__ import annotations

import os

from PyInstaller.utils.hooks import get_hook_config
from PyInstaller.utils.hooks.gi import (
    GiModuleInfo,
    collect_glib_share_files,
    collect_glib_translations,
)


def hook(hook_api):
    module_info = GiModuleInfo("Gtk", "4.0", hook_api=hook_api)
    if not module_info.available:
        return

    binaries, datas, hiddenimports = module_info.collect_typelib_data()

    # Only bundle the icon themes the app actually names. Collecting every
    # theme on the build machine would add hundreds of megabytes.
    icon_list = get_hook_config(hook_api, "gi", "icons") or ["Adwaita"]
    for icon in icon_list:
        datas += collect_glib_share_files(os.path.join("icons", icon))

    # GTK's own translations keep native file dialogs in the user's language.
    lang_list = get_hook_config(hook_api, "gi", "languages")
    datas += collect_glib_translations("gtk40", lang_list)

    hook_api.add_datas(datas)
    hook_api.add_binaries(binaries)
    hook_api.add_imports(*hiddenimports)
