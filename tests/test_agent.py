from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

from the_harness.core.agent import Agent, ApprovalGate
from the_harness.core.provider import ContextLimitError, Turn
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


class SummarizeProvider(FakeProvider):
    """Refuses big requests, but answers summarizer calls (no tools) with a short summary."""

    def __init__(self, limit_chars: int):
        super().__init__([Turn(content="pronto")])
        self.limit_chars = limit_chars
        self.saw_summary = False
        self.final_wire_holds_summary = False

    def stream(self, messages, tools, on_text=None, on_reasoning=None, cancel=None):
        if not tools:
            self.saw_summary = True
            return Turn(content="Usuário pediu X; mudamos Y; testes verdes.")
        size = sum(len(str(m.get("content") or "")) for m in messages)
        if size > self.limit_chars:
            raise ContextLimitError("contexto excedido")
        self.final_wire_holds_summary = any(
            str(m.get("content") or "").startswith("Resumo do contexto anterior") for m in messages
        )
        return super().stream(messages, tools, on_text, on_reasoning, cancel)


class OverflowProvider(FakeProvider):
    """Refuses requests larger than `limit_chars`, like a provider with a small context window."""

    def __init__(self, limit_chars: int):
        super().__init__([Turn(content="pronto")])
        self.limit_chars = limit_chars
        self.sizes: list[int] = []

    def stream(self, messages, tools, on_text=None, on_reasoning=None, cancel=None):
        size = sum(len(str(m.get("content") or "")) for m in messages)
        self.sizes.append(size)
        if size > self.limit_chars:
            raise ContextLimitError("contexto excedido")
        return super().stream(messages, tools, on_text, on_reasoning, cancel)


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

    def run_agent(self, turns, mode="ask", allowlist=None, plan_mode=False, max_steps=6):
        provider = FakeProvider(turns)
        agent = Agent(
            provider,
            self.tools,
            emit=self.events.append,
            cancel=threading.Event(),
            approval_mode=mode,
            gate=ApprovalGate(),
            allowlist=allowlist,
            max_steps=max_steps,
            plan_mode=plan_mode,
        )
        messages = [{"role": "user", "content": "faça"}]
        agent.run(messages)
        return messages

    def run_with_answers(self, turns, answer, allowlist=None, mode="ask"):
        """Runs the agent answering each approval request with `answer(command) -> decision`."""
        gate = ApprovalGate()

        def emit(event: dict[str, Any]) -> None:
            self.events.append(event)
            if event.get("type") == "approval_request":
                arguments = json.loads(event["call"]["arguments"] or "{}")
                gate.resolve(event["call"]["id"], answer(arguments.get("command", "")))

        agent = Agent(
            FakeProvider(turns),
            self.tools,
            emit=emit,
            cancel=threading.Event(),
            approval_mode=mode,
            gate=gate,
            allowlist=allowlist,
            max_steps=6,
        )
        messages = [{"role": "user", "content": "faça"}]
        agent.run(messages)
        return messages

    def approval_commands(self) -> list[str]:
        return [
            json.loads(event["call"]["arguments"]).get("command", "")
            for event in self.events
            if event.get("type") == "approval_request"
        ]

    def test_always_for_bash_trusts_only_that_program(self) -> None:
        turns = [
            tool_turn("bash", {"command": "echo a"}, "c1"),
            tool_turn("bash", {"command": "echo b"}, "c2"),
            tool_turn("bash", {"command": "rm -f nada"}, "c3"),
            Turn(content="pronto"),
        ]
        allowlist: set[str] = set()
        self.run_with_answers(turns, lambda command: "always" if command.startswith("echo") else "deny", allowlist)
        self.assertEqual(allowlist, {"bash:echo"})
        self.assertEqual(self.approval_commands(), ["echo a", "rm -f nada"])

    def test_chained_command_is_never_remembered(self) -> None:
        turns = [
            tool_turn("bash", {"command": "echo a && echo b"}, "c1"),
            tool_turn("bash", {"command": "echo a && echo b"}, "c2"),
            Turn(content="pronto"),
        ]
        allowlist: set[str] = set()
        self.run_with_answers(turns, lambda _command: "always", allowlist)
        self.assertEqual(allowlist, set())
        self.assertEqual(len(self.approval_commands()), 2)

    def test_compound_command_runs_only_if_every_segment_is_trusted(self) -> None:
        allowlist = {"bash:git", "bash:echo"}
        self.run_with_answers(
            [tool_turn("bash", {"command": "git status && echo feito"}, "c1"), Turn(content="pronto")],
            lambda _c: "deny",
            allowlist,
        )
        self.assertEqual(self.approval_commands(), [])  # não perguntou

    def test_compound_with_untrusted_segment_still_asks(self) -> None:
        allowlist = {"bash:git"}
        self.run_with_answers(
            [tool_turn("bash", {"command": "git status && echo feito"}, "c1"), Turn(content="pronto")],
            lambda _c: "deny",
            allowlist,
        )
        self.assertEqual(self.approval_commands(), ["git status && echo feito"])

    def test_compound_command_is_never_remembered(self) -> None:
        allowlist: set[str] = set()
        self.run_with_answers(
            [tool_turn("bash", {"command": "git status && echo feito"}, "c1"), Turn(content="pronto")],
            lambda _c: "always",
            allowlist,
        )
        self.assertEqual(allowlist, set())  # permitir uma vez não ensina os segmentos
        self.assertEqual(self.approval_commands(), ["git status && echo feito"])

    def test_blocked_command_is_refused_even_in_full_access(self) -> None:
        messages = self.run_agent(
            [tool_turn("bash", {"command": "rm -rf /"}), Turn(content="pronto")], mode="full"
        )
        result = next(m for m in messages if m["role"] == "tool")
        self.assertIn("bloqueado", result["content"])
        ends = [e for e in self.events if e.get("type") == "tool_end"]
        self.assertFalse(ends[0]["ok"])
        self.assertFalse([e for e in self.events if e.get("type") == "approval_request"])

    def test_max_steps_injects_wrap_up_message(self) -> None:
        turns = [tool_turn("list", {"path": "."}, call_id=f"c{i}") for i in range(20)]
        messages = self.run_agent(turns, mode="auto", max_steps=2)
        self.assertEqual(self.done_reason(), "max_steps")
        wrap = [m for m in messages if m["role"] == "user" and "limite de passos" in m["content"]]
        self.assertEqual(len(wrap), 1)
        # the wrap-up message comes before the last tool batch, giving the model a chance
        ends = [e for e in self.events if e.get("type") == "tool_end"]
        self.assertGreater(len(ends), 2)

    def test_context_overflow_retries_with_smaller_budget(self) -> None:
        provider = OverflowProvider(limit_chars=16_000)
        messages = self.history_with_big_tool_outputs()
        agent = self.agent_for(provider)
        agent.run(messages)
        self.assertEqual(self.done_reason(), "complete")
        self.assertGreater(len(provider.sizes), 2)  # refused at least once, then accepted
        self.assertLess(provider.sizes[-1], provider.sizes[0])
        self.assertTrue([e for e in self.events if e.get("type") == "context_retry"])

    def test_context_summarizes_when_pruning_is_not_enough(self) -> None:
        provider = SummarizeProvider(limit_chars=3_000)
        messages = [
            {"role": "user", "content": "leia os arquivos"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": f"r{i}", "type": "function", "function": {"name": "read", "arguments": "{}"}}
                for i in range(3)
            ]},
            {"role": "tool", "tool_call_id": "r0", "content": "x" * 6000},
            {"role": "tool", "tool_call_id": "r1", "content": "x" * 6000},
            {"role": "tool", "tool_call_id": "r2", "content": "x" * 6000},
            {"role": "assistant", "content": "análise: " + "y" * 4000},
            {"role": "user", "content": "continue"},
        ]
        self.agent_for(provider).run(messages)
        self.assertEqual(self.done_reason(), "complete")
        self.assertTrue(provider.saw_summary)
        self.assertTrue(provider.final_wire_holds_summary)
        self.assertTrue([e for e in self.events if e.get("type") == "context_summarized"])
        # only the wire copy holds the summary; the saved history stays complete
        self.assertFalse(
            any("Resumo do contexto anterior" in str(m.get("content") or "") for m in messages)
        )

    def test_context_is_not_summarized_when_the_wire_fits(self) -> None:
        provider = SummarizeProvider(limit_chars=10**9)
        messages = [
            {"role": "user", "content": "leia os arquivos"},
            {"role": "assistant", "content": "análise: " + "y" * 5000},
            {"role": "user", "content": "continue"},
        ]
        self.agent_for(provider).run(messages)
        self.assertEqual(self.done_reason(), "complete")
        self.assertFalse(provider.saw_summary)
        self.assertFalse([e for e in self.events if e.get("type") == "context_summarized"])

    def test_usage_calibrates_the_token_estimator(self) -> None:
        provider = FakeProvider([Turn(content="pronto", usage={"prompt_tokens": 999_999})])
        agent = self.agent_for(provider)
        agent.run([{"role": "user", "content": "oi"}])
        # the ratio moved toward reality and stays in the sane range
        self.assertLess(agent.estimator.chars_per_token, 4.0)
        self.assertGreaterEqual(agent.estimator.chars_per_token, agent.estimator.MIN_RATIO)

    def test_context_overflow_gives_up_at_minimum_budget(self) -> None:
        provider = OverflowProvider(limit_chars=10)
        agent = self.agent_for(provider)
        agent.run(self.history_with_big_tool_outputs())
        self.assertEqual(self.done_reason(), "error")
        self.assertTrue([e for e in self.events if e.get("type") == "error"])

    def history_with_big_tool_outputs(self) -> list[dict[str, Any]]:
        calls = [
            {"id": f"r{i}", "type": "function", "function": {"name": "read", "arguments": "{}"}}
            for i in range(3)
        ]
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": "leia"},
            {"role": "assistant", "content": "", "tool_calls": calls},
        ]
        for call in calls:
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": "x" * 6000})
        return messages

    def agent_for(self, provider) -> Agent:
        return Agent(
            provider,
            self.tools,
            emit=self.events.append,
            cancel=threading.Event(),
            approval_mode="auto",
            max_steps=6,
        )

    def done_reason(self) -> str:
        return next(e["reason"] for e in reversed(self.events) if e.get("type") == "run_done")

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
