"""Extracted from tests/test_scan_regressions.py.

    TestNewOnlyWithNothingNewDoesNotBlockOnTheVerifyScreen was moved here during a module split so the original file
    stays under the size threshold. Import it from here instead of defining it
    inline.
"""

from __future__ import annotations

import unittest
from PySide6.QtWidgets import QApplication, QWidget
from tests.tk_support import close_qapp, sandbox_app


class TestNewOnlyWithNothingNewDoesNotBlockOnTheVerifyScreen(unittest.TestCase):
    """A New Only scan that finds nothing new must still be finishable.

    Under New Only a scan that has nothing new hands an empty list to the review screen, and the run
    is genuinely done: the audit and catalog phases already ran and wrote their pages. The CONTINUE
    button was gated on the list being non-empty, so it was disabled; Approve All Verified was itself
    disabled on an empty list, so the only button available could not be pressed and the run appeared
    to hang on the verify screen with no way to continue.
    """

    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = QWidget()
        self.addCleanup(close_qapp, self.root)
        self.app = sandbox_app(self, self.qapp)
        self.qapp.processEvents()
        self.view = self.app.window.views["review"]
        self.app.window.show("review")

    def test_the_continue_button_is_enabled_on_an_empty_list(self):
        self.view.load([])
        self.qapp.processEvents()
        self.assertTrue(
            self.view.continue_button.isEnabled(),
            "a scan with nothing new left no way to finish the run",
        )

    def test_the_continue_button_is_clickable_while_games_are_unresolved(self):
        from core.models import GameArchive

        # Mock QMessageBox.warning to capture the warning
        from unittest.mock import patch

        shown = {}
        def capture_warning(parent, title, message, buttons=0, defaultButton=0):
            shown["title"] = title
            shown["message"] = message

        with patch("PySide6.QtWidgets.QMessageBox.warning", side_effect=capture_warning):
            archive = GameArchive(
                self.app.config.library_root / "Game.zip",
                "Game",
                "game",
                "game",
                ".zip",
                (0,),
            )
            self.view.load([archive])
            self.qapp.processEvents()
            # Button should be enabled (clickable) so user can see what's needed
            self.assertTrue(self.view.continue_button.isEnabled())
            # Clicking it should show a message about what to do
            self.view.continue_to_organize()
            self.qapp.processEvents()
            self.assertIn("Steam identification required", shown.get("title", ""))
            self.assertIn("skip them first", shown.get("message", ""))

    def test_the_empty_list_says_the_run_is_done(self):
        self.view.load([])
        self.qapp.processEvents()
        self.assertIn("Continue to Organization", self.view.continue_button.text())
        self.assertIn("already ran", self.view.subtitle.text())
