from __future__ import annotations

import unittest

from the_harness.core.context import format_usage
from the_harness.core.plan import plan_from_arguments, plan_from_messages, plan_progress


class PlanFromArgumentsTest(unittest.TestCase):
    def test_parses_items_and_normalizes_status(self) -> None:
        items = plan_from_arguments(
            '{"items": [{"content": " ler ", "status": "completed"}, '
            '{"content": "editar", "status": "voando"}]}'
        )
        self.assertEqual(
            items,
            [
                {"content": "ler", "status": "completed"},
                {"content": "editar", "status": "pending"},
            ],
        )

    def test_invalid_json_and_empty_plan_return_none(self) -> None:
        self.assertIsNone(plan_from_arguments("{nada"))
        self.assertIsNone(plan_from_arguments('{"items": []}'))

    def test_progress_counts_completed(self) -> None:
        items = [
            {"content": "a", "status": "completed"},
            {"content": "b", "status": "completed"},
            {"content": "c", "status": "in_progress"},
        ]
        self.assertEqual(plan_progress(items), (2, 3))

    def test_last_todo_in_session_wins(self) -> None:
        messages = [
            {"role": "user", "content": "vai"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "t1",
                        "type": "function",
                        "function": {
                            "name": "todo",
                            "arguments": '{"items": [{"content": "velho", "status": "completed"}]}',
                        },
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "t1", "content": "ok"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "t2",
                        "type": "function",
                        "function": {
                            "name": "todo",
                            "arguments": '{"items": [{"content": "novo", "status": "in_progress"}]}',
                        },
                    }
                ],
            },
        ]
        self.assertEqual(plan_from_messages(messages), [{"content": "novo", "status": "in_progress"}])
        self.assertIsNone(plan_from_messages([{"role": "user", "content": "sem plano"}]))


class FormatUsageTest(unittest.TestCase):
    def test_formats_thousands_and_percent(self) -> None:
        label, warn = format_usage(12_400, 60_000)
        self.assertEqual(label, "12,4k / 60k · 21%")
        self.assertFalse(warn)

    def test_warns_above_eighty_percent(self) -> None:
        label, warn = format_usage(54_000, 60_000)
        self.assertEqual(label, "54k / 60k · 90%")
        self.assertTrue(warn)

    def test_hides_without_measurement(self) -> None:
        self.assertEqual(format_usage(0, 60_000), ("", False))
        self.assertEqual(format_usage(100, 0), ("", False))


if __name__ == "__main__":
    unittest.main()
