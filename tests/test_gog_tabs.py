"""Static regression tests for the GOG Play/Install tab separation."""
import ast
from pathlib import Path
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
TEXT = SOURCE.read_text(encoding="utf-8")
TREE = ast.parse(TEXT)
CLASS = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and n.name == "PortableStorefrontHub")
METHODS = {n.name: n for n in CLASS.body if isinstance(n, ast.FunctionDef)}


def method_source(name):
    return ast.get_source_segment(TEXT, METHODS[name])


class GOGTabsTests(unittest.TestCase):
    def test_play_and_install_controls_exist(self):
        self.assertIn('("▶ Play", "play")', TEXT)
        self.assertIn('("⬇ Install", "install")', TEXT)
        self.assertIn('self.gog_view = "play"', TEXT)

    def test_tab_filter_is_mode_specific(self):
        source = method_source("apply_filter_and_draw")
        self.assertIn('if self.active_filter == "GOG":', source)
        self.assertIn('"direct_hdd" if self.gog_view == "play" else "install_host"', source)

    def test_counts_come_from_catalog(self):
        source = method_source("_update_gog_controls")
        self.assertIn("for item in self.catalog", source)
        self.assertIn('item.get("mode") == "direct_hdd"', source)
        self.assertIn('item.get("mode") == "install_host"', source)

    def test_tab_selection_preserved_when_switching_sections(self):
        source = method_source("set_filter")
        self.assertIn('if key == "GOG":', source)
        self.assertIn("self.gog_nav_frame.pack(", source)
        self.assertNotIn('self.gog_view = "play"', source)

    def test_install_tab_always_runs_original_interactive_installer(self):
        self.assertIn('if mode == "install_host":', TEXT)
        self.assertIn('"⬇ Run Installer"', TEXT)
        self.assertIn('"run_installer"', method_source("_on_canvas_click"))
        launcher = method_source("start_install_gog")
        self.assertIn("subprocess.Popen([str(installer)], cwd=str(folder))", launcher)
        self.assertNotIn("/VERYSILENT", launcher)
        self.assertNotIn("/DIR=", launcher)
        self.assertNotIn("self.save_app_state()", launcher)
        self.assertNotIn("restore_saves_to_host", launcher)

    def test_new_portable_folders_are_not_whitelisted(self):
        source = method_source("build_full_catalog")
        self.assertNotIn('if title not in PORTABLE_GAME_EXES["GOG"]:', source)
        self.assertIn('gid = f"gog-portable-', source)

    def test_executable_selection_and_correction_are_available(self):
        self.assertIn("def detect_gog_executable(", TEXT)
        self.assertIn("def gog_game_executable(", TEXT)
        self.assertIn('"Select Game EXE"', TEXT)
        self.assertIn('"Change Game EXE..."', TEXT)
        selection = method_source("select_gog_executable")
        self.assertIn("filedialog.askopenfilename(", selection)
        self.assertIn("relative_to(folder.resolve())", selection)
        self.assertIn('previous["executable"] = str(relative)', selection)
        self.assertIn("self.save_app_state()", selection)

    def test_gog_launch_prioritizes_selected_exe(self):
        source = method_source("_launch_and_watch_worker")
        self.assertIn("gog_game_executable(game, self.app_state)", source)
        self.assertIn("exe_path.relative_to(play_dir.resolve())", source)
        self.assertIn("self.select_gog_executable(game)", source)

    def test_installer_and_portable_entries_have_separate_ids(self):
        source = method_source("build_full_catalog")
        self.assertIn('gid = f"gog-install-', source)
        self.assertIn('gid = f"gog-portable-', source)


if __name__ == "__main__":
    unittest.main()
