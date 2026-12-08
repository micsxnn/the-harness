from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from the_harness.core.sessions import SessionStore, make_title


class SessionsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = SessionStore(Path(self._tmp.name))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_create_list_and_load(self) -> None:
        first = self.store.create("/tmp", "numes", "Numes", "model-a", "Primeira")
        second = self.store.create("/tmp", "numes", "Numes", "model-b")
        items = self.store.list()
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["id"], second["id"])
        loaded = self.store.load(first["id"])
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["title"], "Primeira")

    def test_rename_and_delete(self) -> None:
        session = self.store.create("/tmp", "p", "P", "m")
        renamed = self.store.rename(session["id"], "Outro nome")
        self.assertEqual(renamed["title"], "Outro nome")
        self.store.delete(session["id"])
        self.assertIsNone(self.store.load(session["id"]))
        self.assertEqual(self.store.list(), [])

    def test_make_title(self) -> None:
        self.assertEqual(make_title("  olá   mundo  "), "olá mundo")
        long = "a" * 100
        self.assertTrue(make_title(long).endswith("…"))
        self.assertLessEqual(len(make_title(long)), 56)

    def test_invalid_id_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.store.load("../etc/passwd")


if __name__ == "__main__":
    unittest.main()
