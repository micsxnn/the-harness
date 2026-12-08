from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

from the_harness.core.agent import Agent, ApprovalGate
from the_harness.core.provider import Turn
from the_harness.core.tools import Tools
from the_harness.core.workspace import Workspace


class FakeProvider:
    model = "fake-model"

    def __init__(self, turns: list[Turn]):
        self.turns = turns
        self.calls = 0

    def stream(self, messages, tools, on_text=None, on_reasoning=None, cancel=None):
        turn = self.turns[min(self.calls, len(self.turns) - 1)]
        self.calls += 1
        if on_text and turn.content:
            on_text(turn.content)
        return turn


def tool_turn(name: str, arguments: dict[str, Any], call_id: str = "call-1") -> Turn:
    return Turn(
        content="",
        tool_calls=[
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ],
        finish_reason="tool_calls",
    )


class AgentTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.tools = Tools(Workspace(self.root))
        self.events: list[dict[str, Any]] = []

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_agent(self, turns, mode="ask", allowlist=None, plan_mode=False):
        provider = FakeProvider(turns)
        agent = Agent(
            provider,
            self.tools,
            emit=self.events.append,
            cancel=threading.Event(),
            approval_mode=mode,
            gate=ApprovalGate(),
            allowlist=allowlist,
            max_steps=6,
            plan_mode=plan_mode,
        )
        messages = [{"role": "user", "content": "faça"}]
        agent.run(messages)
        return messages

    def test_tool_loop_writes_file(self) -> None:
        messages = self.run_agent(
            [tool_turn("write", {"path": "out.txt", "content": "ok"}), Turn(content="pronto")],
            mode="auto",
        )
        self.assertEqual((self.root / "out.txt").read_text(), "ok")
        self.assertEqual([m["role"] for m in messages], ["user", "assistant", "tool", "assistant"])
        self.assertTrue(any(e["type"] == "tool_end" and e["ok"] for e in self.events))
        self.assertIn({"type": "run_done", "reason": "complete"}, self.events)

    def test_plan_mode_blocks_write(self) -> None:
        messages = self.run_agent(
            [tool_turn("write", {"path": "out.txt", "content": "no"}), Turn(content="fim")],
            mode="auto",
            plan_mode=True,
        )
        self.assertFalse((self.root / "out.txt").exists())
        self.assertIn("Modo plano", messages[2]["content"])

    def test_plan_mode_still_allows_reading(self) -> None:
        (self.root / "a.txt").write_text("conteúdo", encoding="utf-8")
        messages = self.run_agent(
            [tool_turn("read", {"path": "a.txt"}), Turn(content="fim")],
            mode="ask",
            plan_mode=True,
        )
        self.assertIn("conteúdo", messages[2]["content"])
        self.assertFalse(any(e["type"] == "approval_request" for e in self.events))

    def test_full_access_runs_without_asking(self) -> None:
        self.run_agent(
            [tool_turn("write", {"path": "out.txt", "content": "ok"}), Turn(content="fim")],
            mode="full",
        )
        self.assertEqual((self.root / "out.txt").read_text(), "ok")
        self.assertFalse(any(e["type"] == "approval_request" for e in self.events))

    def test_auto_mode_runs_dangerous_tool(self) -> None:
        self.run_agent(
            [tool_turn("bash", {"command": "echo hi > marker"}), Turn(content="fim")],
            mode="auto",
        )
        self.assertTrue((self.root / "marker").exists())

    def test_approval_gate_allow(self) -> None:
        gate = ApprovalGate()
        requested = threading.Event()

        def emit(event: dict[str, Any]) -> None:
            self.events.append(event)
            if event.get("type") == "approval_request":
                requested.set()

        agent = Agent(
            FakeProvider([tool_turn("write", {"path": "x.txt", "content": "1"}), Turn(content="ok")]),
            self.tools,
            emit=emit,
            cancel=threading.Event(),
            approval_mode="ask",
            gate=gate,
        )

        def answer() -> None:
            if requested.wait(2):
                gate.resolve("call-1", "always")

        threading.Thread(target=answer, daemon=True).start()
        agent.run([{"role": "user", "content": "faça"}])
        self.assertTrue((self.root / "x.txt").exists())
        self.assertTrue(any(e["type"] == "approval_request" for e in self.events))

    def test_identical_repeated_calls_are_blocked(self) -> None:
        turns = [tool_turn("list", {"path": "."}, call_id=f"c{i}") for i in range(5)]
        messages = self.run_agent(turns, mode="auto")
        tool_messages = [m["content"] for m in messages if m["role"] == "tool"]
        self.assertFalse(tool_messages[2].startswith("ERRO"))
        self.assertIn("repetida", tool_messages[3])

    def test_cancel_stops_running_bash(self) -> None:
        cancel = threading.Event()
        threading.Timer(0.5, cancel.set).start()
        agent = Agent(
            FakeProvider([tool_turn("bash", {"command": "sleep 60"}), Turn(content="fim")]),
            self.tools,
            emit=self.events.append,
            cancel=cancel,
            approval_mode="auto",
        )
        agent.run([{"role": "user", "content": "faça"}])
        self.assertIn({"type": "run_done", "reason": "cancelled"}, self.events)
        ends = [e for e in self.events if e["type"] == "tool_end"]
        self.assertEqual([e["ok"] for e in ends], [False])

    def test_cancel_leaves_no_dangling_tool_calls(self) -> None:
        # The provider rejects an assistant message whose tool_calls have no matching
        # "tool" reply, so a cancelled run must still answer every call it announced.
        cancel = threading.Event()

        def emit(event: dict[str, Any]) -> None:
            self.events.append(event)
            if event.get("type") == "tool_end" and event.get("id") == "c0":
                cancel.set()

        turn = Turn(
            content="",
            tool_calls=[
                {"id": "c0", "type": "function", "function": {"name": "list", "arguments": "{}"}},
                {"id": "c1", "type": "function", "function": {"name": "list", "arguments": "{\"path\": \".\"}"}},
            ],
            finish_reason="tool_calls",
        )
        agent = Agent(FakeProvider([turn]), self.tools, emit=emit, cancel=cancel, approval_mode="auto")
        messages = [{"role": "user", "content": "faça"}]
        agent.run(messages)
        announced = {c["id"] for c in messages[1]["tool_calls"]}
        answered = {m["tool_call_id"] for m in messages if m["role"] == "tool"}
        self.assertEqual(announced, answered)
        self.assertIn({"type": "run_done", "reason": "cancelled"}, self.events)

    def test_max_steps_stops(self) -> None:
        turns = [tool_turn("list", {"path": "."}, call_id=f"c{i}") for i in range(6)]
        self.run_agent(turns, mode="auto")
        self.assertIn({"type": "run_done", "reason": "max_steps"}, self.events)


if __name__ == "__main__":
    unittest.main()
