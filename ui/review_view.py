"""The review screen: verify Steam matches, pick categories, accept games, and move to organization.

Shows a game list on the left (one GameCard per archive, filterable by status/category), and per-archive
detail on the right (metadata panel, category evidence panel, artwork panel). Actions: Accept, Skip,
Wrong Match, Approve All Verified, Use All Suggestions, Continue to Organization.

2026-12-23: Migrated from CustomTkinter to PySide6. Layout is defined in ui/forms/review_view.ui and
widget .ui files (game_list.ui, artwork_panel.ui, metadata_panel.ui, category_evidence_panel.ui) are
loaded at runtime via QUiLoader and injected into the screen placeholders. Visual design happens in
Qt Designer; behavior (callbacks, data binding, progress updates) lives here.
"""

from __future__ import annotations

from pathlib import Path
import logging
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QLineEdit, QComboBox, QMessageBox, QScrollArea, QVBoxLayout, QWidget

from .theme import load_ui, find_child, BG, PANEL, PANEL2, PANEL3, TEXT, MUTED, ACCENT_HI, ACCENT_HOVER, ENTRY_BG, BORDER, GREEN, ORANGE, human_size, QFrame as _QFrame, QLabel as _QLabel, QPushButton as _QPushButton, QLineEdit as _QLineEdit, QComboBox as _QComboBox, QScrollArea as _QScrollArea  # noqa: F401
from .custom_theme import panel, tooltip  # noqa: F401
from ui.widgets.game_list import GameList
from ui.widgets.metadata_panel import MetadataPanel
from ui.widgets.category_evidence_panel import CategoryEvidencePanel
from ui.widgets.artwork_panel import ArtworkPanel
from core.constants import ALL_CATEGORIES
from ui.theme import Tooltip  # noqa: F401

log = logging.getLogger(__name__)

_UI_DIR = Path(__file__).resolve().parent / "forms"


def _replace_placeholder(placeholder: QFrame, replacement: QFrame, logger=None) -> None:
    """Replace a placeholder widget in its parent layout with *replacement*."""
    parent = placeholder.parentWidget()
    layout = parent.layout()
    if layout is None:
        if logger:
            logger.warning("UI", "REPLACE_PLACEHOLDER_FAILED parent has no layout")
        return
    idx = layout.indexOf(placeholder)
    if idx < 0:
        return
    layout.removeWidget(placeholder)
    placeholder.deleteLater()
    layout.insertWidget(idx, replacement)


