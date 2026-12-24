"""The done screen: final run summary with per-archive conversion results, artwork links, and action buttons.

DoneView shows the outcome of an organize run: which archives were converted, skipped, failed, or
not needed, with per-file byte savings and folder links. It also offers Undo (roll back the whole
run), Open Library, and Scan Again actions.

Layout is defined in ui/forms/done_view.ui and widgets are found at runtime via findChild().
Visual design happens in Qt Designer; behavior (callbacks, data binding) lives here.

2026-12-23: Migrated from CustomTkinter to PySide6. Layout now loaded from done_view.ui via QUiLoader;
CTkFrame/CTkLabel/CTkButton/CTkTextbox/panel replaced with QFrame/QLabel/QPushButton/QTextEdit;
grid()/pack() replaced with QGridLayout/QVBoxLayout/QHBoxLayout in the .ui file;
configure(state=...) replaced with setEnabled()/setReadOnly(); configure(text=...) replaced with setText();
delete/insert replaced with clear()/setPlainText().
"""

from __future__ import annotations

from pathlib import Path
import logging
import shutil
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QTextEdit, QVBoxLayout

from .theme import load_ui, find_child, BG, CYAN, DANGER, DANGER_HOVER, DANGER_TEXT, GREEN, MUTED, ORANGE, PANEL, PANEL2, PANEL3, RED, TEXT, ACCENT_HI, human_size, QFrame as _QFrame, QLabel as _QLabel, QPushButton as _QPushButton, QTextEdit as _QTextEdit  # noqa: F401
from ui.theme import panel  # noqa: F401

log = logging.getLogger(__name__)

# Outcome styling for the run report. Failures are the loudest thing on the screen on purpose: they are the
# only rows the user has to act on, so they must never be scrolled past unnoticed.
CONVERSION_BADGE = {
    "converted": ("converted to 7Z", GREEN),
    "rebuilt": ("rebuilt as 7Z", CYAN),
    "skipped": ("left as-is", ORANGE),
    "failed": ("FAILED", RED),
    "not_needed": ("already correct", MUTED),
    "archived": ("filed under Archive/", MUTED),
    "pending": ("", MUTED),
}


def badge_for(status):
    """Label for a conversion status. The named sections carry their own wording in their headings, but the
    catch-all NO CONVERSION RESULT section has to describe whatever status it finds, so it reads the label
    from here instead of inventing one. Unknown statuses fall back to the raw status text."""
    return CONVERSION_BADGE.get(status, CONVERSION_BADGE["pending"])


def _saved_bytes(note):
    """Bytes actually reclaimed by one conversion.

    Only meaningful once both sizes are known. A rebuild of an existing .7z has no saving, and a failed or
    skipped conversion saved nothing, so reporting a number there would be inventing one.
    """
    before = int(getattr(note, "source_size", 0) or 0)
    after = int(getattr(note, "final_size", 0) or 0)
    return before - after if before > after > 0 else 0


def _saved_label(note):
    """Human-readable size delta for one conversion.

    Positive deltas show as 'saved', negative ones as 'expanded by' (an archive that
    grew is worth flagging rather than hiding), and a zero or no-data conversion
    yields nothing — inventing a number there would be worse than silence.
    """
    saved = _saved_bytes(note)
    before = int(getattr(note, "source_size", 0) or 0)
    after = int(getattr(note, "final_size", 0) or 0)
    if saved > 0:
        share = f" ({saved / before:.0%})" if before else ""
        return f"saved {human_size(saved)}{share}"
    if before and after and after > before:
        share = f" ({abs(after - before) / before:.0%})"
        return f"expanded by {human_size(after - before)}{share}"
    return ""


_UI_DIR = Path(__file__).resolve().parent / "forms"


def _replace_placeholder(placeholder, replacement):
    """Replace a placeholder widget in its parent layout with *replacement*."""
    parent = placeholder.parentWidget()
    layout = parent.layout()
    if layout is None:
        return
    idx = layout.indexOf(placeholder)
    if idx < 0:
        return
    layout.removeWidget(placeholder)
    placeholder.deleteLater()
    layout.insertWidget(idx, replacement)


