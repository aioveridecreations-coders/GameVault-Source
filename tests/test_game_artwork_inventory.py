import ast
import hashlib
import re
import tempfile
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
HELPERS = {
    "game_artwork_inventory_records",
}


def load_inventory_builder():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in HELPERS
    ]
    if {node.name for node in nodes} != HELPERS:
        raise AssertionError("Game artwork inventory helper is missing")

    def normalize(value):
        return re.sub(r"\\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(value).casefold())).strip()

    namespace = {
        "Path": Path,
        "hashlib": hashlib,
        "artwork_provider_normalize_title": normalize,
        "tgdb_platform_id": lambda item: 1 if item.get("category") in ("Amazon", "GOG", "PC Mod") else None,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace["game_artwork_inventory_records"]


class GameArtworkInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.roots = {
            "Amazon": base / "Games" / "Amazon Games",
            "ROMs": base / "Games" / "Emulation" / "ROMs",
            "The Simpsons Hit and Run": base / "Games" / "Emulation" / "The Simpsons Hit and Run",
            "Xbox 360": base / "Games" / "Emulation" / "Xbox 360" / "Xbox 360 ISO",
            "GOG": base / "Games" / "GOG",
            "GOG Offline Installer": base / "Games" / "GOG Offline Installer",
        }
        for root in self.roots.values():
            root.mkdir(parents=True, exist_ok=True)
        self.build = load_inventory_builder()

    def tearDown(self):
        self.temp.cleanup()

    def test_includes_only_the_six_approved_source_roots(self):
        rows = self.build([
            {"id": "amz-a", "title": "Amazon Game", "category": "Amazon",
             "folder_path": str(self.roots["Amazon"] / "Amazon Game")},
            {"id": "outside", "title": "Not Allowed", "category": "GOG",
             "folder_path": str(Path(self.temp.name) / "Other" / "Not Allowed")},
        ], self.roots)
        self.assertEqual([row["GameVaultItemID"] for row in rows], ["amz-a"])
        self.assertEqual(rows[0]["Source"], "Amazon")

    def test_keeps_gog_play_and_offline_installer_as_separate_items(self):
        title = "Example Game"
        rows = self.build([
            {"id": "gog-play-example-game", "title": title, "category": "GOG",
             "folder_path": str(self.roots["GOG"] / title), "launch_action": "PLAY"},
            {"id": "gog-install-example-game", "title": title, "category": "GOG",
             "folder_path": str(self.roots["GOG Offline Installer"] / title),
             "launch_action": "INSTALL"},
        ], self.roots)
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["LaunchAction"] for row in rows}, {"PLAY", "INSTALL"})
        self.assertEqual({row["ArtworkProvider"] for row in rows}, {"TheGamesDB"})
        self.assertEqual(len({row["ArtworkIdentity"] for row in rows}), 1)

    def test_gog_approval_identity_is_shared_by_play_and_install_rows(self):
        title = "Example Game"
        rows = self.build([
            {"id": "gog-play-example-game", "title": title, "category": "GOG",
             "folder_path": str(self.roots["GOG"] / title), "launch_action": "PLAY"},
            {"id": "gog-install-example-game", "title": title, "category": "GOG",
             "folder_path": str(self.roots["GOG Offline Installer"] / title),
             "launch_action": "INSTALL"},
        ], self.roots, {"TheGamesDB|gog|example game"})
        self.assertEqual({row["ArtworkStatus"] for row in rows}, {"APPROVED"})

    def test_rom_items_use_libretro_and_preserve_existing_rom_identity(self):
        folder = self.roots["ROMs"] / "PS2" / "Max Payne 3"
        rows = self.build([
            {"id": "emu-ps2-max-payne-3", "title": "Max Payne 3",
             "category": "PS2", "system": "PS2", "folder_path": str(folder)},
        ], self.roots)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["ArtworkProvider"], "Libretro")
        self.assertEqual(rows[0]["Platform"], "PS2")
        self.assertEqual(rows[0]["GameVaultItemID"], "emu-ps2-max-payne-3")

    def test_xbox_360_uses_x360db(self):
        folder = self.roots["Xbox 360"] / "Halo 3"
        rows = self.build([
            {"id": "x360-halo-3", "title": "Halo 3", "category": "Xbox 360",
             "system": "Xbox 360", "folder_path": str(folder)},
        ], self.roots)
        self.assertEqual(rows[0]["ArtworkProvider"], "x360db")
        self.assertEqual(rows[0]["Platform"], "Xbox 360")

    def test_simpsons_folder_uses_thegamesdb(self):
        folder = self.roots["The Simpsons Hit and Run"]
        rows = self.build([
            {"id": "pc-simpsons-hit-and-run", "title": "The Simpsons: Hit & Run",
             "category": "PC Mod", "folder_path": str(folder)},
        ], self.roots)
        self.assertEqual(rows[0]["Source"], "The Simpsons Hit and Run")
        self.assertEqual(rows[0]["ArtworkProvider"], "TheGamesDB")

    def test_approved_status_is_derived_from_explicit_approval_ids(self):
        folder = self.roots["Amazon"] / "Already Approved"
        rows = self.build([
            {"id": "amz-approved", "title": "Already Approved", "category": "Amazon",
             "folder_path": str(folder)},
            {"id": "amz-pending", "title": "Pending", "category": "Amazon",
             "folder_path": str(self.roots["Amazon"] / "Pending")},
        ], self.roots, {"amz-approved"})
        statuses = {row["GameVaultItemID"]: row["ArtworkStatus"] for row in rows}
        self.assertEqual(statuses, {"amz-approved": "APPROVED", "amz-pending": "PENDING"})

    def test_ignores_non_game_catalogue_items(self):
        rows = self.build([
            {"id": "movie-1", "title": "Movie", "kind": "media",
             "folder_path": str(self.roots["Amazon"] / "Movie")},
        ], self.roots)
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
