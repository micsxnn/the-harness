from __future__ import annotations

from ..core.preview import PreviewError

ORIGIN_PAGE = """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>{name} — The Harness</title>
<link rel="icon" href="/static/icon.svg" type="image/svg+xml">
<style>
  html, body {{ height: 100%; margin: 0; background: #08090c; color: #eef0f5;
    font-family: "SF Pro Text", "Inter", "Segoe UI", system-ui, sans-serif; }}
  body {{ display: grid; grid-template-rows: 46px minmax(0, 1fr); }}
  header {{ display: flex; align-items: center; gap: 10px; padding: 0 14px;
    border-bottom: 1px solid rgba(255,255,255,.08); background: #0c0e13; }}
  header strong {{ font-size: 13px; font-weight: 600; }}
  header span {{ color: #6b7285; font-size: 11.5px; overflow: hidden;
    text-overflow: ellipsis; white-space: nowrap; }}
  header a {{ margin-left: auto; color: #949aab; font-size: 11.5px; text-decoration: none;
    padding: 6px 10px; border-radius: 9px; border: 1px solid rgba(255,255,255,.09); }}
  header a:hover {{ color: #eef0f5; background: rgba(255,255,255,.06); }}
  iframe {{ border: 0; width: 100%; height: 100%; background: #fff; }}
</style>
</head>
<body>
<header><strong>{name}</strong><span>{url}</span><a href="{url}" target="_blank" rel="noreferrer noopener">Abrir em nova aba</a></header>
<iframe src="{url}" sandbox="allow-scripts allow-forms allow-popups allow-modals allow-downloads"></iframe>
</body>
</html>"""


def origin_page(url: str) -> bytes:
    """Página de moldura para sites externos: o preview fica no mesmo host do app,
    então a interface continua acessível e mantemos o sandbox sem dar acesso ao cookie."""
    from html import escape
    from urllib.parse import urlparse

    safe = escape(str(url or ""), quote=True)
    host = urlparse(str(url or "")).netloc or "preview"
    return ORIGIN_PAGE.format(name=escape(host), url=safe).encode("utf-8")