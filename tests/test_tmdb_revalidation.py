import ast
import csv
import os
import tempfile
import re
import unicodedata
import unittest
import urllib.parse
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
FUNCTIONS = {
    "tmdb_normalize_title",
    "tmdb_extract_year",
    "tmdb_title_is_relevant",
    "tmdb_candidate_rejection_reason",
    "tmdb_pending_revalidation_plan",
}


def load_helpers():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS
    ]
    found = {node.name for node in nodes}
    if found != FUNCTIONS:
        raise AssertionError(f"Missing TMDB helpers: {sorted(FUNCTIONS - found)}")
    namespace = {"re": re, "unicodedata": unicodedata}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace


HELPERS = load_helpers()


class TMDBPendingRevalidationTests(unittest.TestCase):
    def test_exact_title_and_compatible_year_are_kept(self):
        reason = HELPERS["tmdb_candidate_rejection_reason"](
            "Indiana Jones and the Dial of Destiny (2023)",
            "Indiana Jones and the Dial of Destiny",
            "2023-06-30",
        )
        self.assertEqual(reason, "")

    def test_making_of_documentary_is_rejected_as_title_mismatch(self):
        reason = HELPERS["tmdb_candidate_rejection_reason"](
            "Indiana Jones and the Dial of Destiny (2023)",
            "The Making of Indiana Jones and the Dial of Destiny",
            "2023-06-30",
        )
        self.assertIn("Title mismatch", reason)

    def test_two_year_difference_is_rejected_as_year_mismatch(self):
        reason = HELPERS["tmdb_candidate_rejection_reason"](
            "Indiana Jones and the Dial of Destiny (2023)",
            "Indiana Jones and the Dial of Destiny",
            "2021-06-30",
        )
        self.assertIn("Year mismatch", reason)

    def test_one_year_difference_is_kept(self):
        reason = HELPERS["tmdb_candidate_rejection_reason"](
            "Indiana Jones and the Dial of Destiny (2023)",
            "Indiana Jones and the Dial of Destiny",
            "2024-06-30",
        )
        self.assertEqual(reason, "")

    def test_plan_only_contains_invalid_pending_rows(self):
        rows = [
            {
                "SelectionStatus": "PENDING",
                "SearchTitle": "Indiana Jones and the Dial of Destiny (2023)",
                "GameVaultTitle": "Indiana Jones and the Dial of Destiny (2023)",
                "CandidateTitle": "The Making of Indiana Jones and the Dial of Destiny",
                "ReleaseDate": "2023-06-30",
            },
            {
                "SelectionStatus": "PENDING",
                "SearchTitle": "Flight Risk (2025)",
                "GameVaultTitle": "Flight Risk (2025)",
                "CandidateTitle": "Flight Risk",
                "ReleaseDate": "2025-01-24",
            },
            {
                "SelectionStatus": "SELECTED",
                "SearchTitle": "Example (2020)",
                "GameVaultTitle": "Example (2020)",
                "CandidateTitle": "Unrelated Title",
                "ReleaseDate": "2020-01-01",
            },
            {
                "SelectionStatus": "REJECTED",
                "SearchTitle": "Example (2020)",
                "GameVaultTitle": "Example (2020)",
                "CandidateTitle": "Another Unrelated Title",
                "ReleaseDate": "2020-01-01",
            },
        ]
        plan = HELPERS["tmdb_pending_revalidation_plan"](rows)
        self.assertEqual([item["index"] for item in plan], [0])
        self.assertIn("Title mismatch", plan[0]["reason"])

    def test_accented_and_unaccented_title_are_equivalent(self):
        reason = HELPERS["tmdb_candidate_rejection_reason"](
            "Joker Folie A Deux",
            "Joker: Folie à Deux",
            "2024-10-04",
        )
        self.assertEqual(reason, "")

    def test_accent_normalization_does_not_allow_unrelated_titles(self):
        relevant = HELPERS["tmdb_title_is_relevant"]
        self.assertFalse(
            relevant("Joker Folie A Deux", "Joker: Folie à Deux - Making Of", "2024-10-04")
        )

    def test_unknown_year_does_not_reject_exact_title(self):
        reason = HELPERS["tmdb_candidate_rejection_reason"](
            "Example Film (2020)",
            "Example Film",
            "",
        )
        self.assertEqual(reason, "")

    def test_planning_does_not_mutate_source_rows(self):
        rows = [{
            "SelectionStatus": "PENDING",
            "SearchTitle": "Wanted Film (2022)",
            "GameVaultTitle": "Wanted Film (2022)",
            "CandidateTitle": "Wrong Film",
            "ReleaseDate": "2022-01-01",
            "LocalImage": "Movies/candidate.jpg",
        }]
        before = [dict(row) for row in rows]
        HELPERS["tmdb_pending_revalidation_plan"](rows)
        self.assertEqual(rows, before)

    def test_empty_status_is_treated_as_pending(self):
        rows = [{
            "SelectionStatus": "",
            "SearchTitle": "Wanted Film (2022)",
            "GameVaultTitle": "Wanted Film (2022)",
            "CandidateTitle": "Wrong Film",
            "ReleaseDate": "2022-01-01",
        }]
        plan = HELPERS["tmdb_pending_revalidation_plan"](rows)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["index"], 0)


