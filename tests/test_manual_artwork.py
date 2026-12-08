import ast
import hashlib
import json
import os
import shutil
import struct
import tempfile
import zlib
import time
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
HELPER_NAMES = {
    "manual_artwork_identity", "manual_artwork_read_state",
    "manual_artwork_write_state", "manual_artwork_record",
    "manual_artwork_is_selected", "manual_artwork_is_rejected",
    "manual_artwork_path", "manual_artwork_set", "manual_artwork_reject",
    "manual_artwork_rejected_cache_matches", "manual_artwork_clear_rejection",
    "manual_artwork_restore_previous",
}


def write_test_png(path, seed=0):
    def chunk(kind, data):
        return (
            struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    width = height = 96
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            row.extend((
                (x * 17 + y * 3 + seed) % 256,
                (x * 5 + y * 19 + seed * 3) % 256,
                (x * 11 + y * 7 + seed * 5) % 256,
            ))
        rows.append(bytes(row))
    raw = b"".join(rows)
    payload = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(payload)


def load_manual_artwork_helpers(root):
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in HELPER_NAMES
    ]
    if {node.name for node in nodes} != HELPER_NAMES:
        raise AssertionError("Manual artwork helper set is incomplete")
    namespace = {
        "Path": Path, "json": json, "os": os, "shutil": shutil,
        "tempfile": tempfile, "time": time, "hashlib": hashlib,
        "MANUAL_ARTWORK_ROOT": root,
        "MANUAL_ARTWORK_STATE_FILE": root / "Artwork-Overrides.json",
        "HDD_ART": root / "cache",
        "tgdb_valid_image": lambda path: (
            Path(path).is_file() and Path(path).stat().st_size > 1500
        ),
        "tmdb_artwork_identity": lambda item: item.get("show_identity", item.get("id", "")),
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace


class ManualArtworkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "Manual"
        self.cache = self.root / "cache"
        self.cache.mkdir(parents=True)
        self.helpers = load_manual_artwork_helpers(self.root)
        self.item = {
            "id": "amz-example-game", "kind": "game",
            "title": "Example Game", "media_type": "",
        }
        self.image = Path(self.temp.name) / "manual.png"
        write_test_png(self.image)

    def tearDown(self):
        self.temp.cleanup()

    def test_manual_artwork_is_persistent_and_takes_priority(self):
        h = self.helpers
        self.assertTrue(h["manual_artwork_set"](self.item, self.image))
        self.assertTrue(h["manual_artwork_is_selected"](self.item))
        selected = h["manual_artwork_path"](self.item)
        self.assertIsNotNone(selected)
        self.assertTrue(selected.is_file())
        self.assertEqual(h["manual_artwork_record"](self.item)["status"], "MANUAL")
        self.assertTrue(h["manual_artwork_is_selected"](dict(self.item)))

    def test_rejection_preserves_image_and_marks_only_same_cached_image(self):
        h = self.helpers
        cache = self.cache / f"{self.item['id']}.jpg"
        shutil.copy2(self.image, cache)
        original_hash = hashlib.sha256(cache.read_bytes()).hexdigest()
        self.assertTrue(h["manual_artwork_reject"](self.item))
        self.assertTrue(cache.is_file())
        self.assertEqual(hashlib.sha256(cache.read_bytes()).hexdigest(), original_hash)
        self.assertTrue(h["manual_artwork_is_rejected"](self.item))
        self.assertTrue(h["manual_artwork_rejected_cache_matches"](self.item, cache))
        replacement = self.cache / "replacement.jpg"
        replacement.write_bytes(self.image.read_bytes() + b"new")
        self.assertFalse(h["manual_artwork_rejected_cache_matches"](self.item, replacement))

    def test_music_is_excluded_from_manual_artwork(self):
        h = self.helpers
        music = dict(self.item, id="song-123", media_type="MUSIC")
        self.assertEqual(h["manual_artwork_identity"](music), "")
        self.assertFalse(h["manual_artwork_set"](music, self.image))
        self.assertFalse(h["manual_artwork_reject"](music))

    def test_tv_season_cards_share_one_manual_artwork_identity(self):
        h = self.helpers
        season_one = {
            "id": "tv-example-show-season-1", "media_type": "TV",
            "show_identity": "tv-show-example",
        }
        season_two = {
            "id": "tv-example-show-season-2", "media_type": "TV",
            "show_identity": "tv-show-example",
        }
        self.assertEqual(
            h["manual_artwork_identity"](season_one),
            h["manual_artwork_identity"](season_two),
        )
        self.assertTrue(h["manual_artwork_set"](season_one, self.image))
        self.assertTrue(h["manual_artwork_is_selected"](season_two))

    def test_restore_previous_artwork_recovers_the_prior_manual_image(self):
        h = self.helpers
        first = Path(self.temp.name) / "first.png"
        second = Path(self.temp.name) / "second.png"
        shutil.copy2(self.image, first)
        write_test_png(second, seed=71)
        self.assertTrue(h["manual_artwork_set"](self.item, first))
        first_path = h["manual_artwork_path"](self.item)
        first_bytes = first_path.read_bytes()
        self.assertTrue(h["manual_artwork_set"](self.item, second))
        self.assertNotEqual(h["manual_artwork_path"](self.item), first_path)
        self.assertTrue(h["manual_artwork_restore_previous"](self.item))
        restored_path = h["manual_artwork_path"](self.item)
        self.assertIsNotNone(restored_path)
        self.assertEqual(restored_path.read_bytes(), first_bytes)

    def test_right_click_actions_cover_posters_but_not_music(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('self.canvas.bind("<Button-3>", self._on_canvas_right_click)', source)
        self.assertIn('label="Change Artwork..."', source)
        self.assertIn('label="Mark Current Artwork Incorrect"', source)
        self.assertIn('label="Retry Artwork Fetch"', source)
        self.assertIn('label="Restore Previous Artwork"', source)
        self.assertIn('self.artwork_hitboxes.append((px, py, px + poster_w, py + poster_h, item))', source)
        self.assertIn('if self.active_filter == "MUSIC":', source)
        music_branch = source.index('if item.get("media_type") == "MUSIC":')
        manual_branch = source.index("manual_path = manual_artwork_path(item)")
        self.assertLess(music_branch, manual_branch)
        self.assertIn("if manual_artwork_is_selected(item):", source)

    def test_clearing_rejection_removes_stale_rejected_state(self):
        h = self.helpers
        self.assertTrue(h["manual_artwork_reject"](self.item))
        self.assertTrue(h["manual_artwork_is_rejected"](self.item))
        self.assertTrue(h["manual_artwork_clear_rejection"](self.item))
        self.assertFalse(h["manual_artwork_is_rejected"](self.item))


if __name__ == "__main__":
    unittest.main()
