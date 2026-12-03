"""Extra edge-case tests for core.canonical_category beyond the core set in tests/test_canonical_category.py.

Tests case-insensitive alias matching, whitespace normalization on unknown strings,
and that unknown categories pass through with their original case preserved.
"""

import unittest

# Imported first to resolve the circular import chain:
# core.canonical_category -> core.constants -> core.suggest_category_with_evidence -> core.canonical_category
import steam_game_organizer  # noqa: F401

from core.canonical_category import canonical_category


class TestCanonicalCategoryCaseInsensitive(unittest.TestCase):
    """Known aliases match regardless of case."""

    def test_factory_case_variants(self):
        self.assertEqual(canonical_category("FACTORY"), "Automation")
        self.assertEqual(canonical_category("Factory"), "Automation")
        self.assertEqual(canonical_category("FaCtOrY"), "Automation")

    def test_city_builder_case_variants(self):
        self.assertEqual(canonical_category("CITY BUILDER"), "City Builder")
        self.assertEqual(canonical_category("City Builder"), "City Builder")
        self.assertEqual(canonical_category("CiTy BuIlDeR"), "City Builder")

    def test_fps_case_variants(self):
        self.assertEqual(canonical_category("fps"), "First-Person Shooter")
        self.assertEqual(canonical_category("Fps"), "First-Person Shooter")

    def test_idle_case_variants(self):
        self.assertEqual(canonical_category("IDLE"), "Idle")
        self.assertEqual(canonical_category("Idle"), "Idle")
        self.assertEqual(canonical_category("idLe"), "Idle")


class TestCanonicalCategoryUnknownPreservesCase(unittest.TestCase):
    """Unknown strings pass through with original case preserved (only whitespace normalized)."""

    def test_unknown_keeps_original_case(self):
        self.assertEqual(canonical_category("My Weird Genre"), "My Weird Genre")
        self.assertEqual(canonical_category("MY WEIRD GENRE"), "MY WEIRD GENRE")
        self.assertEqual(canonical_category("My Weird Genre"), "My Weird Genre")

    def test_unknown_single_word_preserves_case(self):
        self.assertEqual(canonical_category("Froobnicate"), "Froobnicate")
        self.assertEqual(canonical_category("FROOBNICATE"), "FROOBNICATE")


class TestCanonicalCategoryWhitespace(unittest.TestCase):
    """Whitespace normalization is applied before alias lookup."""

    def test_alias_with_leading_trailing_whitespace(self):
        self.assertEqual(canonical_category("  factory  "), "Automation")
        self.assertEqual(canonical_category("\tfactory\n"), "Automation")
        self.assertEqual(canonical_category("  idle game  "), "Idle")

    def test_alias_with_internal_multiple_spaces(self):
        self.assertEqual(canonical_category("city   builder"), "City Builder")
        self.assertEqual(canonical_category("city  builder"), "City Builder")


if __name__ == "__main__":
    unittest.main()