if __name__ == "__main__":
    unittest.main()



TGDB_SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
TGDB_FUNCTIONS = {
    "tgdb_normalize_title",
    "tgdb_platform_id",
    "tgdb_game_matches_item",
    "tgdb_read_review_records",
    "tgdb_write_csv_atomic",
    "tgdb_candidate_key",
    "tgdb_candidate_path",
    "tgdb_merge_review_records",
}
TGDB_FIELDS = (
    "GameVaultItemID", "MediaType", "GameVaultTitle", "GameVaultCategory",
    "SearchTitle", "PlatformID", "TheGamesDBGameID", "CandidateTitle",
    "ReleaseDate", "ArtworkFile", "CandidateImage", "SelectionStatus",
    "ReviewReason",
)


def load_tgdb_helpers():
    tree = ast.parse(TGDB_SOURCE.read_text(encoding="utf-8"))
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in TGDB_FUNCTIONS
    ]
    found = {node.name for node in nodes}
    if found != TGDB_FUNCTIONS:
        raise AssertionError(f"Missing TheGamesDB helpers: {sorted(TGDB_FUNCTIONS - found)}")

    namespace = {
        "Path": Path,
        "re": re,
        "csv": csv,
        "os": os,
        "tempfile": tempfile,
        "TGDB_REVIEW_FIELDS": TGDB_FIELDS,
        "TGDB_REVIEW_MANIFEST_FILE": None,
        "TGDB_CANDIDATE_DIR": None,
        "tgdb_valid_image": lambda path: Path(path).is_file(),
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(TGDB_SOURCE), "exec"), namespace)
    return namespace


class TheGamesDBPlatformMatchTests(unittest.TestCase):
    def test_xbox_360_search_rejects_same_title_on_ps3(self):
        item = {"title": "Adventure Island II", "category": "Xbox 360"}
        xbox = {"game_title": "Adventure Island II", "platform": "15"}
        ps3 = {"game_title": "Adventure Island II", "platform": "12"}
        self.assertTrue(HELPERS_TGDB["tgdb_game_matches_item"](item, xbox))
        self.assertFalse(HELPERS_TGDB["tgdb_game_matches_item"](item, ps3))

    def test_subtitle_or_regional_title_variant_is_not_a_match(self):
        item = {"title": "Adventure Island II", "category": "Xbox 360"}
        variant = {"game_title": "Adventure Island II: Lost in Time", "platform": "15"}
        self.assertFalse(HELPERS_TGDB["tgdb_game_matches_item"](item, variant))

    def test_unknown_platform_fails_closed(self):
        item = {"title": "Adventure Island II", "category": "Unknown Platform"}
        game = {"game_title": "Adventure Island II", "platform": "15"}
        self.assertFalse(HELPERS_TGDB["tgdb_game_matches_item"](item, game))


HELPERS_TGDB = load_tgdb_helpers()



class TheGamesDBCSVManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.manifest = self.root / "TheGamesDB-Artwork-Candidates.csv"
        self.candidate_dir = self.root / "Candidates"
        self.candidate_dir.mkdir()
        (self.candidate_dir / "candidate.jpg").write_bytes(b"test image placeholder")
        self.helpers = load_tgdb_helpers()
        self.helpers["TGDB_REVIEW_MANIFEST_FILE"] = self.manifest
        self.helpers["TGDB_CANDIDATE_DIR"] = self.candidate_dir
        self.record = {
            "GameVaultItemID": "x360-the-simpsons-game",
            "MediaType": "GAMES",
            "GameVaultTitle": "The Simpsons Game",
            "GameVaultCategory": "Xbox 360",
            "SearchTitle": "The Simpsons Game",
            "PlatformID": "15",
            "TheGamesDBGameID": "10925",
            "CandidateTitle": "The Simpsons Game",
            "ReleaseDate": "2007-10-30",
            "ArtworkFile": "boxart/front/10925-1.jpg",
            "CandidateImage": "candidate.jpg",
            "SelectionStatus": "PENDING",
            "ReviewReason": "",
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_writer_uses_real_crlf_record_separators(self):
        self.assertTrue(self.helpers["tgdb_write_csv_atomic"](
            self.manifest, [self.record], TGDB_FIELDS
        ))
        raw = self.manifest.read_bytes()
        self.assertEqual(raw.count(b"\r\n"), 2)
        self.assertNotIn(b"\\r\\n", raw)
        with self.manifest.open("r", encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["GameVaultTitle"], "The Simpsons Game")
        self.assertEqual(len(rows[0]), len(TGDB_FIELDS))

    def test_merge_and_read_round_trip_preserves_existing_decision(self):
        selected = dict(self.record, SelectionStatus="SELECTED")
        self.assertTrue(self.helpers["tgdb_merge_review_records"]([selected]))

        updated_candidate = dict(
            self.record,
            CandidateTitle="The Simpsons Game (Updated Metadata)",
            SelectionStatus="PENDING",
        )
        self.assertTrue(self.helpers["tgdb_merge_review_records"]([updated_candidate]))

        ok, rows = self.helpers["tgdb_read_review_records"]()
        self.assertTrue(ok)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["SelectionStatus"], "SELECTED")
        self.assertEqual(
            rows[0]["CandidateTitle"], "The Simpsons Game (Updated Metadata)"
        )



TGDB_RECOVERY_FUNCTIONS = {
    "tgdb_normalize_title",
    "tgdb_title_is_relevant",
    "tgdb_platform_id",
    "tgdb_game_matches_item",
    "tgdb_recovery_records_from_payload",
}


def load_tgdb_recovery_helper():
    tree = ast.parse(TGDB_SOURCE.read_text(encoding="utf-8"))
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in TGDB_RECOVERY_FUNCTIONS
    ]
    found = {node.name for node in nodes}
    if found != TGDB_RECOVERY_FUNCTIONS:
        raise AssertionError(
            f"Missing recovery helpers: {sorted(TGDB_RECOVERY_FUNCTIONS - found)}"
        )
    namespace = {
        "re": re,
        "difflib": __import__("difflib"),
        "Path": Path,
        "TGDB_REVIEW_FIELDS": TGDB_FIELDS,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(TGDB_SOURCE), "exec"), namespace)
    return namespace


class TheGamesDBCandidateRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.helpers = load_tgdb_recovery_helper()
        self.image = Path("10925-The-Simpsons-Game.jpg")
        self.targets = [{
            "id": "x360-the-simpsons-game",
            "title": "The Simpsons Game",
            "category": "Xbox 360",
            "system": "Xbox 360",
        }]
        self.payload = {
            "data": {
                "games": [{
                    "id": 10925,
                    "game_title": "The Simpsons Game",
                    "release_date": "2007-10-30",
                    "platform": 15,
                }]
            },
            "include": {
                "boxart": {
                    "data": {
                        "10925": [{
                            "type": "boxart",
                            "side": "front",
                            "filename": "boxart/front/10925-1.jpg",
                        }]
                    }
                }
            },
        }

    def test_rebuilds_record_from_existing_image_and_api_metadata(self):
        rows = self.helpers["tgdb_recovery_records_from_payload"](
            self.targets, [self.image], self.payload
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["GameVaultItemID"], "x360-the-simpsons-game")
        self.assertEqual(rows[0]["TheGamesDBGameID"], "10925")
        self.assertEqual(rows[0]["CandidateImage"], self.image.name)
        self.assertEqual(rows[0]["SelectionStatus"], "PENDING")

    def test_does_not_guess_when_title_matches_multiple_targets(self):
        ambiguous = self.targets + [{
            "id": "emu-other-the-simpsons-game",
            "title": "The Simpsons Game",
            "category": "Xbox 360",
            "system": "Xbox 360",
        }]
        rows = self.helpers["tgdb_recovery_records_from_payload"](
            ambiguous, [self.image], self.payload
        )
        self.assertEqual(rows, [])

    def test_rejects_filename_title_that_does_not_match_api_game_title(self):
        wrong_name = Path("10925-Another-Game.jpg")
        rows = self.helpers["tgdb_recovery_records_from_payload"](
            self.targets, [wrong_name], self.payload
        )
        self.assertEqual(rows, [])



