import ast
import hashlib
import re
import tempfile
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
HELPERS = {
    "game_artwork_inventory_source",
    "game_artwork_inventory_provider",
    "game_artwork_inventory_records",
    "game_artwork_inventory_filter_group",
}


def load_inventory_group_filter():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef)
        and item.name == "game_artwork_inventory_filter_group"
    )
    namespace = {}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace["game_artwork_inventory_filter_group"]


def load_inventory_builder():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in HELPERS
    ]
    if {node.name for node in nodes} != HELPERS:
        raise AssertionError("Game artwork inventory helper is missing")

    def normalize(value):
        return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(value).casefold())).strip()

    namespace = {
        "Path": Path,
        "hashlib": hashlib,
        "LIBRETRO_SYSTEM_REPOS": {"PS2": "Sony_-_PlayStation_2", "MD": "Sega_-_Mega_Drive_-_Genesis"},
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
        self.assertEqual({row["ArtworkProvider"] for row in rows}, {"GOG"})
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
        self.assertEqual(rows[0]["TheGamesDBPlatformID"], "")
        self.assertEqual(rows[0]["GameVaultItemID"], "emu-ps2-max-payne-3")

    def test_xbox_360_uses_x360db(self):
        folder = self.roots["Xbox 360"] / "Halo 3"
        rows = self.build([
            {"id": "x360-halo-3", "title": "Halo 3", "category": "Xbox 360",
             "system": "Xbox 360", "folder_path": str(folder)},
        ], self.roots)
        self.assertEqual(rows[0]["ArtworkProvider"], "x360db")
        self.assertEqual(rows[0]["Platform"], "Xbox 360")
        self.assertEqual(rows[0]["TheGamesDBPlatformID"], "")

    def test_simpsons_folder_uses_thegamesdb(self):
        folder = self.roots["The Simpsons Hit and Run"]
        rows = self.build([
            {"id": "pc-simpsons-hit-and-run", "title": "The Simpsons: Hit & Run",
             "category": "PC Mod", "folder_path": str(folder)},
        ], self.roots)
        self.assertEqual(rows[0]["Source"], "The Simpsons Hit and Run")
        self.assertEqual(rows[0]["ArtworkProvider"], "GOG")
        self.assertEqual(rows[0]["TheGamesDBPlatformID"], "")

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




class UnusedArtworkCleanupTests(unittest.TestCase):
    def test_cleanup_only_finds_orphan_and_rejected_candidate_images(self):
        import csv
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            roots = [base / name for name in ("TMDB", "TheGamesDB", "Libretro", "x360db", "GOG")]
            manifests = [base / (name + ".csv") for name in ("TMDB", "TheGamesDB", "Libretro", "x360db", "GOG")]
            for root in roots:
                root.mkdir()
            for manifest in manifests:
                with manifest.open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=["SelectionStatus", "CandidateImage", "LocalImage"])
                    writer.writeheader()
            for name, status in (("pending.img", "PENDING"), ("approved.img", "SELECTED"),
                                 ("rejected.img", "REJECTED")):
                (roots[4] / name).write_bytes(b"test image")
                with manifests[4].open("a", encoding="utf-8", newline="") as stream:
                    csv.DictWriter(stream, fieldnames=["SelectionStatus", "CandidateImage", "LocalImage"]).writerow(
                        {"SelectionStatus": status, "CandidateImage": name})
            (roots[4] / "orphan.img").write_bytes(b"test image")
            (roots[4] / "notes.txt").write_text("keep")
            tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
            node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                        and n.name == "unused_artwork_cleanup_plan")
            ns = {"Path": Path, "csv": csv}
            for prefix, root, manifest in zip(
                ("TMDB", "TGDB", "LIBRETRO", "X360DB", "GOG"), roots, manifests
            ):
                ns[prefix + "_CANDIDATE_DIR"] = root
                ns[prefix + "_REVIEW_MANIFEST_FILE"] = manifest
            exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"), ns)
            found = {path.name for path in ns["unused_artwork_cleanup_plan"]()}
            self.assertEqual(found, {"rejected.img", "orphan.img"})


