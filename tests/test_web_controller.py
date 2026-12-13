from __future__ import annotations

import json
import struct
import tempfile
import time
import unittest
import zlib
from pathlib import Path

from the_harness.config import Config
from the_harness.core.sessions import SessionStore
from the_harness.core.theme import ThemeStore
from the_harness.web.controller import WebController, WebError


class FakeAgent:
    def __init__(self, provider, tools, emit, cancel, **kwargs):
        self.emit = emit
        self.cancel = cancel
        self.kwargs = kwargs

    def run(self, messages):
        self.emit({"type": "assistant_start"})
        self.emit({"type": "assistant_delta", "text": "ok"})
        messages.append({"role": "assistant", "content": "ok"})
        self.emit({"type": "assistant_done", "message": {"role": "assistant", "content": "ok"}})
        self.emit({"type": "usage", "usage": {"prompt_tokens": 120}})
        self.emit({"type": "run_done", "reason": "complete"})


class FakeProvider:
    def __init__(self, provider, model, key):
        self.provider = provider
        self.model = model
        self.key = key

    def list_models(self):
        return ["model-a", "model-b"]


def _png(width: int = 32, height: int = 24, color: tuple[int, int, int] = (200, 70, 50)) -> bytes:
    """A tiny but valid RGB PNG, so the photo path runs for real."""
    raw = bytearray()
    for _ in range(height):
        raw.append(0)
        for _ in range(width):
            raw.extend(color)

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")


class WebControllerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.workspace = self.root / "project"
        self.workspace.mkdir()
        self.config = Config(path=self.root / "config.json")
        self.config.data["workspace"] = str(self.workspace)
        provider = self.config.provider("numes")
        assert provider is not None
        provider["api_key"] = "sk-secret-never-return"
        provider["base_url"] = "https://example.test/v1"
        self.config.data["active_model"] = "fake-model"
        self.config.save()
        self.controller = WebController(
            config=self.config,
            store=SessionStore(self.root / "sessions"),
            theme_store=ThemeStore(self.root / "themes"),
            agent_factory=FakeAgent,
            provider_factory=FakeProvider,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def wait_idle(self, timeout: float = 3.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not self.controller.state()["running"]:
                return
            time.sleep(0.01)
        self.fail("o agente falso não terminou")

    def test_state_never_exposes_api_keys(self) -> None:
        state = self.controller.state()
        encoded = json.dumps(state, ensure_ascii=False)
        self.assertNotIn("sk-secret-never-return", encoded)
        self.assertTrue(any(provider["has_key"] for provider in state["providers"]))

    def test_state_exposes_the_current_event_sequence(self) -> None:
        before = self.controller.state()["seq"]
        self.controller.bus.publish({"type": "notice", "text": "x"})
        after = self.controller.state()["seq"]
        self.assertGreater(after, before)

    def test_send_appends_messages_and_emits_events(self) -> None:
        seen: list[dict] = []
        channel = self.controller.bus.subscribe()
        self.controller.send("explique o projeto")
        self.wait_idle()
        while not channel.empty():
            seen.append(channel.get_nowait())
        kinds = [event.get("type") for event in seen]
        self.assertIn("user_message", kinds)
        self.assertIn("assistant_done", kinds)
        self.assertIn("run_done", kinds)
        session = self.controller.state()["session"]
        self.assertEqual([m["role"] for m in session["messages"]], ["user", "assistant"])
        self.assertEqual(session["title"], "explique o projeto")

    def test_send_without_provider_key_is_rejected(self) -> None:
        provider = self.config.provider("numes")
        assert provider is not None
        provider["api_key"] = ""
        self.config.save()
        with self.assertRaises(WebError):
            self.controller.send("oi")

    def test_settings_validate_workspace_and_access_level(self) -> None:
        with self.assertRaises(WebError):
            self.controller.update_settings({"workspace": str(self.root / "missing")})
        with self.assertRaises(WebError):
            self.controller.update_settings({"approval": "root"})
        state = self.controller.update_settings({"approval": "auto", "sandbox": "ignored"})
        self.assertEqual(state["config"]["approval"], "auto")
        self.assertEqual(state["config"]["workspace"], str(self.workspace))

    def test_custom_theme_can_be_selected_and_reset(self) -> None:
        theme = self.controller.theme_store.save(
            {"name": "Cobalto", "colors": {"content": "#ffffff", "accent": "#1d4ed8"}}
        )
        self.controller.apply_theme(theme["id"])
        self.assertEqual(self.controller.state()["config"]["custom_theme"], theme["id"])
        state = self.controller.update_settings({"custom_theme": ""})
        self.assertEqual(state["config"]["custom_theme"], "")
        with self.assertRaises(WebError):
            self.controller.update_settings({"custom_theme": "missing-theme"})

    def test_preview_and_selection_are_confined_to_workspace(self) -> None:
        page = self.workspace / "index.html"
        page.write_text("<h1>Oi</h1>", encoding="utf-8")
        preview = self.controller.open_preview("index.html")
        self.assertEqual(preview["kind"], "html")
        selection = self.controller.set_selection([{"tag": "h1", "selector": "body > h1", "text": "Oi"}])
        self.assertIn("[#1]", selection["text"])
        with self.assertRaises(WebError):
            self.controller.open_preview("../fora.html")
        with self.assertRaises(WebError):
            self.controller.read_file("../config.json")

    def test_tree_omits_heavy_folders_and_reads_files(self) -> None:
        (self.workspace / "src").mkdir()
        (self.workspace / "src" / "main.py").write_text("print('oi')\n", encoding="utf-8")
        (self.workspace / "node_modules").mkdir()
        listing = self.controller.list_dir("")
        names = {entry["name"] for entry in listing["entries"]}
        self.assertIn("src", names)
        self.assertNotIn("node_modules", names)
        content = self.controller.read_file("src/main.py")
        self.assertIn("print('oi')", content["content"])

    def test_theme_apply_and_provider_operations(self) -> None:
        record = self.controller.theme_store.save({"name": "Mario", "colors": {"accent": "#e52521"}})
        applied = self.controller.apply_theme(record["id"])
        self.assertEqual(applied["name"], "Mario")
        self.assertEqual(self.config.data["custom_theme"], record["id"])
        models = self.controller.fetch_models("numes")
        self.assertEqual(models, ["model-a", "model-b"])
        added = self.controller.add_provider({"name": "Meu Provedor", "base_url": "https://api.test/v1"})
        self.assertEqual(added["name"], "Meu Provedor")
        self.assertNotIn("api_key", added)
        self.controller.remove_provider(added["id"])

    def test_photo_becomes_a_theme_with_its_palette(self) -> None:
        themes = self.controller.themes_from_photo(_png(), "foto.png", count=4)
        self.assertEqual([theme["id"] for theme in themes], ["meia-noite", "grafite", "mare", "luz"])
        for theme in themes:
            self.assertTrue(theme["background_image"])
            self.assertTrue(Path(theme["background_image"]).is_file())
            self.assertEqual(set(theme["palette"]), {"dark", "light", "vivid", "average"})
            self.assertEqual(theme["photo_origin"], "upload")
        state = self.controller.state()
        self.assertEqual([theme["id"] for theme in state["theme_options"]], ["meia-noite", "grafite", "mare", "luz"])
        # o id é reutilizado: uma segunda foto não cria "meia-noite-2"
        again = self.controller.themes_from_photo(_png(color=(20, 90, 160)), "outra.png", count=2)
        self.assertEqual([theme["id"] for theme in again], ["meia-noite", "grafite"])
        applied = self.controller.apply_theme("meia-noite")
        self.assertTrue(applied["background_image"])

    def test_photo_rejects_empty_and_broken_files(self) -> None:
        with self.assertRaises(WebError):
            self.controller.themes_from_photo(b"", "vazio.png")
        with self.assertRaises(WebError):
            self.controller.themes_from_photo(b"\x89PNG\r\n\x1a\nquebrado", "ruim.png")
        with self.assertRaises(WebError):
            self.controller.themes_from_photo(b"x" * (9 * 1024 * 1024), "grande.png")

    def test_session_rename_and_open(self) -> None:
        current = self.controller.state()["session"]
        renamed = self.controller.rename_session(current["id"], "Novo título")
        self.assertEqual(renamed["title"], "Novo título")
        second = self.controller.new_session()["session"]
        self.assertNotEqual(second["id"], current["id"])
        opened = self.controller.open_session(current["id"])
        self.assertEqual(opened["session"]["id"], current["id"])


if __name__ == "__main__":
    unittest.main()