ART_PROVIDER_SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
ART_PROVIDER_FUNCTIONS = {
    "artwork_provider_normalize_title",
    "libretro_base_title",
    "libretro_candidate_matches",
    "x360db_candidate_matches",
    "libretro_cdn_folder",
    "libretro_direct_candidate_entries",
}


def load_art_provider_helpers():
    tree = ast.parse(ART_PROVIDER_SOURCE.read_text(encoding="utf-8"))
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in ART_PROVIDER_FUNCTIONS
    ]
    found = {node.name for node in nodes}
    if found != ART_PROVIDER_FUNCTIONS:
        raise AssertionError(
            f"Missing artwork-provider helpers: {sorted(ART_PROVIDER_FUNCTIONS - found)}"
        )
    namespace = {
        "unicodedata": unicodedata,
        "re": re,
        "Path": Path,
        "urllib": urllib,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(ART_PROVIDER_SOURCE), "exec"), namespace)
    return namespace


class AdditionalArtworkProviderMatchingTests(unittest.TestCase):
    def setUp(self):
        self.helpers = load_art_provider_helpers()

    def test_libretro_exact_rom_filename_match(self):
        matches = self.helpers["libretro_candidate_matches"](
            {"title": "Contra (USA)"},
            [
                {"name": "Contra (USA).png", "type": "file", "download_url": "https://example.test/a.png"},
                {"name": "Contra Force (USA).png", "type": "file", "download_url": "https://example.test/b.png"},
            ],
        )
        self.assertEqual([row["name"] for row in matches], ["Contra (USA).png"])

    def test_libretro_allows_same_base_title_region_variant_for_review(self):
        matches = self.helpers["libretro_candidate_matches"](
            {"title": "Super Mario World (USA)"},
            [
                {"name": "Super Mario World (Europe).png", "type": "file"},
                {"name": "Super Mario World 2 (USA).png", "type": "file"},
            ],
        )
        self.assertEqual([row["name"] for row in matches], ["Super Mario World (Europe).png"])

    def test_libretro_rejects_unrelated_title(self):
        matches = self.helpers["libretro_candidate_matches"](
            {"title": "Contra"},
            [{"name": "Contra Force (USA).png", "type": "file"}],
        )
        self.assertEqual(matches, [])

    def test_x360db_requires_exact_normalized_title(self):
        matches = self.helpers["x360db_candidate_matches"](
            {"title": "The Simpsons Game"},
            [
                {"id": "58410ABC", "title": "The Simpsons Game", "boxart": "https://example.test/a.jpg"},
                {"id": "58410DEF", "title": "The Simpsons Game Demo", "boxart": "https://example.test/b.jpg"},
            ],
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["id"], "58410ABC")

    def test_x360db_rejects_missing_or_non_http_artwork(self):
        matches = self.helpers["x360db_candidate_matches"](
            {"title": "Example Game"},
            [
                {"id": "12345678", "title": "Example Game", "boxart": ""},
                {"id": "87654321", "title": "Example Game", "boxart": "file:///tmp/cover.jpg"},
            ],
        )
        self.assertEqual(matches, [])

    def test_provider_title_normalization_handles_accents_and_punctuation(self):
        normalize = self.helpers["artwork_provider_normalize_title"]
        self.assertEqual(normalize("Pokémon: Red Version"), normalize("Pokemon Red Version"))

    def test_inventory_routes_xbox_roms_and_pc_to_specialist_providers(self):
        source = ART_PROVIDER_SOURCE.read_text(encoding="utf-8")
        self.assertIn('if source == "Xbox 360" or system.casefold() == "xbox 360":', source)
        self.assertIn('if source == "ROMs" and system in LIBRETRO_SYSTEM_REPOS:', source)
        self.assertIn('return "GOG"', source)
        self.assertIn('tgdb_search_and_stage(item, item_errors)', source)
        self.assertIn("game_artwork_inventory_records(", source)
        self.assertIn("game_artwork_inventory_write(GAME_ARTWORK_INVENTORY_FILE, inventory)", source)

    def test_music_is_not_added_to_libretro_or_x360db_scan(self):
        source = ART_PROVIDER_SOURCE.read_text(encoding="utf-8")
        worker_start = source.index("    def _fetch_game_artwork_worker(self, group=None):")
        worker_end = source.index("    def start_fetch_media_artwork(self):", worker_start)
        worker = source[worker_start:worker_end]
        self.assertIn("tgdb_scan_allowed_game_targets()", worker)
        self.assertNotIn("build_music_groups", worker)
        self.assertNotIn("AUDIO_EXTENSIONS", worker)

    def test_new_providers_have_separate_manifests_and_approval_files(self):
        source = ART_PROVIDER_SOURCE.read_text(encoding="utf-8")
        for name in (
            "LIBRETRO_REVIEW_MANIFEST_FILE",
            "LIBRETRO_APPROVAL_FILE",
            "X360DB_REVIEW_MANIFEST_FILE",
            "X360DB_APPROVAL_FILE",
        ):
            self.assertIn(name, source)
        self.assertIn('provider_set_review_decision(provider, candidate, decision, reason)', source)


