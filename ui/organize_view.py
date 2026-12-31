"""The organize screen: takes accepted archives, converts ZIP/RAR to 7z, moves them into category folders,
writes artwork and catalog pages, and shows a live per-file progress bar with per-stage timing.

OrganizeView displays the batch organization run with a per-file timeline (Move/Extract/Compress/Verify),
a progress bar split across stages, and a live activity feed. It owns the on_done callback that MainWindow
wires to show the Done screen once organization completes.

Layout is defined in ui/forms/organize_view.ui and widgets are found at runtime via findChild().
Visual design happens in Qt Designer; behavior (callbacks, data binding, progress updates) lives here.

2026-12-23: Migrated from CustomTkinter to PySide6. Layout now loaded from organize_view.ui via QUiLoader;
CTkFrame/CTkLabel/CTkButton/CTkCheckBox/CTkTextbox/panel/pill replaced with QFrame/QLabel/QPushButton/
QCheckBox/QTextEdit; grid()/pack() replaced with QGridLayout/QVBoxLayout/QHBoxLayout in the .ui file;
ctk.BooleanVar replaced with QCheckBox.isChecked(); after() replaced with QTimer.singleShot();
grid_remove()/grid() replaced with hide()/show(); messagebox replaced with QMessageBox;
winfo_toplevel() replaced with self.window().
"""

from __future__ import annotations

import ctypes
import time
import logging
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QFrame, QLabel, QPushButton, QCheckBox, QTextEdit,
    QVBoxLayout, QHBoxLayout, QGridLayout, QMessageBox,
)

from .phase_timeline import PhaseTimeline
from .theme import load_ui, find_child, ACCENT_HI, ACCENT_HOVER, BG, BORDER, CYAN, DANGER, DANGER_HOVER, DANGER_TEXT, ENTRY_BG, GREEN, MUTED, ORANGE, PANEL, PANEL2, RED, TEXT, human_size, pill, QFrame as _QFrame, QLabel as _QLabel, QPushButton as _QPushButton, QCheckBox as _QCheckBox, QTextEdit as _QTextEdit  # noqa: F401
from ui.theme import Tooltip  # noqa: F401

log = logging.getLogger(__name__)

# Visual treatment per processing stage. 'failed' is deliberately the loudest color so a conversion that
# did not happen is impossible to miss while scrolling past.
STAGE_STYLE = {
    "organizing": (ACCENT_HI, "ORGANIZING"),
    "extracting": (CYAN, "EXTRACTING"),
    "compressing": (ACCENT_HI, "COMPRESSING"),
    "verifying": (CYAN, "VERIFYING"),
    "converted": (GREEN, "CONVERTED"),
    "skipped": (ORANGE, "SKIPPED"),
    "failed": (RED, "FAILED"),
}

# The per-file pipeline, in order. A stage timeline shows where the current archive is instead of relying on
# one overwritable sentence, so a slow LZMA2 compress reads as progress rather than as a hang.
STAGE_PHASES = (("move", "Move"), ("extract", "Extract"), ("compress", "Compress"), ("verify", "Verify"))
STAGE_TO_PHASE = {"organizing": "move", "extracting": "extract", "compressing": "compress", "verifying": "verify"}
PHASE_KIND = {"extracting": "info", "compressing": "info", "verifying": "info", "converted": "good", "skipped": "warn", "failed": "bad", "organizing": "info"}

# What share of one archive's wall-clock each stage actually costs, and where that stage starts within the
# archive. Measured from real runs: extraction is I/O bound and quick, LZMA2 compression dominates, and
# verification is a short read-back. Without these weights the bar jumped 34% -> 72% on a stage change and
# then sat frozen for the several minutes a large compress genuinely takes. Named for the bar it drives, because
# the scan bar weighs the same stages differently and the two used to share one name with different numbers.
ORGANIZE_STAGE_SPAN = {"extracting": (0.00, 0.30), "compressing": (0.30, 0.85), "verifying": (0.85, 1.00), "organizing": (0.00, 0.10)}

_UI_DIR = Path(__file__).resolve().parent / "forms"


def _replace_placeholder(placeholder, replacement, logger=None):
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


