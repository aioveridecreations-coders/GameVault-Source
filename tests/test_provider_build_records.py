import ast
import hashlib
import os
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"


def load_libretro_matcher():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    names = {
        "artwork_provider_normalize_title",
        "libretro_base_title",
        "libretro_candidate_matches",
    }
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in names
    ]
    if {node.name for node in nodes} != names:
        raise AssertionError("Libretro matching helpers are missing")
    namespace = {"Path": Path, "re": __import__("re"), "unicodedata": __import__("unicodedata")}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace["libretro_candidate_matches"]


def load_builder():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    function = next(
        (node for node in tree.body
         if isinstance(node, ast.FunctionDef)
         and node.name == "provider_build_records"),
        None,
    )
    if function is None:
        raise AssertionError("provider_build_records is missing")
    return function


class LibretroCandidateMatchingTests(unittest.TestCase):
    def setUp(self):
        self.match = load_libretro_matcher()

    def test_rom_variants_produce_only_one_review_candidate(self):
        title = "Adventures of Rad Gravity, The"
        names = [
            "Adventures of Rad Gravity, The (1990-12)(Activision)(US).png",
            "Adventures of Rad Gravity, The (1990-12)(Activision)(US)[b2].png",
            "Adventures of Rad Gravity, The (1990-12)(Activision)(US)[b3].png",
            "Adventures of Rad Gravity, The (1990-12)(Activision)(US)[b4].png",
            "Adventures of Rad Gravity, The (1990-12)(Activision)(US)[b].png",
            "Adventures of Rad Gravity, The (1990-12)(Activision)(US)[h Vimm][iNES title].png",
            "Adventures of Rad Gravity, The (1990-12)(Activision)(US)[h][b4][iNES title].png",
            "Adventures of Rad Gravity, The (1990-12)(Activision)(US)[h][iNES title].png",
            "Adventures of Rad Gravity, The (1990-12)(Activision)(US)[tr pl].png",
            "Adventures of Rad Gravity, The (1991-05-30)(Activision)(EU).png",
            "Adventures of Rad Gravity, The (Europe).png",
            "Adventures of Rad Gravity, The (USA).png",
        ]
        entries = [{"name": name, "type": "file"} for name in reversed(names)]
        matches = self.match({"title": title}, entries)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["name"], sorted(names, key=str.casefold)[0])

    def test_exact_rom_filename_is_preferred_over_tagged_variants(self):
        title = "Adventures of Rad Gravity, The"
        entries = [
            {"name": title + " (USA).png", "type": "file"},
            {"name": title + ".png", "type": "file"},
            {"name": title + " [b2].png", "type": "file"},
        ]
        matches = self.match({"title": title}, entries)
        self.assertEqual([entry["name"] for entry in matches], [title + ".png"])

    def test_non_png_and_directory_entries_are_ignored(self):
        entries = [
            {"name": "Example Game.jpg", "type": "file"},
            {"name": "Example Game.png", "type": "tree"},
        ]
        self.assertEqual(self.match({"title": "Example Game"}, entries), [])


class ProviderBuildRecordsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.namespace = {
            "Path": Path,
            "re": __import__("re"),
            "hashlib": hashlib,
            "urllib": urllib,
            "urllib_request": urllib.request,
            "tempfile": tempfile,
            "os": os,
            "artwork_provider_config": lambda provider: (
                (self.root, self.root / "review.csv", self.root / "approved.csv")
                if provider == "Libretro" else None
            ),
            "tgdb_valid_image": lambda path: (
                Path(path).is_file() and Path(path).stat().st_size > 0
            ),
        }
        node = load_builder()
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"),
             self.namespace)

    def tearDown(self):
        self.temp.cleanup()

    def test_builds_record_for_valid_download(self):
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return b"test-image-bytes"

        with patch("urllib.request.urlopen", return_value=Response()):
            rows = self.namespace["provider_build_records"](
                "Libretro",
                {"id": "md-test", "title": "Example Game", "category": "Emulation"},
                [{"name": "Example Game.png", "download_url": "https://example.test/cover.png"}],
            )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["GameVaultItemID"], "md-test")
        self.assertEqual(rows[0]["ProviderGameID"], hashlib.sha256(
            b"https://example.test/cover.png"
        ).hexdigest()[:20])
        self.assertEqual(rows[0]["SelectionStatus"], "PENDING")
        self.assertTrue((self.root / rows[0]["CandidateImage"]).is_file())

    def test_rejects_non_http_artwork_urls(self):
        rows = self.namespace["provider_build_records"](
            "Libretro", {"id": "x", "title": "Example"},
            [{"name": "Example.png", "download_url": "file:///etc/passwd"}],
        )
        self.assertEqual(rows, [])

    def test_deduplicates_same_provider_image(self):
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return b"test-image-bytes"

        entry = {"name": "Example.png", "download_url": "https://example.test/cover.png"}
        with patch("urllib.request.urlopen", return_value=Response()) as mocked:
            rows = self.namespace["provider_build_records"](
                "Libretro", {"id": "x", "title": "Example"}, [entry, entry]
            )
        self.assertEqual(len(rows), 1)
        self.assertEqual(mocked.call_count, 1)


if __name__ == "__main__":
    unittest.main()