SCAN_BREAKDOWN_SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"


class GameArtworkScanBreakdownTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse(SCAN_BREAKDOWN_SOURCE.read_text(encoding="utf-8"))
        nodes = [
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "tgdb_game_target_breakdown"
        ]
        if len(nodes) != 1:
            raise AssertionError("Missing tgdb_game_target_breakdown helper")
        namespace = {}
        exec(
            compile(ast.Module(body=nodes, type_ignores=[]), str(SCAN_BREAKDOWN_SOURCE), "exec"),
            namespace,
        )
        self.breakdown = namespace["tgdb_game_target_breakdown"]

    def test_groups_storefronts_and_each_emulation_system(self):
        targets = [
            {"category": "Amazon", "title": "Amazon Game"},
            {"category": "GOG", "title": "GOG Game"},
            {"category": "GOG", "title": "Offline Installer"},
            {"category": "PS2", "system": "PS2", "title": "PS2 ROM"},
            {"category": "NES", "system": "NES", "title": "NES ROM"},
            {"category": "Xbox 360", "system": "Xbox 360", "title": "Xbox ROM"},
            {"category": "Emulation", "system": "", "title": "Unknown ROM"},
        ]
        self.assertEqual(
            self.breakdown(targets),
            {
                "Amazon": 1,
                "Emulation — NES": 1,
                "Emulation — PS2": 1,
                "Emulation — Unclassified": 1,
                "GOG": 2,
                "Xbox 360": 1,
            },
        )

    def test_empty_scan_returns_empty_breakdown(self):
        self.assertEqual(self.breakdown([]), {})


class LibretroCdnArtworkTests(unittest.TestCase):
    def setUp(self):
        self.helpers = load_art_provider_helpers()

    def test_repository_name_maps_to_public_cdn_folder(self):
        folder = self.helpers["libretro_cdn_folder"]
        self.assertEqual(
            folder("Nintendo_-_Nintendo_Entertainment_System"),
            "Nintendo - Nintendo Entertainment System",
        )
        self.assertEqual(
            folder("Sony_-_PlayStation_2"),
            "Sony - PlayStation 2",
        )

    def test_direct_candidate_uses_encoded_exact_title_and_cdn(self):
        candidates = self.helpers["libretro_direct_candidate_entries"](
            {"title": "Pokémon: Red Version"},
            "Nintendo_-_Game_Boy_Advance",
        )
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["name"], "Pokémon_ Red Version.png")
        self.assertTrue(
            candidates[0]["download_url"].startswith(
                "https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Boxarts/"
            )
        )
        self.assertIn("%C3%A9", candidates[0]["download_url"])

    def test_direct_candidate_skips_blank_titles(self):
        self.assertEqual(
            self.helpers["libretro_direct_candidate_entries"](
                {"title": " "}, "Nintendo_-_Game_Boy_Advance"
            ),
            [],
        )


ROM_DISCOVERY_SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
ROM_DISCOVERY_FUNCTIONS = {
    "rom_clean_title",
    "rom_group_key",
    "rom_file_groups",
    "rom_choose_primary_file",
    "scan_rom_system_directory",
}


