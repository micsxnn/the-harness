from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

from the_harness.core.agent import Agent, ApprovalGate
from the_harness.core.context import KEEP_CHARS, compact_wire, estimate_tokens
from the_harness.core.provider import Turn
from the_harness.core.tools import Tools
from the_harness.core.workspace import Workspace


def big_history(outputs: str = "abc") -> list[dict[str, Any]]:
    """One 20k-char tool output per letter; the last two are protected, the others are prunable."""
    history: list[dict[str, Any]] = [{"role": "user", "content": "leia os arquivos"}]
    for i, char in enumerate(outputs, start=1):
        history.append({"role": "assistant", "content": "", "tool_calls": [{"id": str(i)}]})
        history.append({"role": "tool", "tool_call_id": str(i), "content": char * 20_000})
    history.append({"role": "assistant", "content": "ok"})
    history.append({"role": "user", "content": "continue"})
    return history


class EstimateTest(unittest.TestCase):
    def test_counts_roughly_four_chars_per_token(self) -> None:
        self.assertEqual(estimate_tokens([{"role": "user", "content": "x" * 400}]), 100)

    def test_counts_tool_call_arguments(self) -> None:
        message = {"role": "assistant", "content": "", "tool_calls": [{"function": {"arguments": "y" * 400}}]}
        self.assertGreaterEqual(estimate_tokens([message]), 100)


class CompactWireTest(unittest.TestCase):
    def test_returns_history_untouched_under_budget(self) -> None:
        history = big_history()
        wire, pruned = compact_wire(history, budget_tokens=10_000_000)
        self.assertEqual(wire, history)
        self.assertEqual(pruned, 0)

    def test_prunes_old_tool_output_and_keeps_last_two(self) -> None:
        history = big_history()
        wire, pruned = compact_wire(history, budget_tokens=1_000)
        self.assertEqual(pruned, 1)
        self.assertIn("omitidos", wire[2]["content"])
        self.assertLessEqual(len(wire[2]["content"]), KEEP_CHARS + 200)
        self.assertEqual(wire[4], history[4])
        self.assertEqual(wire[6], history[6])

    def test_does_not_mutate_the_original_history(self) -> None:
        history = big_history()
        compact_wire(history, budget_tokens=1_000)
        self.assertEqual(history[2]["content"], "a" * 20_000)

    def test_keeps_protected_outputs_even_over_budget(self) -> None:
        history = big_history()
        wire, pruned = compact_wire(history, budget_tokens=1)
        self.assertEqual(pruned, 1)
        self.assertEqual(wire[4], history[4])
        self.assertEqual(wire[6], history[6])

    def test_stops_pruning_once_under_budget(self) -> None:
        history = big_history("abcd")  # a and b are prunable; c and d are protected
        budget = estimate_tokens(history) - 1000
        wire, pruned = compact_wire(history, budget_tokens=budget)
        self.assertEqual(pruned, 1)
        self.assertEqual(wire[4]["content"], "b" * 20_000)  # b was not needed to get under budget


class FakeProvider:
    model = "fake-model"

    def __init__(self) -> None:
        self.wires: list[list[dict[str, Any]]] = []

    def stream(self, messages, tools, on_text=None, on_reasoning=None, cancel=None):
        self.wires.append(list(messages))
        return Turn(content="pronto")


class AgentCompactionTest(unittest.TestCase):
    def test_agent_sends_pruned_wire_but_keeps_full_history(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        events: list[dict[str, Any]] = []
        provider = FakeProvider()
        agent = Agent(
            provider,
            Tools(Workspace(Path(tmp.name))),
            emit=events.append,
            cancel=threading.Event(),
            approval_mode="auto",
            gate=ApprovalGate(),
            max_steps=2,
            context_budget=1_000,
        )
        messages = big_history()
        agent.run(messages)

        sent = provider.wires[0]
        self.assertIn("omitidos", sent[3]["content"])  # index 3 = history[2] (system prompt is first)
        self.assertEqual(messages[2]["content"], "a" * 20_000)
        self.assertIn({"type": "context_compacted", "pruned": 1}, events)


if __name__ == "__main__":
    unittest.main()


class RepairHistoryTest(unittest.TestCase):
    def test_unanswered_tool_call_gets_placeholder(self) -> None:
        history: list[dict[str, Any]] = [
            {"role": "user", "content": "rode"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "a"}, {"id": "b"}]},
            {"role": "tool", "tool_call_id": "a", "content": "ok"},
        ]
        wire, _ = compact_wire(history, budget_tokens=10_000)
        answered = {m["tool_call_id"] for m in wire if m.get("role") == "tool"}
        self.assertEqual(answered, {"a", "b"})
        self.assertEqual(wire[-1]["role"], "tool")
        self.assertEqual(len(history), 3, "histórico salvo não deve ser alterado")

    def test_orphan_tool_result_is_dropped(self) -> None:
        history: list[dict[str, Any]] = [
            {"role": "user", "content": "oi"},
            {"role": "tool", "tool_call_id": "zz", "content": "solto"},
            {"role": "assistant", "content": "tudo certo"},
        ]
        wire, _ = compact_wire(history, budget_tokens=10_000)
        self.assertEqual([m["role"] for m in wire], ["user", "assistant"])
