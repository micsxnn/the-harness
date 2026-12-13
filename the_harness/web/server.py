"""Local HTTP server for the web interface.

It binds to loopback by default, hands the browser a one-time token, serves the
static app and streams agent events over Server-Sent Events. No third-party
dependency is involved; this is the same standard library used by the core.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import queue
import re
import secrets
import threading
import time
import webbrowser
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

from ..config import Config
from ..core.preview import PreviewError
from ..core.provider import ProviderError
from ..version import APP_NAME, APP_VERSION
from . import controller as controller_module
from .controller import PHOTO_LIMIT, WebController, WebError
from .pages import origin_page

STATIC_ROOT = Path(__file__).resolve().parent / "static"
MAX_BODY = 2_000_000
COOKIE = "harness_token"
IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".avif": "image/avif",
}


def _parse_multipart(raw: bytes, boundary: str) -> tuple[bytes | None, str, dict[str, str]]:
    """Minimal multipart parser: one file part plus small text fields."""
    marker = b"--" + boundary.encode("latin-1")
    data: bytes | None = None
    filename = ""
    fields: dict[str, str] = {}
    for chunk in raw.split(marker):
        if not chunk or chunk in (b"--", b"--\r\n"):
            continue
        chunk = chunk[2:] if chunk.startswith(b"\r\n") else chunk
        head, _, body = chunk.partition(b"\r\n\r\n")
        if not _:
            continue
        if body.endswith(b"\r\n"):
            body = body[:-2]
        headers = head.decode("latin-1", errors="replace")
        name_match = re.search(r'name="([^"]*)"', headers)
        file_match = re.search(r'filename="([^"]*)"', headers)
        if not name_match:
            continue
        name = name_match.group(1)
        if file_match is not None:
            if name == "photo" or data is None:
                data = body
                filename = file_match.group(1)
        else:
            fields[name] = body.decode("utf-8", errors="replace")
    return data, filename, fields


def _mime(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


class HarnessServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], controller: WebController, token: str):
        super().__init__(address, HarnessHandler)
        self.controller = controller
        self.token = token
        self.started_at = time.time()


class HarnessHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "TheHarness"

    # ---------------------------------------------------------------- helpers
    @property
    def app(self) -> HarnessServer:
        return self.server  # type: ignore[return-value]

    def log_message(self, fmt: str, *args: Any) -> None:
        # The SSE connection is long-lived and browser retries are expected; keep
        # stdout for the startup URL and real failures.
        pass

    def _query(self) -> dict[str, list[str]]:
        return parse_qs(urlparse(self.path).query, keep_blank_values=True)

    def _cookie_token(self) -> str:
        raw = self.headers.get("Cookie") or ""
        cookie = SimpleCookie()
        try:
            cookie.load(raw)
        except Exception:
            return ""
        morsel = cookie.get(COOKIE)
        return morsel.value if morsel else ""

    def _authorized(self) -> bool:
        supplied = self._cookie_token() or self.headers.get("X-Harness-Token") or ""
        return bool(self.app.token) and secrets.compare_digest(supplied, self.app.token)

    def _send(self, status: int, body: bytes, content_type: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, payload: Any, status: int = 200, extra: dict[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Cache-Control": "no-store"}
        headers.update(extra or {})
        self._send(status, body, "application/json; charset=utf-8", headers)

    def _error(self, message: str, status: int = 400) -> None:
        self._json({"error": message}, status)

    def _raw_body(self, limit: int) -> bytes:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise WebError("tamanho inválido")
        if length <= 0:
            raise WebError("nenhuma imagem recebida")
        if length > limit:
            raise WebError("a foto é grande demais (máximo 8 MB)", 413)
        return self.rfile.read(length)

    def _body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise WebError("tamanho inválido")
        if length <= 0:
            return {}
        if length > MAX_BODY:
            raise WebError("corpo da requisição grande demais", 413)
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WebError("JSON inválido") from exc
        if not isinstance(payload, dict):
            raise WebError("o corpo precisa ser um objeto JSON")
        return payload

    def _guard_post(self) -> None:
        # A custom header plus SameSite cookie keeps cross-site form posts out.
        if self.headers.get("X-Harness") != "1":
            raise WebError("cabeçalho da interface ausente", 403)
        origin = self.headers.get("Origin")
        if origin:
            host = self.headers.get("Host") or ""
            if origin not in {f"http://{host}", f"https://{host}"}:
                raise WebError("origem não permitida", 403)

    def _static(self, relative: str) -> None:
        candidate = (STATIC_ROOT / unquote(relative)).resolve()
        if candidate != STATIC_ROOT and STATIC_ROOT not in candidate.parents:
            self._error("arquivo não encontrado", 404)
            return
        if not candidate.is_file():
            self._error("arquivo não encontrado", 404)
            return
        body = candidate.read_bytes()
        csp = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; connect-src 'self'; frame-src 'self' http: https: about: data:; "
            "font-src 'self' data:; object-src 'none'; base-uri 'self'"
        )
        self._send(200, body, _mime(candidate), {"Cache-Control": "no-cache", "Content-Security-Policy": csp})

    def _file(self, relative: str, inject_preview: bool = False) -> None:
        try:
            target = self.app.controller._safe_path(relative)
        except WebError as exc:
            self._error(str(exc), exc.status)
            return
        if not target.is_file():
            self._error("arquivo não encontrado", 404)
            return
        body = target.read_bytes()
        if inject_preview:
            body = self._preview_document(target, body)
        headers = {"Cache-Control": "no-store"}
        self._send(200, body, _mime(target), headers)

    def _preview_document(self, target: Path, body: bytes) -> bytes:
        text = body.decode("utf-8", "replace")
        parent = self.app.controller.relative_path(target.parent)
        base = f"/workspace/{quote(parent, safe='/')}/" if parent else "/workspace/"
        injection = (
            f'<base href="{base}">'
            '<script src="/static/preview.js"></script>'
        )
        lowered = text.lower()
        index = lowered.find("<head")
        if index >= 0:
            close = text.find(">", index)
            if close >= 0:
                text = text[: close + 1] + injection + text[close + 1 :]
            else:
                text = injection + text
        elif lowered.startswith("<!doctype") or lowered.startswith("<html"):
            text = injection + text
        else:
            text = injection + text
        return text.encode("utf-8")

    # -------------------------------------------------------------------- GET
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        query = self._query()

        if path == "/" and query.get("token"):
            supplied = str(query["token"][0])
            if secrets.compare_digest(supplied, self.app.token):
                cookie = f"{COOKIE}={self.app.token}; Path=/; HttpOnly; SameSite=Strict"
                self.send_response(HTTPStatus.SEE_OTHER)
                self.send_header("Location", "/")
                self.send_header("Set-Cookie", cookie)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._error("token inválido", 403)
            return

        if path.startswith("/static/"):
            if not self._authorized():
                self._error("não autorizado", 403)
                return
            self._static(path[len("/static/") :])
            return

        if path == "/" or path == "/index.html":
            if not self._authorized():
                self._error("abra a URL com o token desta execução", 403)
                return
            self._static("index.html")
            return

        if path.startswith("/api/"):
            if not self._authorized():
                self._error("não autorizado", 403)
                return
            self._api_get(path, query)
            return

        if path == "/origin":
            if not self._authorized():
                self._error("não autorizado", 403)
                return
            target = str((query.get("url") or [""])[0])
            if not re.match(r"^https?://", target):
                self._error("URL inválida", 400)
                return
            csp = (
                "default-src 'none'; style-src 'unsafe-inline'; frame-src http: https:; "
                "img-src 'self' data:; base-uri 'none'; form-action 'none'"
            )
            self._send(
                200,
                origin_page(target),
                "text/html; charset=utf-8",
                {"Cache-Control": "no-store", "Content-Security-Policy": csp},
            )
            return

        if path.startswith("/workspace/"):
            if not self._authorized():
                self._error("não autorizado", 403)
                return
            self._file(path[len("/workspace/") :])
            return

        if path.startswith("/preview/"):
            if not self._authorized():
                self._error("não autorizado", 403)
                return
            self._file(path[len("/preview/") :], inject_preview=True)
            return

        self._error("não encontrado", 404)

    def _api_get(self, path: str, query: dict[str, list[str]]) -> None:
        controller = self.app.controller
        try:
            if path == "/api/state":
                self._json(controller.state())
            elif path == "/api/tree":
                self._json(controller.list_dir(str((query.get("path") or [""])[0])))
            elif path == "/api/file":
                self._json(controller.read_file(str((query.get("path") or [""])[0])))
            elif path == "/api/dirs":
                self._json(controller.browse_dirs(str((query.get("path") or [""])[0]) or None))
            elif path == "/api/background":
                self._theme_background(str((query.get("theme") or [""])[0]))
            elif path == "/api/events":
                self._events(query)
            else:
                self._error("não encontrado", 404)
        except WebError as exc:
            self._error(str(exc), exc.status)
        except OSError as exc:
            self._error(f"erro de arquivo: {exc}", 500)
        except Exception as exc:
            self._error(f"erro inesperado: {exc}", 500)

    def _theme_background(self, theme_id: str) -> None:
        record = self.app.controller.theme_store.load(theme_id)
        if record is None:
            self._error("tema não encontrado", 404)
            return
        image = str(record.get("background_image") or "")
        if image.startswith(("http://", "https://")):
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", image)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        target = Path(image).expanduser()
        suffix = target.suffix.lower()
        if not image or suffix not in IMAGE_TYPES or not target.is_file():
            self._error("imagem não encontrada", 404)
            return
        try:
            body = target.read_bytes()
        except OSError as exc:
            self._error(f"não foi possível ler a imagem: {exc}", 500)
            return
        if len(body) > 8_000_000:
            self._error("imagem grande demais", 413)
            return
        self._send(200, body, IMAGE_TYPES[suffix], {"Cache-Control": "max-age=60"})

    def _events(self, query: dict[str, list[str]]) -> None:
        try:
            since = int((query.get("since") or ["0"])[0])
        except ValueError:
            since = 0
        channel = self.app.controller.bus.subscribe()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        try:
            self.wfile.write(b"retry: 1500\n\n")
            self.wfile.flush()
            for event in self.app.controller.bus.since(since):
                self._sse(event)
            while True:
                try:
                    event = channel.get(timeout=20)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                self._sse(event)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.app.controller.bus.unsubscribe(channel)

    def _sse(self, event: dict[str, Any]) -> None:
        payload = json.dumps(event, ensure_ascii=False)
        sequence = event.get("seq")
        prefix = f"id: {sequence}\n" if sequence else ""
        self.wfile.write(f"{prefix}data: {payload}\n\n".encode("utf-8"))
        self.wfile.flush()

    # ------------------------------------------------------------------- POST
    def do_POST(self) -> None:  # noqa: N802
        path = unquote(urlparse(self.path).path)
        if not path.startswith("/api/"):
            self._error("não encontrado", 404)
            return
        if not self._authorized():
            self._error("não autorizado", 403)
            return
        try:
            self._guard_post()
            # o upload de foto chega como multipart e é lido pela própria rota
            body = {} if path == "/api/theme/photo" else self._body()
            self._api_post(path, body)
        except WebError as exc:
            self._error(str(exc), exc.status)
        except ProviderError as exc:
            self._error(str(exc), 502)
        except PreviewError as exc:
            self._error(str(exc), 400)
        except Exception as exc:
            self._error(f"erro inesperado: {exc}", 500)

    def _api_post(self, path: str, body: dict[str, Any]) -> None:
        controller = self.app.controller
        if path == "/api/run":
            self._json(controller.send(str(body.get("text") or "")))
        elif path == "/api/stop":
            self._json(controller.stop())
        elif path == "/api/session/new":
            self._json(controller.new_session())
        elif path == "/api/session/open":
            self._json(controller.open_session(str(body.get("id") or "")))
        elif path == "/api/session/rename":
            self._json(controller.rename_session(str(body.get("id") or ""), str(body.get("title") or "")))
        elif path == "/api/session/delete":
            self._json(controller.delete_session(str(body.get("id") or "")))
        elif path == "/api/settings":
            self._json(controller.update_settings(body))
        elif path == "/api/provider":
            self._json(controller.save_provider(str(body.get("id") or ""), body.get("fields") or {}))
        elif path == "/api/providers":
            self._json(controller.add_provider(body))
        elif path.startswith("/api/provider/"):
            self._json(controller.save_provider(path[len("/api/provider/") :], body))
        elif path.startswith("/api/providers/"):
            self._json(controller.remove_provider(path[len("/api/providers/") :]))
        elif path == "/api/models":
            self._json({"models": controller.fetch_models(str(body.get("provider") or ""))})
        elif path == "/api/approval":
            self._json(controller.resolve_approval(str(body.get("id") or ""), str(body.get("decision") or "")))
        elif path == "/api/theme":
            self._json(controller.apply_theme(str(body.get("id") or "")))
        elif path == "/api/theme/photo":
            self._upload_theme_photo(controller)
        elif path == "/api/selection":
            self._json(controller.set_selection(body.get("elements") or []))
        elif path == "/api/selection/clear":
            self._json(controller.clear_selection())
        elif path == "/api/preview":
            self._json(controller.open_preview(str(body.get("target") or "")))
        elif path == "/api/preview/clear":
            self._json(controller.clear_preview())
        else:
            self._error("não encontrado", 404)

    def _upload_theme_photo(self, controller: Any) -> None:
        """Receive a picture (multipart/form-data) and offer themes from it."""
        content_type = self.headers.get("Content-Type") or ""
        if not content_type.startswith("multipart/form-data"):
            raise WebError("envie a foto como multipart/form-data")
        raw = self._raw_body(controller_module.PHOTO_LIMIT + 65_536)
        boundary = None
        for part in content_type.split(";"):
            name, _, value = part.strip().partition("=")
            if name.lower() == "boundary":
                boundary = value.strip().strip('"')
        if not boundary:
            raise WebError("upload sem boundary")
        data, filename, fields = _parse_multipart(raw, boundary)
        if data is None:
            raise WebError("envie a foto como multipart/form-data")
        try:
            count = int(fields.get("count") or 4)
            dim = float(fields.get("dim") or 0.55)
        except ValueError as exc:
            raise WebError("parâmetros do tema inválidos") from exc
        self._json(controller.themes_from_photo(data, filename or "foto.png", count=count, dim=dim))

    # ------------------------------------------------------------------ DELETE
    def do_DELETE(self) -> None:  # noqa: N802
        path = unquote(urlparse(self.path).path)
        if not self._authorized():
            self._error("não autorizado", 403)
            return
        try:
            self._guard_post()
            if path == "/api/session":
                self._json(self.app.controller.delete_session(str(self._query().get("id", [""])[0])))
            elif path.startswith("/api/providers/"):
                self._json(self.app.controller.remove_provider(path[len("/api/providers/") :]))
            else:
                self._error("não encontrado", 404)
        except WebError as exc:
            self._error(str(exc), exc.status)
        except Exception as exc:
            self._error(f"erro inesperado: {exc}", 500)


def create_server(
    controller: WebController | None = None,
    host: str = "127.0.0.1",
    port: int = 0,
    token: str | None = None,
) -> HarnessServer:
    server = HarnessServer((host, port), controller or WebController(), token or secrets.token_urlsafe(24))
    return server


def run_server(server: HarnessServer, open_browser: bool = True) -> None:
    host, port = server.server_address[:2]
    display_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    url = f"http://{display_host}:{port}/?token={server.token}"
    print(f"{APP_NAME} {APP_VERSION} — interface web em {url}", flush=True)
    print("Ctrl+C encerra. O servidor escuta apenas nesta máquina por padrão.", flush=True)
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\nEncerrando…")
    finally:
        server.shutdown()
        server.server_close()


def launch(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="the-harness --web", description="Interface web local do The Harness.")
    parser.add_argument("--port", type=int, default=8765, help="porta local (0 escolhe uma livre)")
    parser.add_argument("--host", default="127.0.0.1", help="endereço de escuta (padrão: só local)")
    parser.add_argument("--workspace", help="workspace inicial")
    parser.add_argument("--no-browser", action="store_true", help="não abrir o navegador")
    parser.add_argument("--version", action="version", version=f"The Harness {APP_VERSION}")
    args = parser.parse_args(argv or [])

    config = Config.load()
    if args.workspace:
        candidate = Path(args.workspace).expanduser().resolve()
        if not candidate.is_dir():
            parser.error(f"workspace inexistente: {candidate}")
        config.workspace = candidate
    controller = WebController(config=config)

    port = args.port
    for attempt in range(20):
        try:
            server = create_server(controller, host=args.host, port=port)
            break
        except OSError:
            if port == 0:
                raise
            port += 1
    else:
        print("Não encontrei uma porta livre.", flush=True)
        return 1
    run_server(server, open_browser=not args.no_browser)
    return 0
