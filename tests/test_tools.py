from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

from the_harness.core.errors import Cancelled
from the_harness.core.tools import DANGEROUS_TOOLS, permission_keys, ToolError, Tools, blocked_reason, permission_key

from the_harness.core.workspace import Workspace


def _alive(pid: int) -> bool:
    """True while the process runs; a zombie (already dead) counts as not alive."""
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except (FileNotFoundError, ProcessLookupError):
        return False
    return state != "Z"


class ToolsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.tools = Tools(Workspace(self.root))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_write_read_and_edit(self) -> None:
        output = self.tools.run("write", {"path": "src/app.txt", "content": "hello world"})
        self.assertIn("escrito", output)
        read = self.tools.run("read", {"path": "src/app.txt"})
        self.assertIn("hello world", read)
        edit = self.tools.run(
            "edit",
            {"path": "src/app.txt", "old_string": "world", "new_string": "harness"},
        )
        self.assertIn("editado", edit)
        self.assertEqual((self.root / "src" / "app.txt").read_text(), "hello harness")

    def test_edit_requires_unique_match(self) -> None:
        self.tools.run("write", {"path": "a.txt", "content": "x x"})
        with self.assertRaises(ToolError):
            self.tools.run("edit", {"path": "a.txt", "old_string": "x", "new_string": "y"})
        self.tools.run(
            "edit",
            {"path": "a.txt", "old_string": "x", "new_string": "y", "replace_all": True},
        )
        self.assertEqual((self.root / "a.txt").read_text(), "y y")

    def test_edit_rejects_empty_old_string(self) -> None:
        self.tools.run("write", {"path": "a.txt", "content": "abc\n"})
        with self.assertRaises(ToolError):
            self.tools.run(
                "edit",
                {"path": "a.txt", "old_string": "", "new_string": "-", "replace_all": True},
            )
        self.assertEqual((self.root / "a.txt").read_text(), "abc\n")

    def test_edit_falls_back_to_indentation_free_match(self) -> None:
        body = "def main():\n        return calcula(1)\n"
        self.tools.run("write", {"path": "a.py", "content": body})
        output = self.tools.run(
            "edit",
            {"path": "a.py", "old_string": "    return calcula(1)", "new_string": "    return calcula(2)"},
        )
        self.assertIn("editado", output)
        # the file's indentation wins: the model had it wrong, the file is right
        self.assertEqual((self.root / "a.py").read_text(), "def main():\n        return calcula(2)\n")

    def test_edit_fuzzy_match_with_trailing_whitespace(self) -> None:
        self.tools.run("write", {"path": "a.txt", "content": "fim   \n"})
        self.tools.run("edit", {"path": "a.txt", "old_string": "fim\n", "new_string": "fim!\n"})
        self.assertEqual((self.root / "a.txt").read_text(), "fim!\n")

    def test_edit_fuzzy_ambiguous_still_fails(self) -> None:
        self.tools.run("write", {"path": "a.txt", "content": "  x\n    x\n"})
        with self.assertRaises(ToolError):
            self.tools.run("edit", {"path": "a.txt", "old_string": "x", "new_string": "y"})
        self.assertEqual((self.root / "a.txt").read_text(), "  x\n    x\n")

    def test_edit_fuzzy_never_changes_unmatched_whitespace_lines(self) -> None:
        body = "a\n\nb\n"
        self.tools.run("write", {"path": "a.txt", "content": body})
        self.tools.run("edit", {"path": "a.txt", "old_string": "a\n\nb", "new_string": "a\n\nc"})
        self.assertEqual((self.root / "a.txt").read_text(), "a\n\nc\n")

    def test_todo_stores_and_renders_the_whole_plan(self) -> None:
        output = self.tools.run(
            "todo",
            {"items": [
                {"content": "ler o teste", "status": "completed"},
                {"content": "corrigir o bug", "status": "in_progress"},
                {"content": "rodar a suíte", "status": "pending"},
            ]},
        )
        self.assertIn("corrigir o bug", output)
        self.assertIn("pendente", output)
        again = self.tools.run("todo", {"items": [{"content": "só isto", "status": "pending"}]})
        self.assertNotIn("corrigir o bug", again)

    def test_todo_rejects_two_in_progress(self) -> None:
        with self.assertRaises(ToolError):
            self.tools.run(
                "todo",
                {"items": [
                    {"content": "a", "status": "in_progress"},
                    {"content": "b", "status": "in_progress"},
                ]},
            )

    def test_todo_rejects_unknown_status_and_empty_content(self) -> None:
        with self.assertRaises(ToolError):
            self.tools.run("todo", {"items": [{"content": "a", "status": "talvez"}]})
        with self.assertRaises(ToolError):
            self.tools.run("todo", {"items": [{"content": "  ", "status": "pending"}]})

    def test_permission_keys_split_compound_commands(self) -> None:
        keys = permission_keys("bash", {"command": "git status && echo feito"})
        self.assertEqual(keys, ["bash:git", "bash:echo"])
        self.assertEqual(
            permission_keys("bash", {"command": "cat a | grep b; ls"}),
            ["bash:cat", "bash:grep", "bash:ls"],
        )

    def test_permission_keys_respect_quotes(self) -> None:
        self.assertEqual(permission_keys("bash", {"command": "echo 'a && b'"}), ["bash:echo"])
        self.assertEqual(permission_keys("bash", {'command': 'echo "x; y"'}), ["bash:echo"])

    def test_permission_keys_refuse_un_scannable_commands(self) -> None:
        self.assertIsNone(permission_keys("bash", {"command": "echo $(pwd)"}))
        self.assertIsNone(permission_keys("bash", {"command": "echo `pwd`"}))
        self.assertIsNone(permission_keys("bash", {"command": "(cd x && make)"}))
        self.assertIsNone(permission_keys("bash", {"command": "FOO=1 make"}))
        self.assertIsNone(permission_keys("bash", {"command": "   "}))

    def test_permission_keys_handle_simple_commands_as_before(self) -> None:
        self.assertEqual(permission_keys("bash", {"command": "git status"}), ["bash:git"])
        self.assertEqual(permission_keys("write", {"path": "a"}), ["write"])

    def test_todo_is_not_dangerous(self) -> None:
        self.assertNotIn("todo", DANGEROUS_TOOLS)

    def test_agent_cannot_rewrite_the_harness_config(self) -> None:
        config = self.root / "config.json"
        self.tools.protected_paths = {config}
        config.write_text("{}", encoding="utf-8")
        with self.assertRaises(ToolError):
            self.tools.run(
                "edit",
                {"path": "config.json", "old_string": "{", "new_string": "["},
            )
        self.assertEqual(config.read_text(), "{}")

    def test_sandbox_blocks_escape(self) -> None:
        outside = Path(self._tmp.name).parent / "escape.txt"
        with self.assertRaises(ToolError):
            self.tools.run("write", {"path": "../escape.txt", "content": "no"})
        with self.assertRaises(ToolError):
            self.tools.run("read", {"path": str(outside)})

    def test_unconfined_workspace_reaches_other_folders(self) -> None:
        outside = Path(self._tmp.name).parent / "full_access_probe.txt"
        outside.write_text("fora do workspace", encoding="utf-8")
        self.addCleanup(outside.unlink)
        tools = Tools(Workspace(self.root, confined=False))
        self.assertIn("fora do workspace", tools.run("read", {"path": str(outside)}))

    def test_list_glob_and_grep(self) -> None:
        self.tools.run("write", {"path": "src/one.py", "content": "def alpha():\n    return 1\n"})
        self.tools.run("write", {"path": "src/two.txt", "content": "alpha beta\n"})
        listing = self.tools.run("list", {"path": "src"})
        self.assertIn("one.py", listing)
        globbed = self.tools.run("glob", {"pattern": "**/*.py"})
        self.assertIn("src/one.py", globbed)
        grepped = self.tools.run("grep", {"pattern": "alpha"})
        self.assertIn("src/one.py:1", grepped)
        self.assertIn("src/two.txt:1", grepped)

    def test_bash_runs_in_workspace(self) -> None:
        output = self.tools.run("bash", {"command": "pwd"})
        self.assertIn(str(self.root), output)
        self.assertIn("exit 0", output)

    def test_bash_timeout_kills_children(self) -> None:
        output = self.tools.run(
            "bash",
            {"command": "sleep 60 & echo $! > child.pid; sleep 60", "timeout": 1},
        )
        self.assertIn("timeout de 1s", output)
        pid = int((self.root / "child.pid").read_text())
        deadline = time.monotonic() + 2  # SIGKILL is asynchronous; give the kernel a moment
        while _alive(pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(_alive(pid), "o processo filho continuou rodando após o timeout")

    def test_bash_stops_when_cancelled(self) -> None:
        cancel = threading.Event()
        threading.Timer(0.5, cancel.set).start()
        started = time.monotonic()
        with self.assertRaises(Cancelled):
            self.tools.run("bash", {"command": "sleep 60"}, cancel=cancel)
        self.assertLess(time.monotonic() - started, 10)

    def test_bad_json_is_reported(self) -> None:
        with self.assertRaises(ToolError):
            self.tools.run("read", "{not json")

    def test_unknown_tool(self) -> None:
        with self.assertRaises(ToolError):
            self.tools.run("nope", "{}")

    def test_blocked_commands_are_refused(self) -> None:
        for command in [
            "rm -rf /",
            "rm -fr ~",
            "rm -rf /*",
            "ls && rm -rf $HOME",
            "cd / && rm -rf *",
            "cd ~ && rm -rf ./*",
            "cd $HOME; rm -rf .*",
            "mkfs.ext4 /dev/sda1",
            "dd if=/dev/zero of=/dev/sda bs=1M",
            "echo x > /dev/sda",
            ":(){ :|:& };:",
        ]:
            with self.subTest(command=command):
                self.assertIsNotNone(blocked_reason("bash", {"command": command}))
                with self.assertRaises(ToolError):
                    self.tools.run("bash", {"command": command})

    def test_ordinary_commands_are_not_blocked(self) -> None:
        for command in ["rm -rf build", "rm -rf *", "git status 2>&1", "pytest -q", "dd if=a.img of=b.img"]:
            with self.subTest(command=command):
                self.assertIsNone(blocked_reason("bash", {"command": command}))

    def test_permission_key_is_the_program_for_simple_commands(self) -> None:
        self.assertEqual(permission_key("bash", {"command": "git status 2>&1"}), "bash:git")
        self.assertEqual(permission_key("bash", '{"command": "pytest -q"}'), "bash:pytest")
        self.assertEqual(permission_key("read", {"path": "a.txt"}), "read")

    def test_permission_key_is_none_for_chained_or_assigned_commands(self) -> None:
        for command in ["ls && rm x", "ls; rm x", "cat a | sh", "echo $(id)", "echo `id`", "FOO=1 make", ""]:
            with self.subTest(command=command):
                self.assertIsNone(permission_key("bash", {"command": command}))


if __name__ == "__main__":
    unittest.main()
