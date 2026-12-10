"""Regression tests for GOG artwork catalogue safety and provider integration."""
import ast
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "PersonalGameLauncher.py"
TREE = ast.parse(SOURCE.read_text(encoding="utf-8"))
FUNCTION = next(node for node in TREE.body if isinstance(node, ast.FunctionDef) and node.name == "gog_catalog_matches")
MODULE = ast.Module(body=[FUNCTION], type_ignores=[])
NAMESPACE = {"artwork_provider_normalize_title": lambda x: " ".join("".join(c if c.isalnum() else " " for c in str(x).casefold()).split())}
import urllib.parse
NAMESPACE["urllib"] = urllib
exec(compile(ast.fix_missing_locations(MODULE), str(SOURCE), "exec"), NAMESPACE)
match = NAMESPACE["gog_catalog_matches"]


class GOGArtworkTests(unittest.TestCase):
    def product(self, **overrides):
        p = {"id": "123", "title": "Dishonored 2", "productType": "game",
             "operatingSystems": ["windows"], "coverVertical": "https://images.gog-statics.com/a.jpg"}
        p.update(overrides)
        return p

    def test_exact_windows_game(self):
        self.assertEqual(len(match({"title": "Dishonored 2"}, [self.product()])), 1)

    def test_dlc_soundtrack_and_bundle_excluded(self):
        for kind in ("dlc", "soundtrack", "pack", "bundle"):
            self.assertFalse(match({"title": "Dishonored 2"}, [self.product(productType=kind)]))

    def test_non_windows_excluded(self):
        self.assertFalse(match({"title": "Dishonored 2"}, [self.product(operatingSystems=["mac", "linux"])]))

    def test_unverified_edition_excluded(self):
        self.assertFalse(match({"title": "BioShock Infinite"}, [self.product(title="BioShock Infinite Complete Edition")]))

    def test_https_cover_required(self):
        for url in ("", "http://example.com/a.jpg", "file:///a.jpg", "https://"):
            self.assertFalse(match({"title": "Dishonored 2"}, [self.product(coverVertical=url)]))

    def test_missing_id_excluded(self):
        self.assertFalse(match({"title": "Dishonored 2"}, [self.product(id="")]))

    def test_gog_first_fallback_and_cross_provider_reuse(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('if source in ("Amazon", "GOG", "GOG Offline Installer", "The Simpsons Hit and Run"):', source)
        self.assertIn('if provider == "GOG" and status == "EMPTY":', source)
        self.assertIn('pc_artwork_existing(item)', source)
        self.assertIn('if state in ("MANUAL", "PENDING"):', source)
        self.assertIn('if state == "APPROVED" and not rejected_artwork:', source)
        self.assertIn('TGDB_QUOTA_EXHAUSTED_THIS_SESSION = True', source)

    def test_source_routes_and_review_pipeline(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('if source in ("Amazon", "GOG", "GOG Offline Installer", "The Simpsons Hit and Run"):', source)
        self.assertIn('provider_build_records("GOG", item, matches, error_details)', source)
        self.assertIn('provider_merge_review_records("GOG", records)', source)
        self.assertIn('GOG_APPROVAL_FILE', source)
        self.assertIn('gog_fetch_and_stage(item, item_errors)', source)


if __name__ == "__main__":
    unittest.main()
