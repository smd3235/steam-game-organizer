"""The window a batch extraction runs in, with a row per game.

A single Extract shows a small result dialog after it finishes: one archive, one outcome, one
click to dismiss. A batch is the opposite - twenty games in a category, a hundred and seventy-
six in the library, hours of 7z - so silence would leave no way to tell a working run from a
wedged one, and no way to stop it. Hence a window for the batch and a dialog for the single.

Every game gets a row before the first archive is touched, and the row is updated in place rather than being
rebuilt. That is the whole reason the queue is planned up front: a list that appears as games finish cannot tell
you what is still to come, and "how many are left" is the question this window exists to answer.

The window owns no work. It starts a BatchExtractJob on a thread, is handed every transition through a queue,
and drains that queue on the Qt thread - the same arrangement app/application.py uses for its own jobs, so the
app has one way of doing this rather than two.

Layout is defined in ui/forms/batch_extract_window.ui and widgets are found at runtime via findChild().
Visual design happens in Qt Designer; behavior (callbacks, data binding, progress updates) lives here.

2026-12-23: Migrated from CustomTkinter to PySide6. Layout now loaded from batch_extract_window.ui via QUiLoader;
CTkToplevel/CTkFrame/CTkLabel/CTkButton/CTkProgressBar/ttk.Treeview replaced with QDialog/QFrame/QLabel/
QPushButton/QProgressBar/QTableWidget; grid() replaced with QVBoxLayout/QHBoxLayout/QGridLayout in the .ui file;
after() replaced with QTimer; protocol() replaced with closeEvent.
"""

from __future__ import annotations

from pathlib import Path
import logging
import queue
import shutil
import threading
import time
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QFrame, QLabel, QPushButton, QProgressBar, QTableWidget,
    QTableWidgetItem, QHeaderView, QVBoxLayout,
)
from PySide6.QtGui import QColor

from ui.theme import load_ui, find_child, ACCENT, ACCENT_HOVER, BG, BORDER, GREEN, MUTED, ORANGE, PANEL, PANEL2, PANEL3, RED, TEXT, human_duration, human_size, QFrame as _QFrame, QLabel as _QLabel, QPushButton as _QPushButton, QProgressBar as _QProgressBar  # noqa: F401
from services.batch_extract_service import CANCELLED, DONE, EXTRACTING, FAILED, QUEUED, SKIPPED, BatchExtractJob

log = logging.getLogger(__name__)

_UI_DIR = Path(__file__).resolve().parent / "forms"

# The word shown for each state. The colour is not here: each state is a tag on the Treeview row,
# configured once below, so a row cannot be written in a colour that was never declared in the palette.
STATE_WORD = {
    QUEUED: "Waiting",
    EXTRACTING: "Extracting",
    DONE: "Done",
    FAILED: "Failed",
    SKIPPED: "Already there",
    CANCELLED: "Not done",
}

STATE_COLOR = {
    QUEUED: MUTED,
    EXTRACTING: ACCENT_HOVER,
    DONE: GREEN,
    FAILED: RED,
    SKIPPED: MUTED,
    CANCELLED: ORANGE,
}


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