def load_rom_discovery_helpers():
    tree = ast.parse(ROM_DISCOVERY_SOURCE.read_text(encoding="utf-8"))
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in ROM_DISCOVERY_FUNCTIONS
    ]
    found = {node.name for node in nodes}
    if found != ROM_DISCOVERY_FUNCTIONS:
        raise AssertionError(
            f"Missing ROM discovery helpers: {sorted(ROM_DISCOVERY_FUNCTIONS - found)}"
        )

    def ignored_folder(path):
        name = Path(path).name
        return (
            name.startswith("_")
            or name.startswith(".")
            or name.casefold() in {"system volume information", "$recycle.bin"}
        )

    namespace = {
        "re": re,
        "os": os,
        "Path": Path,
        "ROM_EXTENSIONS": {
            ".iso", ".chd", ".cso", ".rvz", ".gcz", ".wbfs", ".wad",
            ".nds", ".3ds", ".n64", ".z64", ".v64", ".sfc", ".smc", ".smd",
            ".nes", ".gba", ".gb", ".gbc", ".md", ".gen", ".bin",
            ".cue", ".zip", ".7z", ".gdi", ".cdi", ".gcm", ".pbp", ".xex",
        },
        "is_ignored_folder": ignored_folder,
        "ROM_COLLECTION_FOLDERS": {
            "battletoads", "bomberman", "castlevania", "contra", "donkey kong",
            "double dragon", "kunio-kun (mostly sports)", "mario", "mega man",
            "ninja gaiden", "play this game two player!", "racing", "sports",
            "tetris", "tmnt", "zapper", "zelda",
        },
        "artwork_provider_normalize_title": lambda value: re.sub(
            r"[^a-z0-9]+", " ", str(value or "").casefold()
        ).strip(),
    }
    exec(
        compile(ast.Module(body=nodes, type_ignores=[]), str(ROM_DISCOVERY_SOURCE), "exec"),
        namespace,
    )
    return namespace


class ROMDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.helpers = load_rom_discovery_helpers()
        self.scan = self.helpers["scan_rom_system_directory"]

    def tearDown(self):
        self.temp_dir.cleanup()

    def make_file(self, relative, content=b"rom"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def test_recursively_discovers_game_inside_named_folder(self):
        rom = self.make_file(
            "PS2/Grand Theft Auto - San Andreas/Grand Theft Auto - San Andreas (USA).chd"
        )
        items = self.scan(self.root / "PS2", "PS2")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Grand Theft Auto - San Andreas")
        self.assertEqual(items[0]["rom_path"], str(rom))
        self.assertEqual(items[0]["launch_action"], "PLAY")
        self.assertEqual(items[0]["source_path"], str(rom.parent))
        self.assertEqual(items[0]["id"], "emu-ps2-grand-theft-auto-san-andreas-usa")
        self.assertEqual(items[0]["artwork_key"], "ps2:grand-theft-auto-san-andreas")

    def test_groups_xbox_multidisc_folder_as_one_game(self):
        disc1 = self.make_file("Xbox/Max Payne 3/Disc 1/Max Payne 3 Disc 1.iso")
        disc2 = self.make_file("Xbox/Max Payne 3/Disc 2/Max Payne 3 Disc 2.iso")
        items = self.scan(self.root / "Xbox", "Xbox 360", extensions={".iso", ".xex"})
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Max Payne 3")
        self.assertEqual(set(items[0]["rom_paths"]), {str(disc1), str(disc2)})
        self.assertEqual(items[0]["rom_path"], str(disc1))

    def test_groups_named_disc_subfolders_as_one_game(self):
        disc1 = self.make_file(
            "Xbox/Max Payne 3/Max Payne 3 Disc 1/Max Payne 3 Disc 1.iso"
        )
        disc2 = self.make_file(
            "Xbox/Max Payne 3/Max Payne 3 Disc 2/Max Payne 3 Disc 2.iso"
        )
        items = self.scan(
            self.root / "Xbox", "Xbox 360", extensions={".iso", ".xex"}
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Max Payne 3")
        self.assertEqual(items[0]["rom_path"], str(disc1))
        self.assertEqual(set(items[0]["rom_paths"]), {str(disc1), str(disc2)})

    def test_uses_named_game_folder_for_multiple_rom_formats(self):
        zip_rom = self.make_file(
            "MD/Super Street Fighter II - The New Challengers/md16jieba.zip"
        )
        smd_rom = self.make_file(
            "MD/Super Street Fighter II - The New Challengers/"
            "Super Street Fighter II - The New Challengers.smd"
        )
        items = self.scan(self.root / "MD", "MD")
        matches = [
            item for item in items
            if item["title"] == "Super Street Fighter II - The New Challengers"
        ]
        self.assertEqual(len(matches), 1)
        self.assertEqual(set(matches[0]["rom_paths"]), {str(zip_rom), str(smd_rom)})

    def test_keeps_distinct_games_separate_in_one_named_folder(self):
        first = self.make_file("MD/Mixed Folder/First Game.zip")
        second = self.make_file("MD/Mixed Folder/Second Game.smd")
        items = self.scan(self.root / "MD", "MD")
        self.assertEqual(
            {item["title"] for item in items},
            {"First Game", "Second Game"},
        )
        self.assertEqual(len(items), 2)
        self.assertEqual(
            {path for item in items for path in item["rom_paths"]},
            {str(first), str(second)},
        )

    def test_groups_multitrack_psx_game_and_uses_cue_as_launch_descriptor(self):
        track1 = self.make_file(
            "PSX/Brain Lara Cricket/Brian Lara Cricket (Europe) (Track 1).bin"
        )
        track2 = self.make_file(
            "PSX/Brain Lara Cricket/Brian Lara Cricket (Europe) (Track 2).bin"
        )
        cue = self.make_file(
            "PSX/Brain Lara Cricket/Brian Lara Cricket (Europe).cue"
        )
        items = self.scan(self.root / "PSX", "PSX")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Brian Lara Cricket")
        self.assertEqual(items[0]["rom_path"], str(cue))
        self.assertEqual(set(items[0]["rom_paths"]), {str(track1), str(track2), str(cue)})

    def test_keeps_existing_collection_folder_and_lists_each_game(self):
        self.make_file("NES/Mario/Super Mario Bros. (USA).nes")
        self.make_file("NES/Mario/Super Mario Bros. 2 (USA).nes")
        items = self.scan(self.root / "NES", "NES")
        self.assertEqual(
            {item["title"] for item in items},
            {"Super Mario Bros.", "Super Mario Bros. 2"},
        )
        self.assertEqual(len(items), 2)

    def test_skips_psp_data_folder_and_bios_directory(self):
        game = self.make_file("PSP/Patched Game (USA).iso")
        self.make_file("PSP/PSP/SAVEDATA/ignore.iso")
        self.make_file("PSP/Bios/should-not-be-a-game.bin")
        items = self.scan(self.root / "PSP", "PSP")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Patched Game")
        self.assertEqual(items[0]["rom_path"], str(game))

    def test_ignores_save_state_files_and_unrecognised_extensions(self):
        self.make_file("SNES/Aladdin/Aladdin (USA).zip")
        self.make_file("SNES/Aladdin/Aladdin (USA).0A.frz")
        self.make_file("SNES/Aladdin/Aladdin (USA).srm")
        self.make_file("SNES/Aladdin/readme.txt")
        items = self.scan(self.root / "SNES", "SNES")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Aladdin")
        self.assertEqual(len(items[0]["rom_paths"]), 1)

    def test_loose_roms_in_system_root_are_discovered(self):
        self.make_file("MD/Aladdin (USA).zip")
        self.make_file("MD/Mortal Kombat II (World).zip")
        items = self.scan(self.root / "MD", "MD")
        self.assertEqual(
            {item["title"] for item in items},
            {"Aladdin", "Mortal Kombat II"},
        )



    def test_generic_default_xex_names_do_not_merge_different_games(self):
        self.make_file("Xbox/Halo 3/default.xex")
        self.make_file("Xbox/Gears of War/default.xex")
        items = self.scan(self.root / "Xbox", "Xbox 360", extensions={".iso", ".xex"})
        self.assertEqual(
            {item["title"] for item in items},
            {"Halo 3", "Gears of War"},
        )
        self.assertEqual(len({item["id"] for item in items}), 2)

    def test_additional_disc_image_formats_are_supported(self):
        self.make_file("DC/Sonic Adventure/Sonic Adventure.cdi")
        items = self.scan(self.root / "DC", "DC")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Sonic Adventure")

    def test_rom_clean_title_removes_disc_and_region_suffixes(self):
        clean = self.helpers["rom_clean_title"]
        self.assertEqual(clean("Max Payne 3 Disc 2"), "Max Payne 3")
        self.assertEqual(clean("Aladdin (USA)"), "Aladdin")
        self.assertEqual(
            clean("God of War - Chains of Olympus (Europe) (En,Fr,De,Es,It) (PSN)"),
            "God of War - Chains of Olympus",
        )
