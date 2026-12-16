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


    def test_library_scan_button_refreshes_catalog_without_restart(self):
        hub = NODES["PortableStorefrontHub"]
        methods = {node.name: node for node in hub.body if isinstance(node, ast.FunctionDef)}
        scan = ast.get_source_segment(SOURCE.read_text(encoding="utf-8"), methods["rescan_all"])
        ui = ast.get_source_segment(SOURCE.read_text(encoding="utf-8"), methods["build_ui"])
        self.assertIn("command=self.rescan_all", ui)
        self.assertIn("self.catalog = self.build_full_catalog()", scan)
        self.assertIn("self.apply_filter_and_draw()", scan)

    def test_portable_catalog_scans_gog_and_amazon_folders_each_refresh(self):
        hub = NODES["PortableStorefrontHub"]
        method = next(node for node in hub.body if isinstance(node, ast.FunctionDef) and node.name == "build_full_catalog")
        source = ast.get_source_segment(SOURCE.read_text(encoding="utf-8"), method)
        self.assertIn('HDD_GAMES / "GOG"', source)
        self.assertIn('HDD_GAMES / "Amazon Games" / "Library"', source)
        self.assertIn("sorted(gog_portable_dir.iterdir())", source)
        self.assertIn("sorted(amz_dir.iterdir())", source)
        self.assertIn('"mode": "direct_hdd"', source)

    def test_library_refresh_preserves_manual_executable_state(self):
        hub = NODES["PortableStorefrontHub"]
        method = next(node for node in hub.body if isinstance(node, ast.FunctionDef) and node.name == "rescan_all")
        source = ast.get_source_segment(SOURCE.read_text(encoding="utf-8"), method)
        self.assertNotIn("self.app_state.clear(", source)
        self.assertNotIn("self.app_state = {}", source)
        self.assertNotIn("self.app_state.pop(", source)
        self.assertIn("newly_detected", source)

    def test_launch_worker_queues_ui_operations(self):
        hub = NODES["PortableStorefrontHub"]
        methods = {node.name: node for node in hub.body if isinstance(node, ast.FunctionDef)}
        source = SOURCE.read_text(encoding="utf-8")
        worker = ast.get_source_segment(source, methods["_launch_and_watch_worker"])
        status = ast.get_source_segment(source, methods["set_status"])
        dispatch = ast.get_source_segment(source, methods["_dispatch_ui"])
        drain = ast.get_source_segment(source, methods["_drain_ui_dispatch_queue"])
        self.assertIn("self._dispatch_ui(lambda: self.select_launch_file(game))", worker)
        self.assertIn('self._dispatch_ui(lambda error=str(exc): messagebox.showerror(', worker)
        self.assertNotIn("self.after(", worker)
        self.assertIn("self._dispatch_ui(", status)
        self.assertIn("self._ui_dispatch_queue.put(callback)", dispatch)
        self.assertIn("self._ui_dispatch_queue.get_nowait()", drain)
        self.assertIn("callback()", drain)

if __name__ == "__main__":
    unittest.main()