class BatchExtractWindow(QDialog):
    """Runs a BatchExtractJob and shows what every game in it is doing.

    A QDialog rather than the Application's own window because the protocol handler runs with no main window:
    the batch is started from a link in a browser, and the only thing that has to appear is this.
    """

    def __init__(self, master, plan=None, logger=None, password="", on_finished=None, scanning=False):
        super().__init__(master)
        self.config = None  # Will be set by caller if needed
        self.logger = logger
        self.password = password
        self.on_finished = on_finished
        self.scanning = scanning
        self.plan = plan
        self.job = None
        self._timer = None
        self._closed = False
        self.rows = {}  # id(item) -> QTableWidget row index
        self.queue = queue.Queue()

        self.setWindowTitle("Batch Extract")
        self.setModal(True)
        self.setMinimumSize(600, 400)
        self.resize(900, 600)

        # Load the screen layout from the .ui file (designed in Qt Designer).
        # Load without a parent so QUiLoader doesn't try to reparent a QDialog
        # root into another QDialog - that produces a blank/white window. Add
        # it to self's layout below instead.
        self._screen = load_ui(str(_UI_DIR / "batch_extract_window.ui"), None, logger=self.logger)
        # Override the .ui file's hardcoded minimumSize so the screen can
        # shrink on small displays and expand on large ones.
        self._screen.setMinimumSize(0, 0)
        # 2026-12-23: BatchExtractWindow is a QDialog with no layout of its own,
        # so self.layout() was None and addWidget crashed. Give it a layout that
        # holds the loaded .ui screen.
        self.setLayout(QVBoxLayout())
        self.layout().addWidget(self._screen, stretch=1)

        # --- references to widgets defined in batch_extract_window.ui ---
        self.header_count = find_child(self._screen,QLabel, "headerCount", logger=self.logger)
        self.header_dest = find_child(self._screen,QLabel, "headerDest", logger=self.logger)
        self.cancel_btn = find_child(self._screen,QPushButton, "cancelBtn", logger=self.logger)
        self.cancel_btn.clicked.connect(self._stop)
        self.close_btn = find_child(self._screen,QPushButton, "closeBtn", logger=self.logger)
        self.close_btn.clicked.connect(self._on_close)
        self.bar = find_child(self._screen,QProgressBar, "bar", logger=self.logger)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setFixedHeight(16)
        self.remaining = find_child(self._screen,QLabel, "remaining", logger=self.logger)
        self.metrics = find_child(self._screen,QLabel, "metrics", logger=self.logger)
        self.summary = find_child(self._screen,QLabel, "summary", logger=self.logger)
        self.summary.setWordWrap(True)

        # Table widget replaces the list placeholder
        list_placeholder = find_child(self._screen,QFrame, "tableContainer", logger=self.logger)
        self.list = QTableWidget(0, 4)
        self.list.setHorizontalHeaderLabels(["Game", "Size", "Status", "Detail"])
        self.list.setStyleSheet(f"background-color: {PANEL2}; color: {TEXT}; border: none;")
        self.list.verticalHeader().setVisible(False)
        self.list.setSelectionBehavior(QTableWidget.SelectRows)
        self.list.setSelectionMode(QTableWidget.NoSelection)
        self.list.setShowGrid(False)
        header = self.list.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        self.list.setColumnWidth(1, 130)
        self.list.setColumnWidth(2, 140)
        _replace_placeholder(list_placeholder, self.list, logger=self.logger)

        if self.plan:
            count = len(self.plan.items)
            already = getattr(self.plan, "already_done", 0)
            if already:
                self.header_count.setText(f"{already} already unpacked  •  Extracting {count} games")
            else:
                self.header_count.setText(f"Extracting {count} games")
            self.header_dest.setText(str(self.plan.destination))
            self.header_dest.setWordWrap(True)

        self._center_on_screen()
        QTimer.singleShot(50, lambda: self.raise_())

        # Escape key closes
        self.installEventFilter(self)

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            self._on_close()
            return True
        return super().eventFilter(obj, event)

    def closeEvent(self, event):
        self._on_close()
        event.ignore()

    # ------------------------------------------------------------------ behaviour

    def start(self):
        self.scanning = False
        self._render_all()
        self._start_job()

    def _start_job(self):
        self.job = BatchExtractJob(self.plan, self.logger, on_progress=self._on_progress, password=self.password)
        self._refresh_metrics()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(150)
        threading.Thread(target=self.job.run, daemon=True).start()

    def _on_progress(self, stage, item, detail=""):
        """Progress callback from BatchExtractJob (runs on the worker thread). Re-post to the Qt thread."""
        if stage == "finished":
            self.queue.put(("finished", None))
        elif item is not None:
            self.queue.put(("progress", item))

    def _tick(self):
        try:
            msg = self.queue.get_nowait()
        except queue.Empty:
            pass
        else:
            event, payload = msg
            if event == "progress":
                self._update_row(payload)
            elif event == "done":
                self._update_row(payload)
                self._refresh_metrics()
            elif event == "finished":
                # Stop the timer before _finish(), which sets self._timer = None.
                # Calling stop() after _finish() raised AttributeError: 'NoneType'
                # object has no attribute 'stop', leaving the batch window open
                # after extraction completed.
                self._timer.stop()
                self._timer = None
                self._finish()
                return
        if not self._closed:
            pass  # QTimer continues automatically

    def _row_text(self, item):
        size = human_size(item.size) if item.size else "-"
        word = STATE_WORD.get(item.state, item.state)
        detail = item.detail
        if item.state == EXTRACTING and item.percent and not detail.startswith(f"{item.percent}%"):
            detail = f"{item.percent}%  {detail}".strip()
        return (item.name, size, word, detail)

    def _render_all(self):
        self.list.setRowCount(0)
        for item in self.plan.items:
            row = self.list.rowCount()
            self.list.insertRow(row)
            name, size, word, detail = self._row_text(item)
            self.list.setItem(row, 0, QTableWidgetItem(name))
            self.list.setItem(row, 1, QTableWidgetItem(size))
            status_item = QTableWidgetItem(word)
            status_item.setForeground(QColor(STATE_COLOR.get(item.state, MUTED)))
            self.list.setItem(row, 2, status_item)
            self.list.setItem(row, 3, QTableWidgetItem(detail))
            self.rows[id(item)] = row

    def _update_row(self, item):
        row = self.rows.get(id(item))
        if row is None:
            return
        name, size, word, detail = self._row_text(item)
        self.list.setItem(row, 0, QTableWidgetItem(name))
        self.list.setItem(row, 1, QTableWidgetItem(size))
        status_item = QTableWidgetItem(word)
        status_item.setForeground(QColor(STATE_COLOR.get(item.state, MUTED)))
        self.list.setItem(row, 2, status_item)
        self.list.setItem(row, 3, QTableWidgetItem(detail))
        if item.state == EXTRACTING:
            self.list.scrollToItem(self.list.item(row, 0))

    def _refresh_metrics(self):
        job = self.job
        if not job:
            return
        finished = sum(1 for item in job.plan.items if item.finished)
        total = len(job.plan.items)
        self.bar.setValue(int(finished / total * 100) if total else 100)
        self.remaining.setText(f"{finished} of {total} done  -  {total - finished} remaining")

        elapsed = (time.monotonic() - job.started_at) if job.started_at else 0
        parts = [f"{human_size(job.written)} unpacked", human_duration(elapsed)]
        if elapsed > 0 and job.written:
            parts.append(f"{human_size(int(job.written / elapsed))}/s")
        free = self._free_bytes()
        if free is not None:
            parts.append(f"{human_size(free)} free on the drive")
        self.metrics.setText("  -  ".join(parts))

    def _free_bytes(self):
        probe = Path(self.plan.destination)
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        try:
            return shutil.disk_usage(probe).free
        except OSError:
            return None

    def _stop(self):
        if not self.job or self.job.done.is_set():
            return
        self.job.cancel()
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("STOPPING...")

    def _finish(self):
        job = self.job
        self._timer = None
        self.bar.setValue(100)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("STOPPED" if job.cancel_requested else "FINISHED")
        self.remaining.setText(f"{job.plan.count} accounted for  -  0 remaining")
        self.summary.setText(job.summary())
        self.summary.setStyleSheet(f"color: {RED if job.failed else TEXT}; background-color: {BG}; font-size: 11px;")
        if job.failed:
            names = ", ".join(item.name for item in job.plan.items if item.state == FAILED)
            self.summary.setText(f"{job.summary()}\nFailed: {names}")
            self.summary.setStyleSheet(f"color: {RED}; background-color: {BG}; font-size: 11px;")
        self.close_btn.setFocus()
        if self.on_finished:
            self.on_finished(job)

    def _on_close(self):
        if self.job and not self.job.done.is_set():
            self.job.cancel()
            self.setWindowTitle("Stopping the current game, then closing...")
            self.cancel_btn.setEnabled(False)
            self.cancel_btn.setText("STOPPING...")
            return
        self._closed = True
        if self._timer:
            self._timer.stop()
            self._timer = None
        self.accept()

    def _center_on_screen(self):
        """Place the window near the centre of the screen once it has a size."""
        from PySide6.QtWidgets import QApplication
        screen = QApplication.primaryScreen()
        if screen:
            rect = screen.availableGeometry()
            w = self.width()
            h = self.height()
            x = max(0, rect.x() + (rect.width() - w) // 2)
            y = max(0, rect.y() + (rect.height() - h) // 2)
            self.move(x, y)


def run_batch_window(master, plan=None, logger=None, password="", on_finished=None, scanning=True):
    window = BatchExtractWindow(master, plan, logger=logger, password=password, on_finished=on_finished, scanning=scanning)
    if not scanning:
        window.start()
    return window
