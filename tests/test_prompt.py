from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from the_harness.core.prompt import MAX_INSTRUCTION_CHARS, project_instructions, system_prompt


class ProjectInstructionsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_empty_when_no_instruction_file(self) -> None:
        self.assertEqual(project_instructions(self.root), "")
        self.assertNotIn("Instruções do projeto", system_prompt(str(self.root), "m"))

    def test_reads_agents_md_into_system_prompt(self) -> None:
        (self.root / "AGENTS.md").write_text("Use pytest.\n", encoding="utf-8")
        prompt = system_prompt(str(self.root), "m")
        self.assertIn("Instruções do projeto", prompt)
        self.assertIn("Use pytest.", prompt)

    def test_claude_md_is_used_when_agents_md_is_missing(self) -> None:
        (self.root / "CLAUDE.md").write_text("Siga PEP 8.", encoding="utf-8")
        self.assertEqual(project_instructions(self.root), "Siga PEP 8.")

    def test_agents_md_wins_over_claude_md(self) -> None:
        (self.root / "AGENTS.md").write_text("A", encoding="utf-8")
        (self.root / "CLAUDE.md").write_text("B", encoding="utf-8")
        self.assertEqual(project_instructions(self.root), "A")

    def test_long_instructions_are_truncated(self) -> None:
        (self.root / "AGENTS.md").write_text("x" * (MAX_INSTRUCTION_CHARS + 500), encoding="utf-8")
        text = project_instructions(self.root)
        self.assertLessEqual(len(text), MAX_INSTRUCTION_CHARS + 120)
        self.assertIn("instruções truncadas", text)


if __name__ == "__main__":
    unittest.main()
