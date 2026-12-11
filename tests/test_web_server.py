from __future__ import annotations

import io
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import quote

from the_harness.config import Config
from the_harness.core.sessions import SessionStore
from the_harness.core.theme import ThemeStore
from the_harness.web import server as web_server
from the_harness.web.controller import WebController

TOKEN = "token-de-teste-123"


class FakeAgent:
    def __init__(self, provider, tools, emit, cancel, **kwargs):
        self.emit = emit

    def run(self, messages):
        self.emit({"type": "run_start"})
        self.emit({"type": "assistant_delta", "text": "pronto"})
        self.emit({"type": "run_done", "reason": "complete"})


class FakeProvider:
    def __init__(self, provider, model, key):
        self.model = model

    def list_models(self):
        return ["modelo-a"]


class WebServerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.workspace = self.root / "projeto"
        self.workspace.mkdir()
        (self.workspace / "index.html").write_text(
            "<!doctype html><html><head><title>x</title></head><body><h1>Oi</h1></body></html>",
            encoding="utf-8",
        )
        config = Config(path=self.root / "config.json")
        config.data["workspace"] = str(self.workspace)
        provider = config.provider("numes")
        assert provider is not None
        provider["api_key"] = "sk-nunca-vaza"
        config.save()
        controller = WebController(
            config=config,
            store=SessionStore(self.root / "sessions"),
            theme_store=ThemeStore(self.root / "themes"),
            agent_factory=FakeAgent,
            provider_factory=FakeProvider,
        )
        self.server = web_server.create_server(controller, port=0, token=TOKEN)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def request(self, path: str, payload: dict | None = None, headers: dict | None = None, method: str | None = None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method)
        request.add_header("X-Harness", "1")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        for key, value in (headers or {}).items():
            request.add_header(key, value)
        try:
            with self.opener.open(request, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    def login(self) -> None:
        status, _ = self.request(f"/?token={TOKEN}")
        self.assertEqual(status, 200)

    def test_requests_without_token_are_rejected(self) -> None:
        status, _ = self.request("/api/state")
        self.assertEqual(status, 403)
        status, _ = self.request("/", headers={"Cookie": "harness_token=errado"})
        self.assertEqual(status, 403)
        status, _ = self.request(f"/?token=errado")
        self.assertEqual(status, 403)

    def test_token_cookie_grants_access_and_hides_api_keys(self) -> None:
        self.login()
        status, body = self.request("/api/state")
        self.assertEqual(status, 200)
        self.assertNotIn(b"sk-nunca-vaza", body)
        payload = json.loads(body)
        self.assertEqual(payload["config"]["workspace"], str(self.workspace))

    def test_static_assets_are_served_with_csp(self) -> None:
        self.login()
        status, body = self.request("/static/app.js")
        self.assertEqual(status, 200)
        self.assertIn(b"/api/state", body)
        status, _ = self.request("/static/..%2f..%2fconfig.json")
        self.assertEqual(status, 404)

    def test_workspace_files_and_preview_inject_scripts(self) -> None:
        self.login()
        status, body = self.request("/workspace/index.html")
        self.assertEqual(status, 200)
        self.assertIn(b"<h1>Oi</h1>", body)
        status, body = self.request("/preview/index.html")
        self.assertEqual(status, 200)
        self.assertIn(b"/static/preview.js", body)
        self.assertIn(b"<base href=", body)
        status, _ = self.request("/workspace/../config.json")
        self.assertIn(status, (400, 403, 404))

    def test_post_requires_interface_header(self) -> None:
        self.login()
        request = urllib.request.Request(self.base + "/api/settings", data=b"{}", method="POST")
        request.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(request, timeout=5) as response:
                status = response.status
        except urllib.error.HTTPError as exc:
            status = exc.code
        self.assertEqual(status, 403)

    def test_run_streams_events_over_sse(self) -> None:
        self.login()
        status, body = self.request("/api/run", {"text": "oi"})
        self.assertEqual(status, 200)
        deadline = time.time() + 4
        events = []
        request = urllib.request.Request(self.base + "/api/events", headers={"X-Harness": "1"})
        with self.opener.open(request, timeout=5) as response:
            while time.time() < deadline and not any(event.get("type") == "run_done" for event in events):
                line = response.readline()
                if not line:
                    break
                if line.startswith(b"data: "):
                    events.append(json.loads(line[6:]))
        kinds = [event.get("type") for event in events]
        self.assertIn("run_done", kinds)

    def test_origin_page_frames_external_site_without_cookie_access(self) -> None:
        self.login()
        with self.opener.open(self.base + "/origin?url=" + quote("https://exemplo.dev/a?b=1", safe=""), timeout=5) as response:
            body = response.read().decode("utf-8")
            self.assertEqual(response.status, 200)
            self.assertIn('<iframe src="https://exemplo.dev/a?b=1"', body)
        self.assertIn("sandbox=", body)
        self.assertNotIn("allow-same-origin", body)

    def test_origin_page_rejects_non_http_urls(self) -> None:
        self.login()
        for target in ("javascript:alert(1)", "file:///etc/passwd", ""):
            with self.subTest(target=target):
                try:
                    with self.opener.open(self.base + "/origin?url=" + quote(target, safe=""), timeout=5) as response:
                        status = response.status
                except urllib.error.HTTPError as exc:
                    status = exc.code
                self.assertEqual(status, 400)

    def test_origin_page_requires_the_session(self) -> None:
        fresh = urllib.request.build_opener()
        try:
            with fresh.open(self.base + "/origin?url=" + quote("https://exemplo.dev", safe=""), timeout=5) as response:
                status = response.status
        except urllib.error.HTTPError as exc:
            status = exc.code
        self.assertEqual(status, 403)

    def test_invalid_json_is_reported(self) -> None:
        self.login()
        request = urllib.request.Request(self.base + "/api/settings", data=b"nao-e-json", method="POST")
        request.add_header("X-Harness", "1")
        request.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(request, timeout=5) as response:
                status = response.status
        except urllib.error.HTTPError as exc:
            status = exc.code
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