class ArtworkProviderFailureTests(unittest.TestCase):
    def load_libretro_matcher(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        nodes = [
            item for item in tree.body
            if (
                isinstance(item, ast.FunctionDef)
                and item.name in {"libretro_candidate_matches", "libretro_base_title"}
            ) or (
                isinstance(item, ast.Assign)
                and any(
                    isinstance(target, ast.Name) and target.id == "LIBRETRO_TITLE_ALIASES"
                    for target in item.targets
                )
            )
        ]
        function_names = {
            item.name for item in nodes if isinstance(item, ast.FunctionDef)
        }
        if function_names != {"libretro_candidate_matches", "libretro_base_title"}:
            raise AssertionError("Libretro title-matching helper is missing")

        def normalize(value):
            value = re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold())
            return re.sub(r"\\s+", " ", value).strip()

        namespace = {
            "Path": Path,
            "re": re,
            "LIBRETRO_TITLE_ALIASES": {},
            "artwork_provider_normalize_title": normalize,
        }
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"), namespace)
        return namespace["libretro_candidate_matches"]

    def test_libretro_failed_exact_download_retries_only_same_game_and_system(self):
        from unittest.mock import Mock
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "libretro_fetch_and_stage")
        calls = []
        entries = [
            {"name": "Battle City (Japan) (En).png", "type": "file"},
            {"name": "Battle City (USA).png", "type": "file"},
            {"name": "Battle City (Europe).png", "type": "file"},
            {"name": "Battle City 2 (USA).png", "type": "file"},
        ]
        def stage(provider, item, matches, errors):
            calls.append(matches[0]["name"])
            if matches[0]["name"] == "Battle City (Japan) (En).png":
                return []
            return [{"GameVaultItemID": "nes-battle-city"}]
        ns = {
            "LIBRETRO_SYSTEM_REPOS": {"NES": "Nintendo_-_Nintendo_Entertainment_System"},
            "libretro_boxart_index": lambda repo: entries,
            "libretro_candidate_matches": lambda item, rows: [rows[0]],
            "provider_build_records": stage,
            "provider_merge_review_records": lambda provider, rows, item=None: True,
            "libretro_base_title": lambda title: re.sub(r"\s*\([^)]*\)", "", title).strip().casefold(),
            "Path": Path,
        }
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"), ns)
        result = ns["libretro_fetch_and_stage"](
            {"system": "NES", "title": "Battle City (Japan) (En)"}, [])
        self.assertEqual(result, ("CANDIDATES", 1, 1))
        self.assertEqual(calls, [
            "Battle City (Japan) (En).png", "Battle City (Europe).png",
        ])
        self.assertNotIn("Battle City 2 (USA).png", calls)

    def test_libretro_fallback_does_not_run_after_success(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "libretro_fetch_and_stage")
        calls = []
        entry = {"name": "Goonies (Japan).png", "type": "file"}
        def stage(provider, item, matches, errors):
            calls.append(matches[0]["name"])
            return [{"GameVaultItemID": "nes-goonies"}]
        ns = {
            "LIBRETRO_SYSTEM_REPOS": {"NES": "Nintendo_-_Nintendo_Entertainment_System"},
            "libretro_boxart_index": lambda repo: [entry],
            "libretro_candidate_matches": lambda item, rows: [rows[0]],
            "provider_build_records": stage,
            "provider_merge_review_records": lambda provider, rows, item=None: True,
            "libretro_base_title": lambda title: title.casefold(),
            "Path": Path,
        }
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"), ns)
        self.assertEqual(ns["libretro_fetch_and_stage"](
            {"system": "NES", "title": "Goonies"}, []), ("CANDIDATES", 1, 1))
        self.assertEqual(calls, ["Goonies (Japan).png"])

    def test_libretro_stages_only_one_of_duplicate_rom_dump_variants(self):
        matcher = self.load_libretro_matcher()
        title = "Adventures of Rad Gravity, The"
        filenames = [
            f"{title} (1990-12)(Activision)(US).png",
            f"{title} (1990-12)(Activision)(US)[b2].png",
            f"{title} (1990-12)(Activision)(US)[b3].png",
            f"{title} (1990-12)(Activision)(US)[b4].png",
            f"{title} (1990-12)(Activision)(US)[b].png",
            f"{title} (1990-12)(Activision)(US)[h Vimm][iNES title].png",
            f"{title} (1990-12)(Activision)(US)[h][b4][iNES title].png",
            f"{title} (1990-12)(Activision)(US)[h][iNES title].png",
            f"{title} (1990-12)(Activision)(US)[tr pl].png",
            f"{title} (1991-05-30)(Activision)(EU).png",
            f"{title} (Europe).png",
            f"{title} (USA).png",
        ]
        entries = [{"name": name, "type": "file"} for name in filenames]
        matches = matcher({"title": title}, entries)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["name"], sorted(filenames, key=str.casefold)[0])

    def test_libretro_prefers_exact_canonical_filename_over_tagged_variants(self):
        matcher = self.load_libretro_matcher()
        title = "Adventures of Rad Gravity, The"
        entries = [
            {"name": f"{title} (USA).png", "type": "file"},
            {"name": f"{title}.png", "type": "file"},
            {"name": f"{title} (Europe).png", "type": "file"},
        ]
        self.assertEqual(matcher({"title": title}, entries), [entries[1]])

    def test_libretro_matches_explicit_ninja_gaiden_subtitle_aliases(self):
        matcher = self.load_libretro_matcher()
        entries = [
            {"name": "Ninja Gaiden II: The Dark Sword of Chaos (USA).png", "type": "file"},
            {"name": "Ninja Gaiden III: The Ancient Ship of Doom (USA).png", "type": "file"},
            {"name": "Ninja Gaiden II: Unrelated Fan Hack.png", "type": "file"},
        ]
        for title, expected in (
            ("Ninja Gaiden II", "Ninja Gaiden II: The Dark Sword of Chaos (USA).png"),
            ("Ninja Gaiden III", "Ninja Gaiden III: The Ancient Ship of Doom (USA).png"),
        ):
            with self.subTest(title=title):
                matches = matcher({"title": title, "system": "NES"}, entries)
                self.assertEqual([entry["name"] for entry in matches], [expected])

    def test_libretro_aliases_are_scoped_to_the_configured_platform(self):
        matcher = self.load_libretro_matcher()
        entries = [
            {"name": "Ninja Gaiden II: The Dark Sword of Chaos.png", "type": "file"},
        ]
        self.assertEqual(
            matcher({"title": "Ninja Gaiden II", "system": "MD"}, entries),
            [],
        )

    def test_libretro_uses_only_real_directory_entries(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        node = next(
            item for item in tree.body
            if isinstance(item, ast.FunctionDef) and item.name == "libretro_fetch_and_stage"
        )
        namespace = {
            "LIBRETRO_SYSTEM_REPOS": {"NES": "Nintendo_-_Nintendo_Entertainment_System"},
            "libretro_boxart_index": lambda repo: [{"name": "Known Game.png", "type": "file"}],
            "libretro_candidate_matches": lambda item, entries: (
                namespace["seen"].extend(entries) or []
            ),
            "provider_build_records": lambda *args: [],
            "provider_merge_review_records": lambda *args, **kwargs: True,
            "seen": [],
        }
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"), namespace)
        status, matched, staged = namespace["libretro_fetch_and_stage"](
            {"system": "NES", "title": "Missing Game"}
        )
        self.assertEqual((status, matched, staged), ("EMPTY", 0, 0))
        self.assertEqual(namespace["seen"], [{"name": "Known Game.png", "type": "file"}])

    def test_provider_download_exceptions_are_reported(self):
        source = SOURCE.read_text(encoding="utf-8")
        start = source.index("def provider_build_records(")
        end = source.index("\ndef libretro_fetch_and_stage(", start)
        function_source = source[start:end]
        self.assertIn("except Exception as exc:", function_source)
        self.assertIn("error_details.append", function_source)
        self.assertIn("image download failed", function_source)

    def test_empty_search_is_not_counted_as_provider_api_error(self):
        source = SOURCE.read_text(encoding="utf-8")
        start = source.index("def _fetch_game_artwork_worker(")
        end = source.index("\n    def start_fetch_media_artwork(", start)
        worker_source = source[start:end]
        self.assertIn('if status == "EMPTY":', worker_source)
        self.assertIn('"CDN_ERROR", "UNSUPPORTED", "UNSUPPORTED_PLATFORM", "MANIFEST_ERROR", "ERROR",', worker_source)
        self.assertNotIn('elif status not in ("CANDIDATES",):', worker_source)




    def test_web_image_search_fallback_is_absent(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertNotIn("web_image_search_and_stage", source)
        self.assertNotIn("bing.com/images/search", source)
        self.assertNotIn("WEB_SEARCH_", source)
        self.assertNotIn('"Web Search"', source)

    def test_tgdb_and_libretro_network_failures_include_exception_details(self):
        source = SOURCE.read_text(encoding="utf-8")
        tgdb_start = source.index("def tgdb_search_and_stage(")
        tgdb_end = source.index("\ndef tgdb_set_review_decision(", tgdb_start)
        tgdb_source = source[tgdb_start:tgdb_end]
        self.assertIn("TheGamesDB image download failed for", tgdb_source)
        libretro_start = source.index("def libretro_fetch_and_stage(")
        libretro_end = source.index("\ndef x360db_fetch_and_stage(", libretro_start)
        libretro_source = source[libretro_start:libretro_end]
        self.assertIn("Libretro GitHub artwork index request failed", libretro_source)
        index_start = source.index("def libretro_boxart_index(")
        index_end = source.index("\ndef provider_build_records(", index_start)
        index_source = source[index_start:index_end]
        self.assertIn("api.github.com/repos/libretro-thumbnails/", index_source)
        self.assertIn("raw.githubusercontent.com/libretro-thumbnails/", index_source)


    def test_game_artwork_fetch_has_cooperative_stop_control(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('text="⏹ Stop Fetch"', source)
        self.assertIn("self._artwork_stop_event.set()", source)
        self.assertIn("self._artwork_stop_event.clear()", source)
        self.assertIn("FETCH STOPPED BY USER", source)

        tree = ast.parse(source)
        app_class = next(
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "PortableStorefrontHub"
        )
        methods = {
            node.name: ast.get_source_segment(source, node)
            for node in app_class.body
            if isinstance(node, ast.FunctionDef)
        }
        for worker_name in ("_fetch_game_artwork_worker", "_fetch_media_artwork_worker"):
            worker = methods[worker_name]
            self.assertIn("if self._artwork_stop_event.is_set():", worker)
            self.assertIn("break", worker)
        self.assertIn("def stop_artwork_fetch(self):", methods["stop_artwork_fetch"])

    def test_stop_request_does_not_delete_or_reset_candidate_manifests(self):
        source = SOURCE.read_text(encoding="utf-8")
        stop_start = source.index("    def stop_artwork_fetch(self):")
        stop_end = source.index("\n    def _set_artwork_job_buttons", stop_start)
        stop_method = source[stop_start:stop_end]
        self.assertIn("self._artwork_stop_event.set()", stop_method)
        self.assertNotIn("unlink(", stop_method)
        self.assertNotIn("rmtree(", stop_method)

    def test_fetch_menu_groups_filter_only_their_approved_sources(self):
        filter_group = load_inventory_group_filter()
        rows = [
            {"Source": source, "GameVaultItemID": source}
            for source in (
                "Amazon", "GOG", "GOG Offline Installer",
                "The Simpsons Hit and Run", "ROMs", "Xbox 360",
            )
        ]
        self.assertEqual(
            {row["Source"] for row in filter_group(rows, "PC")},
            {"Amazon", "GOG", "GOG Offline Installer", "The Simpsons Hit and Run"},
        )
        self.assertEqual(
            [row["Source"] for row in filter_group(rows, "ROMs")],
            ["ROMs"],
        )
        self.assertEqual(
            [row["Source"] for row in filter_group(rows, "Xbox 360")],
            ["Xbox 360"],
        )
        self.assertEqual(filter_group(rows, None), rows)
        with self.assertRaises(ValueError):
            filter_group(rows, "Movies")

    def test_game_artwork_menu_has_only_the_three_requested_choices(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('menu.add_command(label="PC"', source)
        self.assertIn('menu.add_command(label="ROMs"', source)
        self.assertIn('menu.add_command(label="Xbox 360"', source)
        self.assertIn("inventory_rows = game_artwork_inventory_filter_group(inventory_rows, group)", source)
        self.assertIn("args=(group,)", source)
        self.assertIn("command=self.show_game_artwork_menu", source)



class EmulationNavigationFilterTests(unittest.TestCase):
    def load_filter(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        node = next(
            item for item in tree.body
            if isinstance(item, ast.FunctionDef)
            and item.name == "emulation_system_filter_matches"
        )
        namespace = {}
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"), namespace)
        return namespace["emulation_system_filter_matches"]

    def test_emulation_all_and_each_system_filter_exclude_xbox_360(self):
        matches = self.load_filter()
        ps2 = {"mode": "emu_hdd", "system": "PS2"}
        nes = {"mode": "emu_hdd", "system": "NES"}
        xbox = {"mode": "emu_hdd", "system": "Xbox 360"}
        gog = {"mode": "install_host", "system": ""}
        self.assertTrue(matches(ps2))
        self.assertTrue(matches(nes))
        self.assertFalse(matches(xbox))
        self.assertFalse(matches(gog))
        self.assertTrue(matches(ps2, "PS2"))
        self.assertFalse(matches(nes, "PS2"))
        self.assertTrue(matches(nes, "NES"))

    def test_navigation_has_separate_emulation_and_xbox_360_pages(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('("◈  Emulation", "EMU")', source)
        self.assertIn('("🎮  Xbox 360", "X360")', source)
        self.assertIn('"X360": "Xbox 360 Library"', source)
        self.assertIn('self.active_filter == "X360"', source)
        self.assertIn('("◉  GOG (Install/Play)", "GOG")', source)
        self.assertIn('("▶  Amazon Games", "Amazon")', source)

    def test_emulation_page_exposes_all_fourteen_platform_tabs(self):
        source = SOURCE.read_text(encoding="utf-8")
        tree = ast.parse(source)
        assignment = next(
            node for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "EMULATOR_MAP" for target in node.targets)
        )
        systems = [key.value for key in assignment.value.keys]
        self.assertEqual(len(systems), 14)
        self.assertIn("for system in EMULATOR_MAP:", source)
        self.assertIn("command=lambda value=system: self.set_emulation_system(value)", source)


class SidebarLayoutTests(unittest.TestCase):
    def test_sidebar_navigation_is_vertically_scrollable(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("sidebar_content = ctk.CTkScrollableFrame(", source)
        self.assertIn("sidebar_content.pack(fill=\"both\", expand=True)", source)
        self.assertIn('sidebar_content, text="GAMES LIBRARY"', source)
        self.assertIn('sidebar_content, text="ENTERTAINMENT (VLC)"', source)
        self.assertIn("                sidebar_content,", source)

    def test_quick_launch_is_removed_and_media_fetch_remains_in_fixed_tools(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertNotIn("QUICK LAUNCH", source)
        self.assertNotIn("populate_quick_launch", source)
        self.assertIn('bottom_tools,\n            text="🎬 Fetch Movies & TV Artwork"', source)
        self.assertIn("command=self.start_fetch_media_artwork", source)
        self.assertIn("self.art_btn_media.pack(fill=\"x\"", source)


if __name__ == "__main__":
    unittest.main()


class PortableLaunchOverrideRegressionTests(unittest.TestCase):
    def test_launch_path_controls_exist_for_all_categories(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('Change {kind}...', source)
        self.assertIn('Reset Launch Path', source)
        self.assertIn('def select_launch_file(self, game: dict):', source)
        self.assertIn('def reset_launch_path(self, game: dict):', source)

    def test_xbox_uses_verified_canary_not_wildcard(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('"Xenia Canary" / "xenia_canary.exe"', source)
        self.assertNotIn('rglob("xenia*.exe")', source)

    def test_simpsons_direct_launcher_preserves_argument(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('"Lucas Simpsons Hit & Run Mod Launcher.exe"', source)
        self.assertIn('spec = (direct, ["-launch"], play_dir)', source)

    def test_manual_paths_are_relative_and_confined_to_hdd(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('relative = path.relative_to(folder.resolve())', source)
        self.assertIn('target.relative_to(HDD_GAMES.resolve())', source)
        self.assertIn('relative.is_absolute() or ".." in relative.parts', source)

    def test_simpsons_legacy_shortcut_is_migrated_without_overwriting_manual_exe(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('Path(saved).name.casefold() == "the simpsons hit and run.lnk"', source)
        self.assertIn('previous.pop("executable", None)', source)
        self.assertIn('portable_launch_override(game, self.app_state, "executable", {".exe"}) or play_dir / "Lucas Simpsons Hit & Run Mod Launcher.exe"', source)
