"""Extra edge-case tests for core.suggest_category_with_evidence beyond tests/test_evidence_shape.py.

Tests the three-pass scoring system: inferred keyword rules, Steam genre scoring,
and standings fold. Covers no-genres scenarios, tie-breaking, ignored categories,
and specificity bonuses.
"""

import unittest

# Imported first to resolve the circular import chain:
# core.suggest_category_with_evidence -> core.canonical_category -> core.constants -> core.suggest_category_with_evidence
import steam_game_organizer  # noqa: F401

from core.constants import UNSORTED_EVIDENCE
from core.suggest_category_with_evidence import suggest_category_with_evidence


class TestNoGenresFallsThroughToRules(unittest.TestCase):
    """When Steam returns no genres, keyword rules still fire."""

    def test_horror_game_no_genres(self):
        category, evidence = suggest_category_with_evidence([], "Scary House", "A terrifying dark house")
        self.assertEqual(category, "Horror")
        self.assertEqual(evidence.basis, "description")
        self.assertIn("terrifying", evidence.terms)

    def test_city_builder_no_genres(self):
        category, evidence = suggest_category_with_evidence([], "City Builder", "Manage your colony")
        self.assertEqual(category, "City Builder")
        self.assertEqual(evidence.basis, "description")

    def test_puzzle_game_no_genres(self):
        category, evidence = suggest_category_with_evidence([], "Puzzle Quest", "Solve puzzles to progress")
        self.assertEqual(category, "Puzzle")
        self.assertEqual(evidence.basis, "description")


class TestIgnoredGenres(unittest.TestCase):
    """IGNORED_AUTO_CATEGORIES are skipped entirely in genre scoring."""

    def test_indie_alone_is_unsorted(self):
        self.assertEqual(suggest_category_with_evidence(["Indie"])[0], "Unsorted")

    def test_indie_early_access_is_unsorted(self):
        self.assertEqual(suggest_category_with_evidence(["Indie", "Early Access"])[0], "Unsorted")

    def test_multiplayer_is_ignored(self):
        self.assertEqual(suggest_category_with_evidence(["Multiplayer"])[0], "Unsorted")

    def test_free_to_play_is_ignored(self):
        self.assertEqual(suggest_category_with_evidence(["Free to Play"])[0], "Unsorted")


class TestTieBreaking(unittest.TestCase):
    """Ties are won by whichever rule was tested first (insertion order)."""

    def test_tidy_up_wins_over_puzzle_on_tie(self):
        category, evidence = suggest_category_with_evidence(
            ["Indie", "Casual"], "Cleaning Up The Puzzle Gallery",
            "Sort, sweep and tidy up a puzzle museum",
        )
        self.assertEqual(category, "Tidy Up")
        self.assertEqual(evidence.runners_up[0][0], "Puzzle")


class TestSpecificityBonus(unittest.TestCase):
    """Specificity keywords add +22 to genre scoring."""

    def test_rogue_gets_specificity_bonus(self):
        category, evidence = suggest_category_with_evidence(["Roguelike"], "Dungeon Crawl", "A roguelike adventure")
        self.assertEqual(category, "Roguelike")
        self.assertEqual(evidence.basis, "genre")


class TestUnsortedFallback(unittest.TestCase):
    """When nothing matches, Unsorted is returned with fallback evidence."""

    def test_unknown_genre_passes_through_as_category(self):
        # An unknown genre string passes through canonical_category unchanged,
        # then gets a base genre score of 50, so it becomes the category.
        self.assertEqual(suggest_category_with_evidence(["Froobnicate"])[0], "Froobnicate")

    def test_empty_genres_is_unsorted(self):
        self.assertEqual(suggest_category_with_evidence([])[0], "Unsorted")

    def test_none_genres_is_unsorted(self):
        self.assertEqual(suggest_category_with_evidence(None)[0], "Unsorted")

    def test_unsorted_evidence_is_constant(self):
        category, evidence = suggest_category_with_evidence(["Indie", "Early Access"])
        self.assertEqual(category, "Unsorted")
        self.assertEqual(evidence, UNSORTED_EVIDENCE)


if __name__ == "__main__":
    unittest.main()
