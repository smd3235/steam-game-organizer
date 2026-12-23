"""Extracted from tests/test_run_reporting.py.

    ReviewPaneShowsArchiveSize was moved here during a module split so the original file
    stays under the size threshold. Import it from here instead of defining it
    inline.
"""

import unittest
from pathlib import Path
from core.models import GameArchive
from ui.theme import human_size
from utils.filename_utils import identity_key
from tests.test_helpers import _labels
from utils.filename_utils import normalize_name
from tests.tk_support import sandbox_app
from tests.tk_support import close_qapp
from PySide6.QtWidgets import QApplication


class ReviewPaneShowsArchiveSize(unittest.TestCase):
    def setUp(self):
        self.qapp = QApplication.instance() or QApplication([])
        self.app = sandbox_app(self, self.qapp)
        self.view = self.app.window.views["review"]
        self.app.window.show("review")
        self.qapp.processEvents()

    def tearDown(self):
        # The review and organize views keep a self-rescheduling ticker, as do the drain loop and the window
        # clock. close_qapp() drains pending events before tearing the window down, so PySide6 does not
        # warn about deleted QObjects still receiving events.
        try:
            self.app.window.close()
        except Exception:
            pass
        close_qapp(self.qapp)

    def _archive(self, path: Path, size: int) -> GameArchive:
        title = normalize_name(path.name)
        return GameArchive(path, title, title, identity_key(title), path.suffix.lower(), (), size=size)

    def test_selected_archive_shows_its_size_in_human_units(self):
        archive = self._archive(Path("Games/Deep Signal/Deep_Signal_v4.7z"), 5 * 1024 * 1024)
        self.view.archives = [archive]
        self.view.select(archive)
        self.qapp.processEvents()
        text = " ".join(_labels(self.view.meta))
        self.assertIn("ARCHIVE SIZE", text)
        self.assertIn(human_size(5 * 1024 * 1024), text)

    def test_several_copies_report_the_combined_size(self):
        """A library holding a .zip and a .7z of one game is where wasted space hides, so the pane states the
        total across copies rather than only the selected one."""
        first = self._archive(Path("Games/H/H.zip"), 1024 * 1024)
        second = self._archive(Path("Games/H/H.7z"), 2 * 1024 * 1024)
        self.view.archives = [first, second]
        self.view.select(first)
        self.qapp.processEvents()
        text = " ".join(_labels(self.view.meta))
        self.assertIn("2 copies", text)
        self.assertIn(human_size(3 * 1024 * 1024), text)

    def test_subtitle_carries_the_size_so_it_is_visible_without_scrolling(self):
        archive = self._archive(Path("Games/Q/Quiet Harbor.zip"), 700 * 1024)
        self.view.archives = [archive]
        self.view.select(archive)
        self.qapp.processEvents()
        self.assertIn(human_size(700 * 1024), self.view.subtitle.text())

    def test_missing_size_is_reported_as_unknown_rather_than_zero(self):
        archive = self._archive(Path("Games/Q/Quiet Harbor.zip"), 0)
        self.view.archives = [archive]
        self.view.select(archive)
        self.qapp.processEvents()
        self.assertIn("size unknown", self.view.subtitle.text())
        self.assertNotIn("0 B", self.view.subtitle.text())
