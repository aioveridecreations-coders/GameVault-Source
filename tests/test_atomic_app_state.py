"""Behavioral tests for atomic state writes and backup recovery."""
import ast
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
TREE = ast.parse(SOURCE.read_text(encoding="utf-8"))
HUB = next(node for node in TREE.body if isinstance(node, ast.ClassDef) and node.name == "PortableStorefrontHub")
METHODS = [node for node in HUB.body if isinstance(node, ast.FunctionDef) and node.name in {"load_app_state", "save_app_state"}]
NAMESPACE = {"json": json, "os": os, "Path": Path, "shutil": shutil, "tempfile": tempfile}
exec(compile(ast.fix_missing_locations(ast.Module(body=METHODS, type_ignores=[])), str(SOURCE), "exec"), NAMESPACE)


class Dummy:
    def __init__(self, state=None):
        self.app_state = state or {}


class AtomicStateTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.state_file = Path(self.directory.name) / "state.json"
        NAMESPACE["STATE_FILE"] = self.state_file

    def test_atomic_write_creates_valid_state_and_no_temporary_files(self):
        dummy = Dummy({"game": {"executable": "game.exe"}})
        NAMESPACE["save_app_state"](dummy)
        self.assertEqual(json.loads(self.state_file.read_text(encoding="utf-8")), dummy.app_state)
        self.assertEqual(list(self.state_file.parent.glob("*.tmp")), [])

    def test_previous_valid_state_is_backed_up(self):
        dummy = Dummy({"first": 1})
        NAMESPACE["save_app_state"](dummy)
        dummy.app_state = {"second": 2}
        NAMESPACE["save_app_state"](dummy)
        self.assertEqual(NAMESPACE["load_app_state"](dummy), {"second": 2})
        self.assertEqual(json.loads((self.state_file.parent / "state.json.bak").read_text()), {"first": 1})

    def test_corrupt_primary_recovers_backup(self):
        dummy = Dummy({"original": True})
        NAMESPACE["save_app_state"](dummy)
        dummy.app_state = {"new": True}
        NAMESPACE["save_app_state"](dummy)
        self.state_file.write_text("{broken", encoding="utf-8")
        self.assertEqual(NAMESPACE["load_app_state"](dummy), {"original": True})

    def test_replace_failure_preserves_original_and_cleans_temp(self):
        dummy = Dummy({"original": True})
        NAMESPACE["save_app_state"](dummy)
        dummy.app_state = {"changed": True}
        with patch.object(os, "replace", side_effect=OSError("simulated failure")):
            with self.assertRaises(OSError):
                NAMESPACE["save_app_state"](dummy)
        self.assertEqual(json.loads(self.state_file.read_text()), {"original": True})
        self.assertEqual(list(self.state_file.parent.glob("*.tmp")), [])

    def test_invalid_primary_does_not_overwrite_valid_backup(self):
        dummy = Dummy({"first": 1})
        NAMESPACE["save_app_state"](dummy)
        dummy.app_state = {"second": 2}
        NAMESPACE["save_app_state"](dummy)
        self.state_file.write_text("{broken", encoding="utf-8")
        dummy.app_state = {"third": 3}
        NAMESPACE["save_app_state"](dummy)
        self.assertEqual(json.loads((self.state_file.parent / "state.json.bak").read_text()), {"first": 1})


if __name__ == "__main__":
    unittest.main()
