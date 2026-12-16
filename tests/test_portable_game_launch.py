"""Regression checks for verified HDD game launch configuration."""
import ast
from pathlib import Path
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
TREE = ast.parse(SOURCE.read_text(encoding="utf-8"))
NODES = {node.name: node for node in TREE.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
MAPPINGS = next(node for node in TREE.body if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "PORTABLE_GAME_EXES" for t in node.targets))
GAME_MAP = ast.literal_eval(MAPPINGS.value)


class PortableLaunchTests(unittest.TestCase):
    def test_all_verified_game_mappings_present(self):
        self.assertEqual(len(GAME_MAP["Amazon"]), 11)
        self.assertEqual(len(GAME_MAP["GOG"]), 7)

    def test_caravan_uses_shipping_executable(self):
        self.assertEqual(GAME_MAP["Amazon"]["Caravan SandWitch"],
                         r"CaravanSandWitch\Binaries\Win64\CaravanSandWitch-Win64-Shipping.exe")

    def test_verified_paths_are_relative(self):
        for group in GAME_MAP.values():
            for path in group.values():
                self.assertFalse(Path(path).is_absolute())
                self.assertFalse(":" in path)
                self.assertTrue(path.lower().endswith(".exe"))

    def test_portable_launcher_has_no_shortcut_fallback(self):
        src = ast.get_source_segment(SOURCE.read_text(encoding="utf-8"), NODES["PortableStorefrontHub"])
        worker = src[src.index("def _launch_and_watch_worker"):src.index("def uninstall_gog")]
        self.assertIn("portable_direct_executable(game, self.app_state)", worker)
        self.assertNotIn("resolve_portable_lnk(", worker)
        self.assertNotIn("guess_main_exe(", worker)
        self.assertNotIn("os.startfile(str(exe_path))", worker)
        self.assertIn("PCStore=NoStore", worker)


if __name__ == "__main__":
    unittest.main()
