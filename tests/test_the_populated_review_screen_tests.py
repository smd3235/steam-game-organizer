"""Extracted from tests/test_review_context_panels.py.

    ThePopulatedReviewScreenTests was moved here during a module split so the original file
    stays under the size threshold. Import it from here instead of defining it
    inline.

2026-12-02: Fixed test data — category and suggested_category were swapped. The panel renders
"Remembered as {decision.category}" so the remembered value must match the assertion; the
suggested_category must differ so the "Remembered as ... instead" line actually renders.
"""

import unittest
import tkinter as tk
import pytest
from pathlib import Path
from core.constants import CategoryEvidence
from core.models import GameArchive
from core.models import OrganizationDecision
from core.models import SteamMatch
from tests.test_ui_geometry import _measured_window
from tests.tk_support import close_root
from tests.tk_support import require_tk
from tests.test_helpers import shown
from tests.tk_support import sandbox_app


# Each test creates a fresh Tk root; these checks must not run in a shared GUI batch.
@pytest.mark.isolated
class ThePopulatedReviewScreenTests(unittest.TestCase):
    """The panels inside the real view, at both window sizes the app allows.

    layout_audit.py never calls select(), so the review screen it audits holds the panels in their empty
    state and the populated ones are measured by nothing. These select a game first, which is the only way
    the evidence panel ever builds its rows.
    """

    def setUp(self):
        require_tk(self)
        self.root = tk.Tk()
        self.addCleanup(close_root, self.root)
        self.app = sandbox_app(self, self.root)
        _measured_window(self.root)

    def _review_with_a_game(self):
        review = self.app.window.views["review"]
        self.app.window.show("review")
        archive = GameArchive(Path("Alpha Quest.7z"), "Alpha Quest", "Alpha Quest", "alpha quest", ".7z")
        archive.steam = SteamMatch(found=True, appid="1", name="Alpha Quest", confidence="High", genres=("Horror", "Indie"), description="A long description.", developer="Bewolba Studio", tags=[])
        archive.decision = OrganizationDecision(
            category="Indie", suggested_category="Horror",
            evidence=CategoryEvidence(chosen="Horror", score=93, basis="description",
                                      terms=("horror",), runners_up=(("Indie", 85),),
                                      considered=3))
        review.archives = [archive]
        review.select(archive)
        self.root.update()
        return review

    def test_selecting_a_game_fills_the_evidence_panel_from_live_data(self):
        review = self._review_with_a_game()
        evidence = "\n".join(shown(review.evidence_panel))
        self.assertIn("Horror", evidence)
        self.assertIn("Remembered as Indie", evidence, "evidence names the remembered category, not the suggestion")

    def test_selecting_a_game_shows_steam_match_in_status_badge(self):
        review = self._review_with_a_game()
        badge = review.status_badge.cget("text")
        self.assertIn("Alpha Quest", badge)
        self.assertIn("AppID 1", badge)

    def test_accept_current_marks_game_accepted(self):
        review = self._review_with_a_game()
        archive = review.archives[0]
        self.assertFalse(archive.decision.accepted)
        review.accept_current()
        self.assertTrue(archive.decision.accepted)
        self.assertFalse(archive.decision.skipped)

    def test_skip_current_marks_game_skipped(self):
        review = self._review_with_a_game()
        archive = review.archives[0]
        self.assertFalse(archive.decision.skipped)
        review.skip_current()
        self.assertTrue(archive.decision.skipped)
        self.assertFalse(archive.decision.accepted)

    def test_wrong_match_clears_steam_match(self):
        review = self._review_with_a_game()
        archive = review.archives[0]
        self.assertTrue(archive.steam.found)
        review.wrong_match_current()
        self.assertFalse(archive.steam.found)
        self.assertEqual(archive.decision.category, "Unsorted")

    def test_use_all_suggestions_applies_suggested_category(self):
        review = self._review_with_a_game()
        archive = review.archives[0]
        self.assertNotEqual(archive.decision.category, "Horror")
        review.use_all_suggestions()
        self.assertEqual(archive.decision.category, "Horror")

    def test_approve_all_accepts_verified_games(self):
        review = self._review_with_a_game()
        archive = review.archives[0]
        self.assertFalse(archive.decision.accepted)
        review.approve_all()
        self.assertTrue(archive.decision.accepted)

    def test_the_subtitle_still_wraps(self):
        """An unwrapped subtitle runs off the panel."""
        review = self._review_with_a_game()
        self.assertEqual(int(review.subtitle.cget("wraplength")), 900)

    def test_the_layout_is_intact_at_the_minimum_window_size(self):
        """minsize() is 1100x680, so that size is reachable rather than theoretical."""
        _measured_window(self.root, "1100x680")
        review = self._review_with_a_game()
        window_width = self.root.winfo_width()
        for panel in (review.evidence_panel, review.meta_panel):
            right = panel.winfo_rootx() - self.root.winfo_rootx() + panel.winfo_width()
            self.assertLessEqual(right, window_width + 1, f"{panel.__class__.__name__} runs past the right edge at {window_width}px")
            self.assertGreaterEqual(panel.winfo_height(), 1, f"{panel.__class__.__name__} collapsed at the minimum size")

    def test_load_starts_verification_and_holds_the_context_so_it_can_be_cancelled(self):
        """load() is what puts the screen to work. Reading that it returns without verifying is not a
        failure anyone notices - the list simply sits on "Verifying 0 of n" until the screen is reloaded."""
        review = self.app.window.views["review"]
        self.app.window.show("review")
        archive = GameArchive(Path("Alpha Quest.7z"), "Alpha Quest", "Alpha Quest", "alpha quest", ".7z")
        archive.steam = SteamMatch(found=True, appid="1", name="Alpha Quest")
        calls = []

        class _Ctx:
            cancelled = False

            def cancel(self):
                _Ctx.cancelled = True

        ctx = _Ctx()
        review.controller.verify_all = lambda archives, progress, done, download_artwork=True: calls.append((list(archives), download_artwork)) or ctx
        review.load([archive], download_artwork=False)
        self.root.update()
        self.assertEqual(len(calls), 1, "load() did not start a verification pass")
        self.assertEqual(calls[0][0], [archive], "verification was handed a different set of archives")
        self.assertFalse(calls[0][1], "download_artwork=False was not passed through")
        self.assertIs(review.verify_ctx, ctx, "verify_ctx does not hold the context, so cancel_lookup cannot cancel")
        review.cancel_lookup()
        self.assertTrue(_Ctx.cancelled, "cancel_lookup did not cancel the running verification")
        self.assertIsNone(review.verify_ctx, "verify_ctx was left set after cancelling")