class OrganizeView(QFrame):
    def __init__(self, parent, controller, state, on_done, on_cancel=None, on_start=None, logger=None):
        super().__init__(parent)
        self.logger = logger
        self.controller = controller
        self.state = state
        self.on_done = on_done
        self.on_cancel = on_cancel
        self.on_start = on_start
        self.ctx = None
        self.preview_only = False
        self.started_at = 0.0
        self.done_bytes = 0
        self.total_bytes = 0
        self.stage_counts = {}
        self.convert_total = 0
        self.convert_seen = set()
        self.current = None
        self._reset_live_state()

        # Load the screen layout from the .ui file (designed in Qt Designer).
        self._screen = load_ui(str(_UI_DIR / "organize_view.ui"), self, logger=self.logger)
        # Override the .ui file's hardcoded minimumSize (1400x900) so the screen can
        # shrink on small displays and expand on large ones.
        self._screen.setMinimumSize(0, 0)
        # 2026-12-23: OrganizeView is a plain QFrame with no layout of its own,
        # so self.layout() was None and addWidget crashed. Give it a layout that
        # holds the loaded .ui screen.
        self.setLayout(QVBoxLayout())
        self.layout().addWidget(self._screen, stretch=1)

        # --- references to widgets defined in organize_view.ui ---
        self.plan_label = find_child(self._screen,QLabel, "planLabel", logger=self.logger)
        self.start_btn = find_child(self._screen,QPushButton, "startBtn", logger=self.logger)
        self.start_btn.clicked.connect(self.start_organize)
        self.cancel_btn = find_child(self._screen,QPushButton, "cancelBtn", logger=self.logger)
        self.cancel_btn.clicked.connect(self.cancel_run)
        self.cancel_btn.setEnabled(False)
        self.preview_var = find_child(self._screen,QCheckBox, "previewVar", logger=self.logger)
        self.preview_var.setChecked(self.preview_only)
        self.preview_var.stateChanged.connect(self._toggle_preview)

        # Plan text area
        self.list = find_child(self._screen,QTextEdit, "list", logger=self.logger)
        self.list.setReadOnly(True)

        # Live per-file panel (replaces work placeholder)
        work_placeholder = find_child(self._screen,QFrame, "work", logger=self.logger)
        self.work = QFrame(self._screen)
        self.work.setStyleSheet(f"background-color: {PANEL2}; border: 1px solid {BORDER}; border-radius: 4px;")
        work_layout = QGridLayout(self.work)
        work_layout.setContentsMargins(0, 0, 0, 0)
        work_layout.setSpacing(0)
        work_layout.setColumnStretch(0, 1)
        work_layout.setRowStretch(2, 1)
        self.work.hide()
        _replace_placeholder(work_placeholder, self.work, logger=self.logger)

        # ── HEADER ── Stage pill + file name + game name
        header_frame = QFrame(self.work)
        header_frame.setStyleSheet(f"background-color: {PANEL2}; border: none;")
        header_layout = QHBoxLayout(header_frame)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(10)
        work_layout.addWidget(header_frame, 0, 0)

        self.stage_pill = pill(header_frame, "WORKING", "muted")
        header_layout.addWidget(self.stage_pill)

        self.file_label = find_child(self._screen,QLabel, "fileLabel", logger=self.logger)
        self.file_label.setStyleSheet(f"color: {TEXT}; font-weight: bold; font-size: 12px; background-color: {PANEL2};")
        header_layout.addWidget(self.file_label, stretch=1)

        # Per-file stage timeline and live feed
        self.timeline = PhaseTimeline(self.work, STAGE_PHASES)
        work_layout.addWidget(self.timeline, 1, 0)

        feed_frame = QFrame(self.work)
        feed_frame.setStyleSheet(f"background-color: {PANEL2}; border: none;")
        feed_layout = QVBoxLayout(feed_frame)
        feed_layout.setContentsMargins(0, 0, 0, 0)
        feed_layout.setSpacing(0)
        work_layout.addWidget(feed_frame, 2, 0)

        self.feed = find_child(self._screen,QTextEdit, "feed", logger=self.logger)
        self.feed.setReadOnly(True)
        self.feed.setMaximumHeight(105)
        feed_layout.addWidget(self.feed)

        # Footer: live metrics (stage progress) and pressure (level + current entry + RAM/swap).
        footer = QFrame(self.work)
        footer.setStyleSheet(f"background-color: {PANEL2}; border: none;")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 0, 0, 0)
        footer_layout.setSpacing(0)
        work_layout.addWidget(footer, 3, 0)

        self.pressure = find_child(self._screen,QLabel, "pressure", logger=self.logger)
        self.metrics = find_child(self._screen,QLabel, "metrics", logger=self.logger)

    def _clear_feed(self):
        self.feed.clear()

    def _feed(self, text):
        self.feed.append(text)
        scrollbar = self.feed.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def progress_update(self, event):
        """Render one per-file pipeline event into the timeline and feed."""
        stage = event.get("stage", "")
        file = event.get("file", "")
        message = event.get("message", "")
        key = STAGE_TO_PHASE.get(stage)
        # When a new stage starts, the previous stage is genuinely finished.
        if key and key in self.timeline.states:
            if self.timeline.states.get(key) != "active":
                # Mark any previously active phase as done before starting the new one.
                for k, v in list(self.timeline.states.items()):
                    if v == "active":
                        self.timeline.done(k)
            self.timeline.start(key)
        if stage == "converted":
            if key and key in self.timeline.states:
                self.timeline.done(key)
        if stage == "failed":
            # The stage that died is marked failed; earlier stages are done, later ones pending.
            # Find the currently active phase and fail it.
            for k, v in list(self.timeline.states.items()):
                if v == "active":
                    self.timeline.fail(k)
                    break
        if message:
            self._feed(message)
        elif file:
            parts = [f"{stage}: {file}"]
            tool_file = event.get("tool_file")
            if tool_file:
                parts.append(Path(str(tool_file)).name)
            tool_percent = event.get("tool_percent")
            if tool_percent is not None:
                parts.append(f"{tool_percent}%")
            self._feed(" • ".join(parts))
        # Update the stage pill so the left edge of the panel always names the current phase.
        stage_label = STAGE_TO_PHASE.get(stage, stage)
        if stage_label:
            self.stage_pill.setText(stage_label.upper())
            bg, fg = STAGE_STYLE.get(stage, (ACCENT_HI, "white"))
            self.stage_pill.setStyleSheet(
                f"background-color: {bg}; color: {fg}; border-radius: 12px; padding: 4px 10px; font-weight: bold;")
        # Live pressure line: level + current entry + RAM/swap.
        level = event.get("level")
        tool_file = event.get("tool_file")
        if level is not None or tool_file:
            parts = []
            if level is not None:
                parts.append(f"7z level {level}")
            if tool_file:
                parts.append(tool_file)
            ram, swap = self._read_ram_swap()
            if ram is not None and swap is not None:
                parts.append(f"RAM {human_size(ram)} free / swap {human_size(swap)}")
            self.pressure.setText(" • ".join(parts))
        # Live metrics: stage progress percent.
        tool_percent = event.get("tool_percent")
        if tool_percent is not None:
            self.metrics.setText(f"{tool_percent}%")

    def _read_ram_swap(self):
        """Read available RAM and swap/page-file bytes from the Windows kernel, or (None, None)."""
        try:

            class _Status(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                            ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                            ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                            ("ullAvailExtendedVirtual", ctypes.c_uint64)]

            status = _Status()
            status.dwLength = ctypes.sizeof(status)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None, None
            return int(status.ullAvailPhys), int(status.ullAvailPageFile)
        except (AttributeError, OSError, TypeError, ValueError):
            return None, None

    def _reset_live_state(self):
        """Reset the live per-run telemetry so a new run never inherits the last run's numbers."""
        self.ctx = None
        self.started_at = 0.0
        self.done_bytes = 0
        self.total_bytes = 0
        self.stage_counts = {}

    def set_preview_only(self, value):
        """Remember whether this run is preview-only (no files are actually moved or written)."""
        self.preview_only = bool(value)
        self.preview_var.setChecked(self.preview_only)

    def _toggle_preview(self, state):
        self.preview_only = self.preview_var.isChecked()

    def refresh(self):
        """Rebuild the organize plan text from the current scan result and render it into the list."""
        archives = []
        state = getattr(self, "state", None)
        if state is not None:
            snapshot = state.get()
            scan_result = getattr(snapshot, "scan_result", None)
            if scan_result is not None:
                archives = list(getattr(scan_result, "archives", []) or [])
        accepted = [a for a in archives if a.decision.accepted and not a.decision.skipped]
        lines = []
        for archive in accepted:
            name = getattr(archive, "display_name", None) or getattr(archive, "normalized_title", None) or str(archive.path.name)
            steam = getattr(archive, "steam", None)
            steam_name = getattr(steam, "name", "") if steam else ""
            category = archive.decision.category or "Unsorted"
            size = getattr(archive, "size", 0) or 0
            artwork = getattr(archive, "artwork", None)
            has_art = artwork is not None and len(getattr(artwork, "files", lambda: [])()) > 0
            lines.append(f"{name}  •  {steam_name}  •  {category}  •  {size:,} bytes  •  {'artwork included' if has_art else 'artwork unavailable'}")
        self.list.setReadOnly(False)
        self.list.clear()
        if lines:
            self.list.setPlainText("\n".join(lines))
        else:
            self.list.setPlainText("No accepted games yet. Review games on the Review page, then return here.")
        self.list.setReadOnly(True)
        self.plan_label.setText(f"{len(accepted)} game(s) accepted and ready to organize" if accepted else "No accepted games yet — review games first.")
        self.start_btn.setEnabled(bool(accepted))

    def start_organize(self):
        """Kick off the organize run: mark busy, gather accepted archives, and call the controller."""
        if self.ctx is not None:
            return
        archives = []
        state = getattr(self, "state", None)
        if state is not None:
            snapshot = state.get()
            scan_result = getattr(snapshot, "scan_result", None)
            if scan_result is not None:
                archives = [a for a in getattr(scan_result, "archives", []) or [] if a.decision.accepted and not a.decision.skipped]
        if not archives:
            return
        destination = ""
        config = getattr(self.controller, "config", None)
        if config is not None:
            destination = str(config.library_root or "")
        if not destination or not Path(destination).is_dir():
            QMessageBox.information(
                self.window(),
                "Library folder required",
                "Choose a valid Games library folder before organizing.",
            )
            return
        if self.on_start is not None:
            self.on_start("Organizing…")
        self.started_at = time.monotonic()
        self.work.show()
        self.start_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.timeline.reset()
        self._clear_feed()
        self.file_label.setText("")
        self.stage_pill.setText("WORKING")

        def done(result_archives):
            self._organize_done(result_archives)

        def on_progress(event):
            QTimer.singleShot(0, lambda: self.progress_update(event))

        self.ctx = self.controller.organize(archives, destination, done, on_progress=on_progress)

    def cancel_run(self):
        """Request cancellation of the in-flight organize run."""
        if self.ctx is not None:
            try:
                self.ctx.cancel()
            except Exception:
                pass
        if self.on_cancel is not None:
            self.on_cancel()
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("Stopping…")

    def show_cancel_requested(self, message):
        # The footer is outside the active view, so mirror cancellation in the live organize panel.
        self.stage_pill.setText("STOPPING")
        self._feed(message)

    def _organize_done(self, archives):
        """Called by the controller when the organize run completes."""
        self.ctx = None
        self.started_at = 0.0
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("Stop Run")
        self.work.hide()
        if self.on_done is not None:
            self.on_done(archives or [])

    def run_ended(self):
        """Called by MainWindow when an organize run ends (completed, failed, or cancelled).

        Resets the live per-file panel so the next run starts clean instead of inheriting
        the previous run's stage timeline and totals.
        """
        self._reset_live_state()
        try:
            self.work.hide()
        except Exception:
            pass
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("Stop Run")
        self.refresh()

    @staticmethod
    def _done(view, archives):
        """Mark the run complete: publish elapsed seconds and hand archives to the on_done callback.

        Deliberately does not publish run_bytes or run_written - those are never read and would report
        work the app did not actually do.
        """
        started_at = getattr(view, "started_at", 0.0)
        elapsed = time.monotonic() - started_at
        state = getattr(view, "state", None)
        if state is not None and hasattr(state, "update"):
            state.update(run_seconds=elapsed)
        on_done = getattr(view, "on_done", None)
        if on_done is not None:
            on_done(archives)