class DoneView(QFrame):
    def __init__(self, parent, on_scan, on_undo=None, on_open_library=None, state=None, rollback=None, config=None, on_scan_artwork=None, logger=None):
        super().__init__(parent)
        self.logger = logger
        self.on_scan = on_scan
        self.on_undo = on_undo
        self.on_open_library = on_open_library
        self.state = state
        # The rollback service and the library path are asked for directly rather than read off the state
        # snapshot, which never carried them. They used to be pulled out of it with getattr(snap,'config') and
        # getattr(snap,'rollback_pending') - two names AppState has never had, so both silently read None and the
        # screen reported "nothing to undo" and an em dash for the library on every run, including a run with a
        # full journal waiting to be rolled back. That is the one fact on this screen a user comes to check.
        # The whole config is held rather than the one path, because a Path is an immutable snapshot: MainWindow
        # rebinds config.library_root when the Games directory changes and pushes the new value into the scan
        # screen, and a value taken here at construction could never follow it - this screen would name the
        # previous directory and report the previous volume's free space for the rest of the session.
        self.rollback = rollback
        self.config = config
        self.on_scan_artwork = on_scan_artwork

        # Load the screen layout from the .ui file (designed in Qt Designer).
        self._screen = load_ui(str(_UI_DIR / "done_view.ui"), self, logger=self.logger)
        # Override the .ui file's hardcoded minimumSize (1400x900) so the screen can
        # shrink on small displays and expand on large ones.
        self._screen.setMinimumSize(0, 0)
        # 2026-12-23: DoneView is a plain QFrame with no layout of its own,
        # so self.layout() was None and addWidget crashed. Give it a layout that
        # holds the loaded .ui screen.
        self.setLayout(QVBoxLayout())
        self.layout().addWidget(self._screen, stretch=1)

        # --- references to widgets defined in done_view.ui ---
        self.summary = find_child(self._screen, QLabel, "summary", logger=self.logger)

        # Facts rail values (undo count, library root, free space)
        facts_frame = find_child(self._screen, QFrame, "facts", logger=self.logger)
        self.facts = {}
        self.facts["undo"] = find_child(facts_frame, QLabel, "undoVal", logger=self.logger)
        self.facts["where"] = find_child(facts_frame, QLabel, "whereVal", logger=self.logger)
        self.facts["free"] = find_child(facts_frame, QLabel, "freeVal", logger=self.logger)

        # Results list
        self.result_list = find_child(self._screen, QTextEdit, "resultList", logger=self.logger)
        self.result_list.setReadOnly(True)

        # Action bar buttons
        self.undo_btn = find_child(self._screen,QPushButton, "undoBtn", logger=self.logger)
        self.undo_btn.clicked.connect(self._undo)
        self.undo_btn.setEnabled(False)

        open_lib_btn = find_child(self._screen,QPushButton, "openLibBtn", logger=self.logger)
        open_lib_btn.clicked.connect(self._open_library)

        scan_btn = find_child(self._screen,QPushButton, "scanBtn", logger=self.logger)
        scan_btn.clicked.connect(self.on_scan)

        if self.on_scan_artwork is not None:
            scan_art_btn = find_child(self._screen,QPushButton, "scanArtBtn", logger=self.logger)
            scan_art_btn.clicked.connect(self.on_scan_artwork)

    def show(self, games):
        """Render the done summary: per-archive conversion results with badges, plus the facts rail."""
        self._paint_facts()
        games = list(games or [])
        total = len(games)
        converted = sum(1 for g in games if getattr(getattr(g, "conversion", None), "status", "") == "converted")
        rebuilt = sum(1 for g in games if getattr(getattr(g, "conversion", None), "status", "") == "rebuilt")
        skipped = sum(1 for g in games if getattr(getattr(g, "conversion", None), "status", "") == "skipped")
        failed = sum(1 for g in games if getattr(getattr(g, "conversion", None), "status", "") == "failed")
        not_needed = sum(1 for g in games if getattr(getattr(g, "conversion", None), "status", "") == "not_needed")
        artwork_count = 0
        for game in games:
            artwork = getattr(game, "artwork", None)
            if artwork is not None:
                artwork_count += len(artwork.files())

        lines = [
            f"Run complete — {total} game(s) organized: {converted} converted, {rebuilt} rebuilt, {skipped} skipped, {not_needed} already correct",
            f"{failed} failed, {artwork_count} artwork file(s) copied.",
            "",
        ]
        self.summary.setText(lines[0] + " " + f"{failed} failed, {artwork_count} artwork copied.")
        for game in games:
            note = getattr(game, "conversion", None)
            status = getattr(note, "status", "pending") if note else "pending"
            label, color = badge_for(status)
            name = getattr(game, "display_name", None) or str(game.path.name)
            saved = _saved_label(note) if note else ""
            message = getattr(note, "message", "") if note else ""
            free = getattr(note, "free_bytes_at_failure", 0) if note else 0
            extra = ""
            if message:
                extra += f"  —  {message}"
            if status == "failed" and free:
                extra += f"  —  {human_size(free)} free at failure"
            lines.append(f"{name}  •  {label}{saved}{extra}")
        self.result_list.setReadOnly(False)
        self.result_list.clear()
        self.result_list.setPlainText("\n".join(lines))
        self.result_list.setReadOnly(True)

    def _paint_facts(self, durations=None, copies=None, notes=None):
        """Paint the RUN FACTS rail from the run's real outputs, never from a stale state snapshot."""
        pending = 0
        rollback = getattr(self, "rollback", None)
        if rollback is not None and getattr(rollback, "pending_count", None) is not None:
            try:
                pending = int(rollback.pending_count())
            except Exception:
                pending = 0
        self.facts["undo"].setText(f"{pending} move(s)")
        self.undo_btn.setEnabled(pending > 0)
        config = getattr(self, "config", None)
        library_root = getattr(config, "library_root", None) if config is not None else None
        if library_root is not None:
            self.facts["where"].setText(str(library_root))
            try:
                self.facts["free"].setText(human_size(shutil.disk_usage(str(library_root)).free))
            except Exception:
                self.facts["free"].setText("—")
        else:
            self.facts["where"].setText("—")
            self.facts["free"].setText("—")

    def _undo(self):
        if self.on_undo is not None:
            self.on_undo()

    def _open_library(self):
        if self.on_open_library is not None:
            self.on_open_library()
