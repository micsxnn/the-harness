from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from the_harness.core.provider import ContextLimitError, OpenAICompatibleProvider, ProviderError


class Handler(BaseHTTPRequestHandler):
    models = ["model-b", "model-a"]
    fail_auth = False
    transient: list[int] = []  # statuses to answer, in order, before streaming
    context_limit = False

    def log_message(self, *_args) -> None:
        return

    def do_GET(self) -> None:
        if self.path.endswith("/models"):
            body = json.dumps({"data": [{"id": m} for m in self.models]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length) or b"{}")
        self.server.last_payload = payload  # type: ignore[attr-defined]
        if self.transient:
            status = self.transient.pop(0)
            body = b'{"error":{"message":"busy"}}'
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.context_limit:
            body = b'{"error":{"message":"This model\'s maximum context length is 8192 tokens."}}'
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.fail_auth:
            body = b'{"error":{"message":"invalid key"}}'
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        chunks = [
            {"choices": [{"delta": {"content": "Hel"}}]},
            {"choices": [{"delta": {"content": "lo"}}]},
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call-1",
                                    "function": {"name": "read", "arguments": '{"pa'},
                                }
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "function": {"arguments": 'th": "a.txt"}'}}
                            ]
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            },
            {"choices": [], "usage": {"prompt_tokens": 4, "completion_tokens": 2}},
        ]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for chunk in chunks:
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


class ProviderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}/v1"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        Handler.fail_auth = False
        Handler.transient = []
        Handler.context_limit = False

    def test_transient_errors_are_retried(self) -> None:
        Handler.transient = [503, 429]
        provider = OpenAICompatibleProvider(self.base, "key", "test-model", retry_delay=0)
        turn = provider.stream([{"role": "user", "content": "oi"}])
        self.assertEqual(turn.content, "Hello")
        self.assertEqual(Handler.transient, [])

    def test_gives_up_after_retries(self) -> None:
        Handler.transient = [503] * 4
        provider = OpenAICompatibleProvider(self.base, "key", "test-model", retry_delay=0, retries=3)
        with self.assertRaises(ProviderError) as caught:
            provider.stream([{"role": "user", "content": "oi"}])
        self.assertIn("503", str(caught.exception))

    def test_stream_accumulates_text_and_tools(self) -> None:
        provider = OpenAICompatibleProvider(self.base, "key", "test-model")
        seen: list[str] = []
        turn = provider.stream(
            [{"role": "user", "content": "oi"}],
            tools=[{"type": "function", "function": {"name": "read", "parameters": {}}}],
            on_text=seen.append,
        )
        self.assertEqual(turn.content, "Hello")
        self.assertEqual(seen, ["Hel", "lo"])
        self.assertEqual(len(turn.tool_calls), 1)
        self.assertEqual(turn.tool_calls[0]["function"]["name"], "read")
        self.assertEqual(json.loads(turn.tool_calls[0]["function"]["arguments"]), {"path": "a.txt"})
        self.assertEqual(turn.finish_reason, "tool_calls")
        self.assertEqual(turn.usage["completion_tokens"], 2)
        self.assertEqual(self.server.last_payload["model"], "test-model")  # type: ignore[attr-defined]

    def test_context_limit_has_its_own_error(self) -> None:
        Handler.context_limit = True
        provider = OpenAICompatibleProvider(self.base, "key", "test-model", retry_delay=0)
        with self.assertRaises(ContextLimitError):
            provider.stream([{"role": "user", "content": "oi"}])

    def test_http_error_has_hint(self) -> None:
        Handler.fail_auth = True
        provider = OpenAICompatibleProvider(self.base, "bad", "test-model")
        with self.assertRaises(ProviderError) as caught:
            provider.stream([{"role": "user", "content": "oi"}])
        self.assertIn("401", str(caught.exception))
        self.assertIn("API key", str(caught.exception))

    def test_list_models(self) -> None:
        provider = OpenAICompatibleProvider(self.base, "key", "m")
        self.assertEqual(provider.list_models(), ["model-a", "model-b"])


if __name__ == "__main__":
    unittest.main()
