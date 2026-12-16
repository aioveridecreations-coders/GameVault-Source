"""Regression tests for safe portable shortcut path handling."""
import ast
import json
from pathlib import Path
import re
import subprocess
import unittest
from unittest.mock import patch
from types import SimpleNamespace

SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
TREE = ast.parse(SOURCE.read_text(encoding="utf-8"))
FUNC = next(node for node in TREE.body if isinstance(node, ast.FunctionDef) and node.name == "resolve_portable_lnk")
NAMESPACE = {"Path": Path, "re": re, "subprocess": subprocess, "json": json}
exec(compile(ast.fix_missing_locations(ast.Module(body=[FUNC], type_ignores=[])), str(SOURCE), "exec"), NAMESPACE)


class ShortcutSafetyTests(unittest.TestCase):
    def resolve(self, target, workdir="", args=""):
        data = {"Target": target, "WorkDir": workdir, "Args": args}
        with patch.object(subprocess, "run", return_value=SimpleNamespace(stdout=json.dumps(data))) as run:
            result = NAMESPACE["resolve_portable_lnk"](Path("G:/Games/Test/it's game.lnk"), Path("G:/"))
        self.assertIn("it''s game.lnk", run.call_args.args[0][-1])
        return result

    def test_remaps_only_games_paths(self):
        target, args, workdir = self.resolve(
            r"F:\Games\GOG\Test\game.exe",
            r"F:\Games\GOG\Test",
            r'--config C:\Users\Me\settings.ini')
        self.assertEqual(target, str(Path("G:/Games/GOG/Test/game.exe")))
        self.assertEqual(workdir, str(Path("G:/Games/GOG/Test")))
        self.assertEqual(args, r'--config C:\Users\Me\settings.ini')

    def test_rejects_unrelated_host_path(self):
        with self.assertRaises(ValueError):
            self.resolve(r"C:\Windows\System32\calc.exe")

    def test_rejects_path_traversal(self):
        with self.assertRaises(ValueError):
            self.resolve(r"F:\Games\..\Windows\app.exe")

    def test_rejects_external_working_directory(self):
        with self.assertRaises(ValueError):
            self.resolve(r"F:\Games\GOG\Test\game.exe", r"C:\Users\Me")

    def test_missing_workdir_defaults_to_target_parent(self):
        target, _, workdir = self.resolve(r"F:\Games\GOG\Test\game.exe")
        self.assertEqual(workdir, str(Path(target).parent))


if __name__ == "__main__":
    unittest.main()
