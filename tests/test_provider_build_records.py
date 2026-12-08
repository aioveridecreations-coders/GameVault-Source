import ast
import hashlib
import os
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"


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