class ReviewView(QFrame):
    def __init__(self, parent, controller, state, logger, jobs, on_next=None, on_verified=None, on_verification_progress=None):
        super().__init__(parent)
        self.controller = controller
        self.state = state
        self.logger = logger
        self.jobs = jobs
        self.on_next = on_next
        self.on_verified = on_verified
        self.on_verification_progress = on_verification_progress
        self.selected = None
        self.verify_ctx = None
        self.archives = []
        self.search_text = ""
        self.filter_text = "All"
        self.mode_text = "New Only"

        # Load the screen layout from the .ui file (designed in Qt Designer).
        self._screen = load_ui(str(_UI_DIR / "review_view.ui"), self, logger=self.logger)
        # Override the .ui file's hardcoded minimumSize (1400x900) so the screen can
        # shrink on small displays and expand on large ones.
        self._screen.setMinimumSize(0, 0)
        # 2026-12-23: ReviewView is a plain QFrame with no layout of its own, so
        # self.layout() was None and addWidget crashed. Give it a layout that
        # holds the loaded .ui screen.
        self.setLayout(QVBoxLayout())
        self.layout().addWidget(self._screen, stretch=1)

        # --- references to widgets defined in review_view.ui ---
        self.progress = find_child(self._screen,QLabel, "progress", logger=self.logger)
        self.summary = find_child(self._screen,QLabel, "summary", logger=self.logger)
        self.search_entry = find_child(self._screen,QLineEdit, "searchEntry", logger=self.logger)
        self.search_entry.textChanged.connect(lambda *_: self._filters_changed())

        # Left: archive list (GameList Python instance replaces the .ui placeholder)
        list_placeholder = find_child(self._screen,QFrame, "gameListPlaceholder", logger=self.logger)
        self.game_list = GameList(list_placeholder.parentWidget(), on_select=self.select)
        _replace_placeholder(list_placeholder, self.game_list, logger=self.logger)

        # Right: scrollable detail area (defined in .ui as detailScroll)
        self.detail_scroll = find_child(self._screen,QScrollArea, "detailScroll", logger=self.logger)
        # The detailScroll's child widget holds the detail panels; find it and replace its placeholders
        detail_contents = self.detail_scroll.widget() if self.detail_scroll is not None else None
        if detail_contents is None:
            detail_contents = QWidget(self._screen)
            self.detail_scroll.setWidget(detail_contents)
        self.detail_frame = detail_contents
        self.detail_frame_layout = self.detail_frame.layout()
        if self.detail_frame_layout is None:
            self.detail_frame_layout = QVBoxLayout(self.detail_frame)

        # Widget panels: Python instances replace the .ui placeholders
        artwork_placeholder = find_child(self.detail_frame,QFrame, "artworkPanelPlaceholder", logger=self.logger)
        self.artwork_panel = ArtworkPanel(self.detail_frame)
        _replace_placeholder(artwork_placeholder, self.artwork_panel, logger=self.logger)
        # Give the artwork panel extra vertical stretch so the banner fills a generous
        # portion of the detail pane instead of being crushed by the meta/evidence panels.
        self.detail_frame_layout.setStretchFactor(self.artwork_panel, 2)

        meta_placeholder = find_child(self.detail_frame,QFrame, "metaPanelPlaceholder", logger=self.logger)
        self.meta_panel = MetadataPanel(self.detail_frame)
        _replace_placeholder(meta_placeholder, self.meta_panel, logger=self.logger)
        self.meta = self.meta_panel  # backward-compatible alias for tests that read self.view.meta

        evidence_placeholder = find_child(self.detail_frame,QFrame, "evidencePanelPlaceholder", logger=self.logger)
        self.evidence_panel = CategoryEvidencePanel(self.detail_frame)
        _replace_placeholder(evidence_placeholder, self.evidence_panel, logger=self.logger)

        # Edit row: title + category (from .ui placeholders)
        self.subtitle = find_child(self._screen,QLabel, "subtitle", logger=self.logger)
        self.status_badge = find_child(self._screen,QLabel, "statusBadge", logger=self.logger)
        self.title_entry = find_child(self._screen,QLineEdit, "titleEntry", logger=self.logger)
        self.research_btn = find_child(self._screen,QPushButton, "researchBtn", logger=self.logger)
        self.research_btn.clicked.connect(self.research_current)
        Tooltip(self.research_btn, "Re-lookup this game on Steam using the title above")

        self.category_combo = find_child(self._screen,QComboBox, "categoryCombo", logger=self.logger)
        self.category_combo.addItems(ALL_CATEGORIES)
        self.category_combo.currentTextChanged.connect(self._category_changed)

        self._no_selection = find_child(self._screen,QLabel, "noSelection", logger=self.logger)

        # Footer action buttons (from .ui)
        self.accept_detail_btn = find_child(self._screen,QPushButton, "acceptDetailBtn", logger=self.logger)
        self.accept_detail_btn.clicked.connect(self.accept_current)

        self.skip_detail_btn = find_child(self._screen,QPushButton, "skipDetailBtn", logger=self.logger)
        self.skip_detail_btn.clicked.connect(self.skip_current)

        self.wrong_match_detail_btn = find_child(self._screen,QPushButton, "wrongMatchDetailBtn", logger=self.logger)
        self.wrong_match_detail_btn.clicked.connect(self.wrong_match_current)

        self.use_all_btn = find_child(self._screen,QPushButton, "useAllBtn", logger=self.logger)
        self.use_all_btn.clicked.connect(self.use_all_suggestions)

        self.approve_all_button = find_child(self._screen,QPushButton, "approveAllButton", logger=self.logger)
        self.approve_all_button.clicked.connect(self.approve_all)

        self.continue_button = find_child(self._screen,QPushButton, "continueButton", logger=self.logger)
        self.continue_button.clicked.connect(self.continue_to_organize)
        Tooltip(self.continue_button, "Move accepted games to the Organize screen")

    # ------------------------------------------------------------------ loading

    def load(self, archives, download_artwork=True):
        """Render the review queue for archives that were already verified during scan.

        Steam lookup and artwork download now happen in the scan phase, so archives arrive
        here with their Steam matches and artwork already populated. This method only renders
        them; it does not re-verify.
        """
        self.archives = list(archives or [])
        self.game_list.set_items(self.archives)
        self._update_summary()
        self.selected = self.archives[0] if self.archives else None
        if self.selected is not None:
            self.select(self.selected)
        if self.continue_button is not None:
            self.continue_button.setEnabled(True)
        self._refresh_buttons()
        if not self.archives:
            self.subtitle.setText("The run is done — verification already ran and nothing new was found.  CONTINUE TO ORGANIZATION when ready.")
            self.status_badge.setText("")
            self._no_selection.show()

    def _update_summary(self):
        total = len(self.archives)
        verified = sum(1 for a in self.archives if a.steam.found)
        accepted = sum(1 for a in self.archives if a.decision.accepted)
        skipped = sum(1 for a in self.archives if a.decision.skipped)
        self.summary.setText(f"{total} total  •  {verified} verified  •  {accepted} accepted  •  {skipped} skipped")

    def _verification_progress(self, index, total, archive, steam_match, artwork=None, asset_event=None):
        self._update_summary()
        if asset_event is not None:
            state = asset_event.get("state", "")
            detail = asset_event.get("detail", "")
            asset = asset_event.get("asset", "")
            if state:
                self.progress.setText(f"{asset} {state}: {detail}")
        else:
            self.progress.setText("Verifying")
        if archive is self.selected:
            self.select(archive)
        self.game_list.refresh()

    def _refresh_buttons(self):
        have = self.selected is not None
        self.accept_detail_btn.setEnabled(have)
        self.skip_detail_btn.setEnabled(have)
        self.wrong_match_detail_btn.setEnabled(have)
        if have:
            a = self.selected
            if a.decision.accepted or a.decision.skipped:
                self.accept_detail_btn.setEnabled(False)
                self.skip_detail_btn.setEnabled(False)

    # ------------------------------------------------------------------ selection

    def select(self, archive):
        """Show the chosen archive's metadata in the detail pane."""
        self.selected = archive
        self.game_list.select_archive(archive)
        self._no_selection.hide()

        title = getattr(archive, "normalized_title", None) or getattr(archive, "display_name", None) or str(archive.path.name)
        steam = getattr(archive, "steam", None)
        decision = getattr(archive, "decision", None)
        size = getattr(archive, "size", 0) or 0
        copies = 1
        total_bytes = size
        copies_list = [archive]
        key = getattr(archive, "identity_key", None) or getattr(archive, "normalized_title", None) or title
        for other in getattr(self, "archives", []) or []:
            if other is archive:
                continue
            okey = getattr(other, "identity_key", None) or getattr(other, "normalized_title", None) or getattr(other, "display_name", None) or str(other.path.name)
            if okey == key:
                copies += 1
                total_bytes += getattr(other, "size", 0) or 0
                copies_list.append(other)
        size_text = f"{copies} copies  •  {human_size(total_bytes)} total" if copies > 1 else human_size(size) if size else "size unknown"
        self.subtitle.setText(f"{title}  •  {size_text}")

        # Status badge
        if decision and decision.skipped:
            self.status_badge.setText("SKIPPED — archive will remain untouched")
            self.status_badge.setStyleSheet(f"color: {MUTED}; font-weight: bold; font-size: 12px; background-color: {PANEL3}; border-radius: 8px; padding: 4px 10px;")
        elif steam and steam.found:
            self.status_badge.setText(f"STEAM MATCH — {steam.name} (AppID {steam.appid})")
            self.status_badge.setStyleSheet(f"color: {GREEN}; font-weight: bold; font-size: 12px; background-color: {PANEL2}; border-radius: 8px; padding: 4px 10px;")
        else:
            self.status_badge.setText("NO STEAM MATCH — review before organizing")
            self.status_badge.setStyleSheet(f"color: {ORANGE}; font-weight: bold; font-size: 12px; background-color: {PANEL2}; border-radius: 8px; padding: 4px 10px;")
        # Did-you-mean candidates when a misspelled filename still produced close Steam results
        candidates = getattr(steam, "candidates", None) if steam else None
        if candidates:
            names = "  •  ".join(f"{name} (AppID {appid})" for name, appid, score in candidates[:3])
            self.status_badge.setText(f"NO STEAM MATCH — did you mean: {names}")
            self.status_badge.setStyleSheet(f"color: {ORANGE}; font-weight: bold; font-size: 11px; background-color: {PANEL2}; border-radius: 8px; padding: 4px 10px;")

        # Artwork panel — show the matched game's Steam artwork
        self.artwork_panel.show(getattr(archive, "artwork", None))

        # Metadata panel
        self.meta_panel.show(archive, copies=copies_list if copies > 1 else None)

        # Evidence panel
        self.evidence_panel.show(decision, genres=getattr(steam, "genres", ()) if steam else ())

        # Edit fields
        self.title_entry.setText("")
        user_title = getattr(archive, "user_title", "") or ""
        self.title_entry.setText(user_title or title)
        if decision:
            self.category_combo.setCurrentText(decision.category or "Unsorted")

        self._refresh_buttons()

    # ------------------------------------------------------------------ actions on the current game

    def _next_unreviewed(self):
        """Return the next archive that still needs a decision, or None."""
        if not self.archives:
            return None
        start = self.archives.index(self.selected) if self.selected in self.archives else -1
        for offset in range(1, len(self.archives) + 1):
            idx = (start + offset) % len(self.archives)
            a = self.archives[idx]
            if not a.decision.accepted and not a.decision.skipped:
                return a
        return None

    def accept_current(self):
        """Accept the selected game and move to the next unreviewed one."""
        if not self.selected:
            return
        d = self.selected.decision
        d.accepted = True
        d.skipped = False
        d.changed_from_suggestion = True
        self.logger.info("REVIEW", f"ACCEPTED identity=[{self.selected.identity_key}] title=[{self.selected.display_name}]")
        self._commit_and_advance()

    def skip_current(self):
        """Skip the selected game and move to the next unreviewed one."""
        if not self.selected:
            return
        d = self.selected.decision
        d.skipped = True
        d.accepted = False
        d.changed_from_suggestion = True
        self.logger.info("REVIEW", f"SKIPPED identity=[{self.selected.identity_key}] title=[{self.selected.display_name}]")
        self._commit_and_advance()

    def wrong_match_current(self):
        """Clear the Steam match for the selected game and re-verify it."""
        if not self.selected:
            return
        a = self.selected
        steam_cls = type(a.steam)
        a.steam = steam_cls(found=False, appid="", name="", genres=[], categories=[], description="", tags=[], release_date="",
                           confidence="", source="", reason="", developer="", publisher="", score=0.0, artwork_url="", asset_urls={})
        a.decision.category = "Unsorted"
        a.decision.suggested_category = ""
        a.decision.accepted = False
        a.decision.skipped = False
        a.decision.changed_from_suggestion = False
        self.logger.info("REVIEW", f"WRONG_MATCH identity=[{a.identity_key}] title=[{a.display_name}] — cleared Steam match, re-verifying")
        controller = getattr(self, "controller", None)
        if controller is not None and hasattr(controller, "verify_one"):
            controller.verify_one(a, a.normalized_title, lambda result: self.select(result))
        self._refresh_buttons()
        self.select(a)
        self.game_list.refresh()

    def research_current(self):
        """Re-lookup the selected game on Steam using the title typed in the title box."""
        if not self.selected:
            return
        a = self.selected
        term = self.title_entry.text().strip()
        if not term:
            return
        self.logger.info("REVIEW", f"RESEARCH identity=[{a.identity_key}] title=[{a.display_name}] term=[{term}]")
        controller = getattr(self, "controller", None)
        if controller is not None and hasattr(controller, "verify_one"):
            controller.verify_one(a, term, lambda result: self.select(result))
        self._refresh_buttons()
        self.select(a)

    def _commit_and_advance(self):
        """Persist the current decision, refresh the list, and move to the next unreviewed game.
        When the last game is accepted or skipped, continue to organization automatically."""
        self.game_list.refresh()
        nxt = self._next_unreviewed()
        if nxt is not None:
            self.select(nxt)
        else:
            self.selected = None
            self.subtitle.setText("All games reviewed. Continuing to organization...")
            self.status_badge.setText("")
            self._no_selection.show()
            # Auto-advance to organization instead of requiring a button press.
            if self.on_next is not None:
                self.on_next()
        self._update_summary()
        self._refresh_buttons()

    def use_all_suggestions(self):
        """Apply every suggested category to the archives that still need one."""
        count = 0
        for a in self.archives:
            if not a.decision.accepted and not a.decision.skipped:
                suggested = a.decision.suggested_category or a.decision.category or "Unsorted"
                a.decision.category = suggested
                a.decision.changed_from_suggestion = True
                count += 1
        self.logger.info("REVIEW", f"USE_ALL_SUGGESTIONS count={count}")
        self.game_list.refresh()
        self._update_summary()
        self._refresh_buttons()

    def approve_all(self):
        """Accept every verified game that has not been decided yet."""
        count = 0
        for a in self.archives:
            if a.steam.found and not a.decision.accepted and not a.decision.skipped:
                a.decision.accepted = True
                a.decision.skipped = False
                a.decision.changed_from_suggestion = True
                count += 1
        self.logger.info("REVIEW", f"APPROVE_ALL_VERIFIED count={count}")
        self.game_list.refresh()
        self._update_summary()
        self._refresh_buttons()

    # ------------------------------------------------------------------ filtering

    def _filters_changed(self, selected_filter=None):
        """Re-run the review filters when the search text or filter changes."""
        text = self.search_entry.text()
        mode = selected_filter if selected_filter is not None else self.filter_text
        self.filter_text = mode
        self.game_list.set_filter(text, mode)
        self._update_summary()

    def _category_changed(self):
        """Apply the selected category to the currently selected game."""
        if not self.selected:
            return
        category = self.category_combo.currentText()
        if not category or category == "Unsorted":
            return
        d = self.selected.decision
        old_category = d.category or ""
        d.category = category
        d.changed_from_suggestion = True
        self.logger.info("REVIEW", f"CATEGORY_CHANGED identity=[{self.selected.identity_key}] title=[{self.selected.display_name}] category=[{old_category}] -> [{category}]")
        self.game_list.refresh()
        self._update_summary()

    # ------------------------------------------------------------------ hand-off

    def continue_to_organize(self):
        """Gate the hand-off to organization: archives without a Steam match must be skipped first."""
        unresolved = [a for a in self.archives if not getattr(getattr(a, "steam", None), "found", False)]
        if unresolved:
            QMessageBox.warning(
                self,
                "Steam identification required",
                "Some archives were not identified on Steam. skip them first, then continue to organization.",
            )
            return
        if self.on_next is not None:
            self.on_next()

    def cancel_lookup(self):
        """Cancel the in-flight verification pass, if any."""
        ctx = self.verify_ctx
        if ctx is not None:
            try:
                ctx.cancel()
            except Exception:
                pass
            self.verify_ctx = None

    def shutdown(self):
        """Tear down any in-flight verification lookups before the window closes."""
        self.cancel_lookup()
