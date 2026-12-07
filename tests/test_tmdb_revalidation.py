import ast
import re
import unicodedata
import unittest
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
