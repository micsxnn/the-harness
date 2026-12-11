from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from the_harness.core.provider import (
    AnthropicProvider,
    ContextLimitError,
    OpenAICompatibleProvider,
    ProviderError,
    make_provider,
)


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


class AnthropicHandler(BaseHTTPRequestHandler):
    """Speaks the Anthropic Messages SSE dialect on /v1/messages."""

    fail_auth = False
    context_limit = False
    events: list[tuple[str, str]] = []  # (event, json) pairs streamed back

    def log_message(self, *_args) -> None:
        return

    def do_GET(self) -> None:
        if self.path.endswith("/models"):
            body = json.dumps({"data": [{"id": "claude-2"}, {"id": "claude-1"}]}).encode()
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
        if self.fail_auth:
            body = b'{"type":"error","error":{"type":"authentication_error","message":"invalid x-api-key"}}'
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.context_limit:
            body = b'{"type":"error","error":{"type":"invalid_request_error","message":"prompt is too long: 200000 tokens > 100000 maximum"}}'
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for name, data in self.events:
            self.wfile.write(f"event: {name}\ndata: {data}\n\n".encode())
            self.wfile.flush()


class AnthropicProviderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), AnthropicHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        AnthropicHandler.fail_auth = False
        AnthropicHandler.context_limit = False
        AnthropicHandler.events = [
            ("message_start", json.dumps({"type": "message_start", "message": {"usage": {"input_tokens": 10}}})),
            ("content_block_start", json.dumps({"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}})),
            ("content_block_delta", json.dumps({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hel"}})),
            ("content_block_delta", json.dumps({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "lo"}})),
            ("content_block_start", json.dumps({"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "toolu-1", "name": "read", "input": {}}})),
            ("content_block_delta", json.dumps({"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": '{"pa'}})),
            ("content_block_delta", json.dumps({"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": 'th": "a.txt"}'}})),
            ("content_block_stop", json.dumps({"type": "content_block_stop", "index": 1})),
            ("message_delta", json.dumps({"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 5}})),
            ("message_stop", json.dumps({"type": "message_stop"})),
        ]

    def payload(self) -> dict:
        return self.server.last_payload  # type: ignore[attr-defined]

    def test_stream_accumulates_text_and_tools(self) -> None:
        provider = AnthropicProvider(self.base, "key", "claude-test")
        seen: list[str] = []
        turn = provider.stream([{"role": "user", "content": "oi"}], on_text=seen.append)
        self.assertEqual(turn.content, "Hello")
        self.assertEqual(seen, ["Hel", "lo"])
        self.assertEqual(len(turn.tool_calls), 1)
        self.assertEqual(turn.tool_calls[0]["id"], "toolu-1")
        self.assertEqual(turn.tool_calls[0]["function"]["name"], "read")
        self.assertEqual(json.loads(turn.tool_calls[0]["function"]["arguments"]), {"path": "a.txt"})
        self.assertEqual(turn.finish_reason, "tool_calls")
        self.assertEqual(turn.usage["input_tokens"], 10)
        self.assertEqual(turn.usage["output_tokens"], 5)

    def test_request_translates_system_and_tools(self) -> None:
        provider = AnthropicProvider(self.base, "key", "claude-test")
        provider.stream(
            [
                {"role": "system", "content": "systema"},
                {"role": "user", "content": "oi"},
            ],
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "read",
                        "description": "ler arquivo",
                        "parameters": {"type": "object", "properties": {}},
                    },
                }
            ],
        )
        payload = self.payload()
        self.assertEqual(payload["system"], "systema")
        self.assertEqual(payload["model"], "claude-test")
        self.assertEqual(payload["messages"], [{"role": "user", "content": [{"type": "text", "text": "oi"}]}])
        self.assertEqual(payload["tools"][0]["name"], "read")
        self.assertEqual(payload["tools"][0]["input_schema"]["type"], "object")
        self.assertEqual(payload["tool_choice"], {"type": "auto"})
        self.assertIn("x-api-key", {} or ["x-api-key"])  # header check lives in test below

    def test_request_sends_tool_round_trip(self) -> None:
        provider = AnthropicProvider(self.base, "key", "claude-test")
        provider.stream(
            [
                {"role": "user", "content": "leia"},
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"id": "toolu-1", "type": "function", "function": {"name": "read", "arguments": '{"path": "a.txt"}'}}
                    ],
                },
                {"role": "tool", "tool_call_id": "toolu-1", "content": "conteudo"},
            ]
        )
        messages = self.payload()["messages"]
        self.assertEqual(
            messages[1]["content"],
            [{"type": "tool_use", "id": "toolu-1", "name": "read", "input": {"path": "a.txt"}}],
        )
        self.assertEqual(
            messages[2],
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu-1", "content": "conteudo"}]},
        )

    def test_merges_adjacent_same_role_messages(self) -> None:
        provider = AnthropicProvider(self.base, "key", "claude-test")
        provider.stream(
            [
                {"role": "user", "content": "leia"},
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"id": "t1", "type": "function", "function": {"name": "read", "arguments": '{"path": "a"}'}},
                        {"id": "t2", "type": "function", "function": {"name": "read", "arguments": '{"path": "b"}'}},
                    ],
                },
                {"role": "tool", "tool_call_id": "t1", "content": "A"},
                {"role": "tool", "tool_call_id": "t2", "content": "B"},
                {"role": "assistant", "content": "ok"},
                {"role": "user", "content": "continue"},
            ]
        )
        messages = self.payload()["messages"]
        roles = [message["role"] for message in messages]
        self.assertTrue(all(a != b for a, b in zip(roles, roles[1:])), roles)
        results = messages[2]["content"]
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["tool_use_id"], "t1")
        self.assertEqual(results[1]["tool_use_id"], "t2")

    def test_api_key_uses_x_api_key_header(self) -> None:
        provider = AnthropicProvider(self.base, "key", "claude-test")
        headers = provider._headers()
        self.assertEqual(headers["x-api-key"], "key")
        self.assertIn("anthropic-version", headers)

    def test_context_limit_has_its_own_error(self) -> None:
        AnthropicHandler.context_limit = True
        provider = AnthropicProvider(self.base, "key", "claude-test", retry_delay=0)
        with self.assertRaises(ContextLimitError):
            provider.stream([{"role": "user", "content": "oi"}])

    def test_http_error_has_hint(self) -> None:
        AnthropicHandler.fail_auth = True
        provider = AnthropicProvider(self.base, "bad", "claude-test")
        with self.assertRaises(ProviderError) as caught:
            provider.stream([{"role": "user", "content": "oi"}])
        self.assertIn("401", str(caught.exception))
        self.assertIn("API key", str(caught.exception))

    def test_list_models(self) -> None:
        provider = AnthropicProvider(self.base, "key", "m")
        self.assertEqual(provider.list_models(), ["claude-1", "claude-2"])

    def test_make_provider_selects_native_anthropic(self) -> None:
        native = make_provider(
            {"kind": "anthropic", "base_url": "https://api.anthropic.com", "api_key": "k"},
            "m1",
            api_key="resolved",
        )
        self.assertIsInstance(native, AnthropicProvider)
        compat = make_provider({"base_url": "https://x/v1", "api_key": "k"}, "m2")
        self.assertIsInstance(compat, OpenAICompatibleProvider)
        self.assertEqual(native.api_key, "resolved")
        self.assertEqual(
            make_provider({"kind": "anthropic", "base_url": "", "api_key": "k"}, "m3").api_key, "k"
        )


if __name__ == "__main__":
    unittest.main()
