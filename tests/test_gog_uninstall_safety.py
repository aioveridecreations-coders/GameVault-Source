"""Safety regression checks for GOG uninstall behavior."""
import ast
from pathlib import Path
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
TREE = ast.parse(SOURCE.read_text(encoding="utf-8"))
HUB = next(node for node in TREE.body if isinstance(node, ast.ClassDef) and node.name == "PortableStorefrontHub")
UNINSTALL = next(node for node in HUB.body if isinstance(node, ast.FunctionDef) and node.name == "uninstall_gog")


class GOGUninstallSafetyTests(unittest.TestCase):
    def test_uninstall_never_recursively_deletes_install_directory(self):
        calls = [node for node in ast.walk(UNINSTALL) if isinstance(node, ast.Call)]
        self.assertFalse(any(
            isinstance(call.func, ast.Attribute)
            and call.func.attr in {"rmtree", "remove", "unlink"}
            for call in calls
        ))

    def test_uninstall_checks_exit_code_and_missing_uninstaller(self):
        source = ast.get_source_segment(SOURCE.read_text(encoding="utf-8"), UNINSTALL)
        self.assertIn("if not uninstaller.is_file():", source)
        self.assertIn("if result.returncode != 0:", source)
        self.assertIn("if install_dir.exists():", source)
        self.assertIn("self.app_state.pop", source)
        self.assertLess(source.index("if install_dir.exists():"), source.index("self.app_state.pop"))
        self.assertIn("except OSError as exc:", source)


if __name__ == "__main__":
    unittest.main()
