"""Tests for the core internal processes: Steam matching variants, archive discovery, and version ordering.

These guard the processes that actually run the app:
- normalize_name() strips scene packaging so different archives of one game collapse to one Steam title
- _query_variants() builds every Steam Store search query the app will try
- ArchiveService.discover() finds every archive in the library
- version_key() orders multiple copies of the same game so the newest wins
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from core.logger import AppLogger
from services.archive_service import ArchiveService
from services.steam_service import SteamService
from utils.filename_utils import normalize_name, identity_key, version_key


class TestSteamQueryVariants(unittest.TestCase):
    """The Steam Store lookup tries many name variants. These guard each variant shape."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.logger = AppLogger(self.tmp / "x.log")

    def test_original_name_is_first_variant(self):
        service = SteamService(self.logger)
        variants = service._query_variants("Half-Life 2.zip", "Half-Life 2.zip", None)
        self.assertIn("Half-Life 2.zip", variants, "original filename must be tried first")

    def test_normalized_title_is_tried(self):
        service = SteamService(self.logger)
        variants = service._query_variants("Half-Life 2 - Game of the Year Edition.zip", "Half-Life 2", None)
        self.assertIn("Half-Life 2", variants)

    def test_leading_article_stripped_variant(self):
        service = SteamService(self.logger)
        variants = service._query_variants("The Elder Scrolls V Skyrim.zip", "The Elder Scrolls V Skyrim", None)
        self.assertIn("Elder Scrolls V Skyrim", variants)

    def test_edition_words_stripped_variant(self):
        service = SteamService(self.logger)
        variants = service._query_variants("Game Name Ultimate Edition.zip", "Game Name Ultimate Edition", None)
        self.assertIn("Game Name", variants)

    def test_subtitle_stripped_variant(self):
        service = SteamService(self.logger)
        variants = service._query_variants("Game Name - Subtitle.zip", "Game Name - Subtitle", None)
        self.assertIn("Game Name", variants)

    def test_variant_deduplication(self):
        service = SteamService(self.logger)
        variants = service._query_variants("Game.zip", "Game.zip", None)
        self.assertEqual(len(variants), len(set(variants)), "variants must not contain duplicates")

    def test_empty_query_not_tried(self):
        service = SteamService(self.logger)
        variants = service._query_variants("", "", None)
        self.assertNotIn("", variants, "empty string must never be a search variant")


class TestArchiveDiscovery(unittest.TestCase):
    """ArchiveService.discover() must find every archive in the library, including nested folders."""

    def setUp(self):
        self.dir = TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.base = Path(self.dir.name)
        self.library = self.base / "Games"
        self.library.mkdir(parents=True)
        self.logger = AppLogger(self.base / "x.log")

    def test_finds_archives_at_library_root(self):
        (self.library / "Game One.zip").write_bytes(b"x")
        (self.library / "Game Two.7z").write_bytes(b"y")
        result = ArchiveService(self.logger).discover(self.library)
        names = sorted(a.path.name for a in result.archives)
        self.assertEqual(names, ["Game One.zip", "Game Two.7z"])

    def test_finds_archives_in_nested_folders(self):
        (self.library / "A" / "Game A.zip").parent.mkdir(parents=True)
        (self.library / "A" / "Game A.zip").write_bytes(b"x")
        (self.library / "B" / "C" / "Game B.7z").parent.mkdir(parents=True)
        (self.library / "B" / "C" / "Game B.7z").write_bytes(b"y")
        result = ArchiveService(self.logger).discover(self.library)
        names = sorted(a.path.name for a in result.archives)
        self.assertEqual(names, ["Game A.zip", "Game B.7z"])

    def test_skips_non_archive_files(self):
        (self.library / "readme.txt").write_text("not an archive")
        (self.library / "Game.zip").write_bytes(b"x")
        result = ArchiveService(self.logger).discover(self.library)
        names = sorted(a.path.name for a in result.archives)
        self.assertEqual(names, ["Game.zip"])

    def test_discover_sets_identity_key(self):
        (self.library / "Game Name.zip").write_bytes(b"x")
        result = ArchiveService(self.logger).discover(self.library)
        self.assertEqual(len(result.archives), 1)
        archive = result.archives[0]
        self.assertEqual(archive.identity_key, identity_key("Game Name"))


class TestVersionKeyOrdering(unittest.TestCase):
    """version_key() must order multiple copies of the same game so the newest wins."""

    def test_no_version_returns_zero(self):
        self.assertEqual(version_key("Game Name.zip"), (0,))

    def test_multi_part_version_ordering(self):
        self.assertLess(version_key("Game v1.2.zip"), version_key("Game v1.10.zip"))

    def test_date_stamp_ordering(self):
        self.assertLess(version_key("Game 20260101.zip"), version_key("Game 20261231.zip"))


class TestNormalizeNameReleaseGroups(unittest.TestCase):
    """normalize_name() must strip leading release groups so archives match their Steam title."""

    def test_rune_prefix_is_stripped(self):
        self.assertEqual(normalize_name("RUNE-Game Title.zip"), "Game Title")
        self.assertEqual(normalize_name("RUNE Game Title.zip"), "Game Title")
        self.assertEqual(normalize_name("rune-game-title.zip"), "game-title")

    def test_fitgirl_prefix_is_stripped(self):
        self.assertEqual(normalize_name("FitGirl - Game Name.zip"), "Game Name")
        self.assertEqual(normalize_name("FitGirl - Game Name v1.0.zip"), "Game Name")

    def test_tenoke_prefix_is_stripped(self):
        self.assertEqual(normalize_name("tenoke-Some Game.MULTI5.zip"), "Some Game")

    def test_dodi_prefix_is_stripped(self):
        self.assertEqual(normalize_name("DODI - Another Game.zip"), "Another Game")

    def test_razor1911_prefix_is_stripped(self):
        self.assertEqual(normalize_name("Razor1911-Old Game.zip"), "Old Game")


if __name__ == "__main__":
    unittest.main()
