from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

from the_harness.core.agent import Agent, ApprovalGate
from the_harness.core.context import (
    DEFAULT_CONTEXT_BUDGET,
    KEEP_CHARS,
    TokenEstimator,
    compact_wire,
    context_budget_for,
    estimate_tokens,
)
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

    def test_stops_pruning_with_the_calibrated_ratio(self) -> None:
        history = big_history("abcd")
        wire, pruned = compact_wire(history, budget_tokens=8_000, chars_per_token=8.0)
        self.assertEqual(pruned, 1)
        self.assertEqual(wire[4]["content"], "b" * 20_000)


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

        # with a tiny budget, even the pruned wire does not fit: the agent summarizes
        # the old prefix (one canned model call) and sends only summary + recent tail.
        sent = provider.wires[-1]  # wires[0] is the summarizer call
        self.assertEqual(len(sent), 3)
        self.assertTrue(str(sent[1]["content"]).startswith("Resumo do contexto anterior"))
        self.assertEqual(messages[2]["content"], "a" * 20_000)  # saved history stays complete
        self.assertIn({"type": "context_compacted", "pruned": 1}, events)
        self.assertIn({"type": "context_summarized"}, events)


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


class EstimateDetailsTest(unittest.TestCase):
    def test_reasoning_is_never_counted(self) -> None:
        # reasoning never goes on the wire (_wire_messages drops it), so counting it
        # would over-estimate and prune more than needed.
        plain = [{"role": "user", "content": "x" * 400}]
        with_reasoning = [{"role": "assistant", "content": "x" * 400, "reasoning": "r" * 900}]
        self.assertEqual(estimate_tokens(plain), estimate_tokens(with_reasoning))

    def test_superseded_reads_of_the_same_file_collapse(self) -> None:
        header = "# notas.md — linhas 1–10 de 10\n"
        history = [
            {"role": "user", "content": "leia"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]},
            {"role": "tool", "tool_call_id": "1", "content": header + "velho " * 500},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "2"}]},
            {"role": "tool", "tool_call_id": "2", "content": header + "novo " * 500},
            {"role": "user", "content": "	continue"},
        ]
        wire, pruned = compact_wire(history, budget_tokens=estimate_tokens(history) - 100)
        self.assertEqual(pruned, 1)
        self.assertIn("omitidos", wire[2]["content"])
        self.assertEqual(wire[4], history[4])  # the latest read stays whole
        self.assertEqual(history[2]["content"], header + "velho " * 500)


class TokenEstimatorTest(unittest.TestCase):
    def test_starts_at_four_chars_per_token(self) -> None:
        estimator = TokenEstimator()
        self.assertEqual(estimator.estimate(400), 100)

    def test_observations_pull_ratio_toward_reality(self) -> None:
        estimator = TokenEstimator()
        estimator.observe(chars=10_000, reported_tokens=2_500)  # exactly 4.0
        self.assertEqual(estimator.chars_per_token, 4.0)
        estimator.observe(chars=10_000, reported_tokens=5_000)  # real ratio 2.0
        self.assertLess(estimator.chars_per_token, 4.0)
        self.assertGreater(estimator.chars_per_token, 2.0)

    def test_absurd_observations_are_clamped(self) -> None:
        estimator = TokenEstimator()
        estimator.observe(chars=100, reported_tokens=500_000)
        self.assertGreaterEqual(estimator.chars_per_token, 2.0)
        estimator.observe(chars=10**9, reported_tokens=1)
        self.assertLessEqual(estimator.chars_per_token, 8.0)


class BudgetForTest(unittest.TestCase):
    def test_default_when_unset_or_invalid(self) -> None:
        self.assertEqual(context_budget_for(None), DEFAULT_CONTEXT_BUDGET)
        self.assertEqual(context_budget_for({}), DEFAULT_CONTEXT_BUDGET)
        self.assertEqual(context_budget_for({"context_budget": "muito"}), DEFAULT_CONTEXT_BUDGET)
        self.assertEqual(context_budget_for({"context_budget": 100}), DEFAULT_CONTEXT_BUDGET)

    def test_reads_declared_budget(self) -> None:
        self.assertEqual(context_budget_for({"context_budget": 120_000}), 120_000)


if __name__ == "__main__":
    unittest.main()
