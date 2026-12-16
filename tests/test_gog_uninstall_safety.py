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


    def _run_isolated_uninstall(self, install_dir, *, returncode=None, remove_folder=False):
        """Execute the real method body against a disposable directory, without GUI startup."""
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import Mock
        from unittest.mock import patch

        function = ast.FunctionDef(
            name="uninstall_gog",
            args=UNINSTALL.args,
            body=UNINSTALL.body,
            decorator_list=[],
        )
        ast.fix_missing_locations(function)
        mock_messagebox = SimpleNamespace(
            askyesno=Mock(return_value=True),
            showerror=Mock(),
            showwarning=Mock(),
        )
        process = Mock()
        process.returncode = returncode
        def fake_run(args, **kwargs):
            if remove_folder:
                import shutil
                shutil.rmtree(install_dir)
            return process
        namespace = {
            "Path": Path,
            "messagebox": mock_messagebox,
            "subprocess": SimpleNamespace(run=Mock(side_effect=fake_run)),
            "HDD_ROOT": Path(tempfile.gettempdir()),
        }
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(SOURCE), "exec"), namespace)
        hub = SimpleNamespace(
            app_state={"test-game": {"installed": True}},
            backup_saves_to_hdd=Mock(),
            set_status=Mock(),
            save_app_state=Mock(),
            schedule_redraw=Mock(),
        )
        game = {"id": "test-game", "title": "Disposable Test", "play_dir": str(install_dir)}
        namespace["uninstall_gog"](hub, game)
        return hub, mock_messagebox, namespace["subprocess"].run

    def test_missing_uninstaller_preserves_files_and_state(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            install_dir = Path(tmp) / "game"
            install_dir.mkdir()
            marker = install_dir / "KEEP-ME.txt"
            marker.write_text("do not delete")
            hub, dialogs, run = self._run_isolated_uninstall(install_dir)
            self.assertEqual(marker.read_text(), "do not delete")
            self.assertIn("test-game", hub.app_state)
            run.assert_not_called()
            hub.save_app_state.assert_not_called()
            dialogs.showerror.assert_called_once()

    def test_failed_uninstaller_preserves_files_and_state(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            install_dir = Path(tmp) / "game"
            install_dir.mkdir()
            (install_dir / "unins000.exe").write_text("dummy, never executed")
            marker = install_dir / "KEEP-ME.txt"
            marker.write_text("do not delete")
            hub, dialogs, run = self._run_isolated_uninstall(install_dir, returncode=7)
            self.assertEqual(marker.read_text(), "do not delete")
            self.assertIn("test-game", hub.app_state)
            run.assert_called_once()
            hub.save_app_state.assert_not_called()
            dialogs.showerror.assert_called_once()

    def test_success_with_remaining_folder_preserves_files_and_state(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            install_dir = Path(tmp) / "game"
            install_dir.mkdir()
            (install_dir / "unins000.exe").write_text("dummy, never executed")
            marker = install_dir / "KEEP-ME.txt"
            marker.write_text("do not delete")
            hub, dialogs, run = self._run_isolated_uninstall(install_dir, returncode=0)
            self.assertEqual(marker.read_text(), "do not delete")
            self.assertIn("test-game", hub.app_state)
            hub.save_app_state.assert_not_called()
            dialogs.showwarning.assert_called_once()

    def test_success_with_removed_folder_clears_only_game_state(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            install_dir = Path(tmp) / "game"
            install_dir.mkdir()
            (install_dir / "unins000.exe").write_text("dummy, never executed")
            hub, dialogs, run = self._run_isolated_uninstall(
                install_dir, returncode=0, remove_folder=True
            )
            self.assertFalse(install_dir.exists())
            self.assertNotIn("test-game", hub.app_state)
            hub.save_app_state.assert_called_once()
            hub.schedule_redraw.assert_called_once()

if __name__ == "__main__":
    unittest.main()
