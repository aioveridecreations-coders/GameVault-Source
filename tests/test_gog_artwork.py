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
NAMESPACE["GOG_VERIFIED_TITLE_ALIASES"] = {
    "middle earth shadow of mordor": {"id": "1213504814", "titles": ("Middle-earth: Shadow of Mordor Game of the Year Edition",)},
    "dishonored": {"id": "1701063787", "titles": ("Dishonored - Definitive Edition",)},
}
NAMESPACE["GOG_VERIFIED_PRODUCT_IDS"] = {"the outer worlds spacer s choice edition": "1986509485"}
NAMESPACE["gog_normalize_title"] = lambda x: NAMESPACE["artwork_provider_normalize_title"](str(x).replace("™", "").replace("®", ""))
exec(compile(ast.fix_missing_locations(MODULE), str(SOURCE), "exec"), NAMESPACE)
match = NAMESPACE["gog_catalog_matches"]


class GOGArtworkTests(unittest.TestCase):
    def product(self, **overrides):
        p = {"id": "123", "title": "Dishonored 2", "productType": "game",
             "operatingSystems": ["windows"], "coverVertical": "https://images.gog-statics.com/a.jpg"}
        p.update(overrides)
        return p

    def test_verified_bioshock_infinite_complete_edition_alias(self):
        item = {"title": "BioShock Infinite"}
        product = self.product(id="1752654506", title="BioShock Infinite Complete Edition")
        self.assertEqual([row["id"] for row in match(item, [product])], ["1752654506"])
        self.assertFalse(match(item, [self.product(id="999", title=product["title"])]))
        self.assertFalse(match(item, [self.product(id="1752654506", title="BioShock Infinite DLC", productType="dlc")]))
        self.assertFalse(match(item, [self.product(id="1752654506", title="BioShock 2")]))

    def test_amazon_space_marine_uses_gog_exact_title_artwork(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('if source in ("Amazon", "GOG", "GOG Offline Installer", "The Simpsons Hit and Run"):', source)
        self.assertIn('if normalized == "warhammer 40 000 space marine":', source)
        item = {"title": "Warhammer 40,000: Space Marine", "category": "Amazon"}
        product = self.product(id="1668484481", title="Warhammer 40,000: Space Marine")
        self.assertEqual([row["id"] for row in match(item, [product])], ["1668484481"])
        self.assertFalse(match(item, [self.product(id="1197056652", title="Warhammer 40,000: Space Marine - Master Crafted Edition")]))

    def test_verified_dishonored_definitive_edition_alias(self):
        item = {"title": "Dishonored"}
        valid = self.product(id="1701063787", title="Dishonored - Definitive Edition")
        self.assertEqual([row["id"] for row in match(item, [valid])], ["1701063787"])
        self.assertFalse(match(item, [self.product(id="999", title=valid["title"])]))
        self.assertFalse(match(item, [self.product(id="1431426311", title="Dishonored 2")]))
        self.assertFalse(match(item, [self.product(id="1707860700", title="Dishonored: Death of the Outsider")]))
        self.assertFalse(match(item, [self.product(id="1521801184", title="Dishonored: Complete Collection", productType="pack")]))

    def test_verified_shadow_of_mordor_goty_alias(self):
        item = {"title": "Middle-earth Shadow of Mordor"}
        product = self.product(id="1213504814", title="Middle-earth™: Shadow of Mordor™ Game of the Year Edition")
        self.assertEqual(len(match(item, [product])), 1)
        self.assertFalse(match(item, [self.product(id="999", title=product["title"])]))

    def test_outer_worlds_exact_edition_product(self):
        item = {"title": "The Outer Worlds Spacer's Choice Edition"}
        product = self.product(id="1986509485", title="The Outer Worlds: Spacer’s Choice Edition")
        self.assertEqual(len(match(item, [product])), 1)
        self.assertFalse(match(item, [self.product(id="1242541569", title="The Outer Worlds")]))

    def test_outer_worlds_short_search_is_scoped(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('return [title, "The Outer Worlds"]', source)

    def test_mafia_catalogue_rejects_wrong_sequel(self):
        self.assertEqual(
            [row["id"] for row in match(
                {"title": "Mafia Definitive Edition"},
                [self.product(id="1993581340", title="Mafia: Definitive Edition"),
                 self.product(id="1578751750", title="Mafia III: Definitive Edition")])],
            ["1993581340"],
        )
        self.assertFalse(match(
            {"title": "Mafia II Definitive Edition"},
            [self.product(id="1578751750", title="Mafia III: Definitive Edition")],
        ))

    def test_mafia_ii_broader_queries_keep_exact_matching(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('return [title, "Mafia II", "Mafia"]', source)

    def test_rejected_pc_artwork_is_eligible_for_explicit_refetch(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertNotIn('GAME_ARTWORK_INVENTORY_FILE, item["id"], "REJECTED"', source)
        self.assertIn('if state == "APPROVED" and not rejected_artwork and not manual_artwork_is_reset(item):', source)
        self.assertIn('provider_merge_review_records("GOG", records, item=item)', source)

    def test_rejected_image_is_filtered_before_review_staging(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('if digest == fingerprint:', source)
        self.assertIn('old["SelectionStatus"] = "PENDING"', source)

    def test_reset_artwork_action_and_refetch_state(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('label="Remove Artwork"', source)
        self.assertIn('def manual_artwork_reset_display(item: dict)', source)
        self.assertIn('manual_artwork_is_reset(item)', source)
        self.assertIn('old["SelectionStatus"] = "PENDING"', source)

    def test_approval_clears_old_rejection_and_refreshes_poster(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('manual_artwork_clear_rejection({', source)
        self.assertIn('self.schedule_redraw()', source)

    def test_mafia_ii_exact_gog_page_fallback(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('https://www.gog.com/en/game/mafia_ii_definitive_edition', source)
        self.assertIn('gog_verified_mafia_ii_page_match(item, error_details)', source)
        self.assertIn('if "mafia ii definitive edition" not in gog_normalize_title(page_title):', source)

    def test_libretro_retry_reopens_existing_candidate(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('provider_merge_review_records("Libretro", records, item=item)', source)
        self.assertIn('if not manual_artwork_reset_display(item):', source)

    def test_removed_gog_artwork_bypasses_old_approval(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn(
            'approved_record = None if (rejected_artwork or manual_artwork_is_reset(item)) else provider_approved_record(provider, item)',
            source,
        )
        self.assertIn(
            'if not rejected_artwork and not manual_artwork_is_reset(item) and review_ok and any(',
            source,
        )

    def test_explicit_approval_replaces_existing_cached_cover(self):
        source = SOURCE.read_text(encoding="utf-8")
        start = source.index('def copy_artwork_to_cache(')
        end = source.index('def game_artwork_inventory_roots()', start)
        body = source[start:end]
        self.assertNotIn('if tgdb_valid_image(dest_path):\\n            return True', body)
        self.assertIn('os.replace(str(temp_path), str(dest_path))', body)

    def test_review_cleanup_button_shares_right_aligned_actions_row(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('text="Clean Up Unused Artwork"', source)
        start = source.index('text="Clean Up Unused Artwork"')
        self.assertIn('actions,', source[start - 100:start])
        self.assertIn('.pack(side="right", padx=(0, 8))', source[start:start + 220])

    def test_game_posters_use_aspect_ratio_containment(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('fitted.thumbnail((width, height), Image.Resampling.LANCZOS)', source)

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
        self.assertIn('if provider == "GOG" and status == "EMPTY" and artwork_provider_enabled("TheGamesDB"):', source)
        self.assertIn('pc_artwork_existing(item)', source)
        self.assertIn('if state == "MANUAL" or (state == "PENDING" and not rejected_artwork and not manual_artwork_is_reset(item)):', source)
        self.assertIn('if state == "APPROVED" and not rejected_artwork and not manual_artwork_is_reset(item):', source)
        self.assertIn('TGDB_QUOTA_EXHAUSTED_THIS_SESSION = True', source)

    def test_source_routes_and_review_pipeline(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('if source in ("Amazon", "GOG", "GOG Offline Installer", "The Simpsons Hit and Run"):', source)
        self.assertIn('provider_build_records("GOG", item, matches, error_details)', source)
        self.assertIn('provider_merge_review_records("GOG", records, item=item)', source)
        self.assertIn('GOG_APPROVAL_FILE', source)
        self.assertIn('gog_fetch_and_stage(item, item_errors)', source)


if __name__ == "__main__":
    unittest.main()

class ArtworkProviderSettingsSourceTests(unittest.TestCase):
    def test_provider_defaults_and_persistent_controls(self):
        source = SOURCE.read_text(encoding="utf-8")
        tree = ast.parse(source)
        assignment = next(node for node in tree.body
                          if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == "ARTWORK_PROVIDER_DEFAULTS"
                                  for target in node.targets))
        defaults = ast.literal_eval(assignment.value)
        self.assertEqual(defaults, {
            "GOG": True, "TheGamesDB": False, "Libretro": True,
            "x360db": True, "TMDB": True,
        })
        self.assertIn('("⚙  Artwork Providers", "ARTWORK_PROVIDERS")', source)
        self.assertIn("def artwork_provider_set_enabled(provider, enabled):", source)
        self.assertIn("os.replace(str(temporary), str(target))", source)

    def test_disabled_provider_blocks_network_fetch(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('if not artwork_provider_enabled("TheGamesDB"):', source)
        self.assertIn('return "DISABLED", 0, 0, 0', source)
        self.assertIn('if not artwork_provider_enabled(provider):', source)
        self.assertIn('status == "EMPTY" and artwork_provider_enabled("TheGamesDB")', source)
