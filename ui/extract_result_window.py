"""A polished dialog for single-archive extraction, with live progress and a result view.

The catalog's per-game Extract button launches a handler process. Without a visible UI the browser
console vanishes before the reader can see the outcome, so this dialog does two things: shows a
progress bar while 7z runs, then flips to a result view with the archive name, destination, and
action buttons so the reader always knows what happened.

The single-extract result is NOT written to the catalog's status file — that file feeds only the
batch "Last run" banner, and writing a single-archive outcome there would make the banner show
"Last run: 1 of 1 extracted" after every click, redundant with this dialog.

It is kept separate from the multi-game batch window so neither needs to know the other exists.

Layout is defined in ui/forms/extract_result_window.ui and widgets are found at runtime via findChild().
Visual design happens in Qt Designer; behavior (callbacks, data binding) lives here.

2026-12-23: Migrated from CustomTkinter to PySide6. Layout now loaded from extract_result_window.ui via QUiLoader;
CTkToplevel/CTkFrame/CTkLabel/CTkButton/CTkProgressBar replaced with QDialog/QFrame/QLabel/QPushButton/
QProgressBar; pack() replaced with QVBoxLayout; place() replaced with layout alignment; after()
replaced with QTimer; protocol() replaced with closeEvent; wait_window replaced with exec();
clipboard access via QApplication.clipboard().
"""

from __future__ import annotations

from pathlib import Path
import logging
import os
import threading
import time
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QFrame, QLabel, QPushButton, QProgressBar,
    QVBoxLayout, QHBoxLayout, QApplication,
)

from ui.theme import load_ui, find_child, ACCENT, ACCENT_HOVER, BG, BORDER, GREEN, MUTED, ORANGE, PANEL2, PANEL3, RED, TEXT, human_size, QFrame as _QFrame, QLabel as _QLabel, QPushButton as _QPushButton, QProgressBar as _QProgressBar  # noqa: F401

log = logging.getLogger(__name__)

_UI_DIR = Path(__file__).resolve().parent / "forms"


class ExtractProgressDialog(QDialog):
    """Shows a progress bar during extraction, then hands off to the result view."""

    def __init__(self, master, archive: Path, destination: Path, logger, password: str = "", needs_install: bool = False, on_done=None):
        super().__init__(master)
        self._archive = archive
        self._destination = destination
        self._logger = logger
        self._password = password
        self._needs_install = needs_install
        self._on_done = on_done
        self._cancelled = threading.Event()
        self._result = None

        self.setWindowTitle("Extracting installer…" if needs_install else "Extracting")
        self.setModal(True)
        self.setMinimumSize(500, 300)
        self.resize(560, 340)

        # Load the screen layout from the .ui file (designed in Qt Designer).
        # Load without a parent so QUiLoader doesn't try to reparent a QDialog
        # root into another QDialog - that produces a blank/white window. Add
        # it to self's layout below instead.
        self._screen = load_ui(str(_UI_DIR / "extract_result_window.ui"), None, logger=self._logger)
        # Override the .ui file's hardcoded minimumSize so the screen can
        # shrink on small displays and expand on large ones.
        self._screen.setMinimumSize(0, 0)
        # 2026-12-23: ExtractResultWindow is a QDialog with no layout of its own,
        # so self.layout() was None and addWidget crashed. Give it a layout that
        # holds the loaded .ui screen.
        self.setLayout(QVBoxLayout())
        self.layout().addWidget(self._screen, stretch=1)

        # --- references to widgets defined in extract_result_window.ui ---
        self._file_label = find_child(self._screen,QLabel, "fileLabel", logger=self._logger)
        self._bar = find_child(self._screen,QProgressBar, "bar", logger=self._logger)
        self._bar.setRange(0, 100)
        self._bar.setValue(0)
        self._bar.setFixedHeight(16)
        self._elapsed = find_child(self._screen,QLabel, "elapsed", logger=self._logger)
        self._cancel_btn = find_child(self._screen,QPushButton, "cancelBtn", logger=self._logger)
        self._cancel_btn.clicked.connect(self._cancel)

        name_label = find_child(self._screen,QLabel, "nameLabel", logger=self._logger)
        name_label.setText(str(archive.name))

        self._start_time = time.monotonic()

        QTimer.singleShot(50, lambda: self.raise_())

        self._thread = threading.Thread(target=self._run_extraction, daemon=True)
        self._thread.start()
        self._pump_timer = QTimer(self)
        self._pump_timer.timeout.connect(self._pump_stats)
        self._pump_timer.start(500)

    def _on_progress(self, stage, percent, name):
        if self._cancelled.is_set():
            return
        QTimer.singleShot(0, lambda: self._update_progress(percent, name))

    def _update_progress(self, percent, name):
        self._bar.setValue(int(percent))
        if name:
            self._file_label.setText(name)

    def _pump_stats(self):
        self._update_stats()
        if self._result is None:
            pass  # QTimer continues automatically
        else:
            self._pump_timer.stop()

    def _update_stats(self):
        elapsed = int(time.monotonic() - self._start_time)
        self._elapsed.setText(f"{elapsed}s elapsed")

    def _cancel(self):
        self._cancelled.set()
        self._cancel_btn.setText("Stopping…")
        self._cancel_btn.setEnabled(False)

    def closeEvent(self, event):
        self._cancel()
        event.ignore()

    def _run_extraction(self):
        from services.extract_service import ExtractService

        service = ExtractService(self._logger, on_progress=self._on_progress)
        service.check_space = lambda archive, destination: ""
        result = service.extract(self._archive, self._destination, password=self._password, cancel=self._cancelled.is_set)
        self._result = result
        QTimer.singleShot(0, self._finish)

    def _finish(self):
        result = self._result
        if result is None:
            return
        if self._on_done:
            try:
                self._on_done(result)
            except Exception:
                pass
        self.hide()
        result_dialog = ExtractResultWindow(self.parent(), self._archive, result.destination, result.ok, result.message, needs_install=result.needs_install)
        result_dialog.exec()
        self.accept()


class ExtractResultWindow(QDialog):
    """Shows the outcome of a single extraction with a status icon, archive info, and actions."""

    def __init__(self, master, archive: Path, destination: Path, ok: bool, message: str, needs_install: bool = False):
        super().__init__(master)
        self._destination = destination
        self._archive = archive
        self.ok = ok

        self.setWindowTitle("Extraction complete")
        self.setStyleSheet(f"background-color: {BG};")
        self.setModal(True)
        self.setMinimumSize(500, 400)
        self.resize(560, 460)

        outer = QFrame(self)
        outer.setStyleSheet(f"background-color: {BG}; border: none;")
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(24, 22, 24, 22)
        outer_layout.setSpacing(0)

        self._draw_header(outer_layout, ok, needs_install)
        self._draw_body(outer_layout, archive, destination, message, needs_install)
        self._draw_footer(outer_layout, ok)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(outer)

        QTimer.singleShot(50, lambda: self.raise_())

    def _draw_header(self, layout: QVBoxLayout, ok, needs_install):
        header = QFrame()
        header.setStyleSheet(f"background-color: {BG}; border: none;")
        header.setFixedHeight(160)
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(0)

        status_color = GREEN if ok else RED
        icon = "\u2713" if ok else "\u2717"
        icon_label = QLabel(icon, header)
        icon_label.setStyleSheet(f"color: {status_color}; font-size: 36px; font-weight: bold; background-color: {BG};")
        icon_label.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
        header_layout.addWidget(icon_label, stretch=1)

        title = "Extraction Succeeded" if ok else "Extraction Failed"
        title_label = QLabel(title, header)
        title_label.setStyleSheet(f"color: {TEXT}; font-weight: bold; font-size: 15px; background-color: {BG};")
        title_label.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
        header_layout.addWidget(title_label, stretch=1)

        subtitle = (
            "Run the installer in the destination folder to finish installing this game"
            if needs_install and ok else
            "The game is ready to play" if ok else
            "The extraction did not complete. Check the log for details.")
        subtitle_label = QLabel(subtitle, header)
        subtitle_label.setStyleSheet(f"color: {MUTED}; font-size: 11px; background-color: {BG};")
        subtitle_label.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)
        subtitle_label.setWordWrap(True)
        header_layout.addWidget(subtitle_label, stretch=1)

        layout.addWidget(header)

    def _draw_body(self, layout: QVBoxLayout, archive, destination, message, needs_install):
        body = QFrame()
        body.setStyleSheet(f"background-color: {BG}; border: none;")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(8)

        name_label = QLabel(str(archive.name))
        name_label.setStyleSheet(f"color: {TEXT}; font-weight: bold; font-size: 12px; background-color: {BG};")
        body_layout.addWidget(name_label)

        if needs_install and self.ok:
            note = QFrame()
            note.setStyleSheet(f"background-color: {PANEL2}; border-radius: 6px; border: none;")
            note_layout = QHBoxLayout(note)
            note_layout.setContentsMargins(12, 10, 12, 10)
            note_layout.setSpacing(8)
            warn_label = QLabel("\u26a0")
            warn_label.setStyleSheet(f"color: {ORANGE}; font-size: 16px; background-color: {PANEL2};")
            note_layout.addWidget(warn_label)
            note_text = QLabel("Installer archive detected. Run the setup program to install the game.")
            note_text.setStyleSheet(f"color: {TEXT}; font-weight: bold; font-size: 11px; background-color: {PANEL2};")
            note_text.setWordWrap(True)
            note_layout.addWidget(note_text, stretch=1)
            body_layout.addWidget(note)

        msg_frame = QFrame()
        msg_frame.setStyleSheet(f"background-color: {BG}; border-radius: 6px; border: none;")
        msg_layout = QVBoxLayout(msg_frame)
        msg_layout.setContentsMargins(12, 8, 12, 8)
        msg_label = QLabel(message)
        msg_label.setStyleSheet(f"color: {MUTED}; font-size: 11px; background-color: {BG};")
        msg_label.setWordWrap(True)
        msg_layout.addWidget(msg_label)
        body_layout.addWidget(msg_frame)

        if self.ok:
            dest_frame = QFrame()
            dest_frame.setStyleSheet(f"background-color: {BG}; border-radius: 6px; border: none;")
            dest_layout = QVBoxLayout(dest_frame)
            dest_layout.setContentsMargins(12, 8, 12, 8)
            dest_label = QLabel(str(destination))
            dest_label.setStyleSheet(f"color: {TEXT}; font-size: 11px; background-color: {BG};")
            dest_label.setWordWrap(True)
            dest_layout.addWidget(dest_label)
            body_layout.addWidget(dest_frame)

        body_layout.addStretch()
        layout.addWidget(body)

    def _draw_footer(self, layout: QVBoxLayout, ok):
        footer = QFrame()
        footer.setStyleSheet(f"background-color: {BG}; border: none;")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 0, 0, 0)
        footer_layout.setSpacing(12)

        if ok:
            btn_open = QPushButton("\u00a0Show in Explorer\u00a0")
            btn_open.setStyleSheet(f"background-color: {ACCENT}; color: {TEXT}; border: none; border-radius: 4px; padding: 8px 16px; font-weight: bold; font-size: 11px;")
            btn_open.setFixedHeight(38)
            btn_open.clicked.connect(self._open_folder)
            footer_layout.addWidget(btn_open)

            btn_copy = QPushButton("Copy path")
            btn_copy.setStyleSheet(f"background-color: {PANEL3}; color: {TEXT}; border: none; border-radius: 4px; padding: 8px 16px; font-weight: bold; font-size: 11px;")
            btn_copy.setFixedHeight(38)
            btn_copy.clicked.connect(self._copy_path)
            footer_layout.addWidget(btn_copy)

        footer_layout.addStretch()

        btn_done = QPushButton("Done")
        btn_done.setStyleSheet(f"background-color: {ACCENT if ok else PANEL3}; color: {TEXT}; border: none; border-radius: 4px; padding: 8px 16px; font-weight: bold; font-size: 11px;")
        btn_done.setFixedHeight(38)
        btn_done.clicked.connect(self.accept)
        footer_layout.addWidget(btn_done)

        layout.addWidget(footer)

    def _open_folder(self):
        try:
            os.startfile(str(self._destination))
        except OSError:
            pass

    def _copy_path(self):
        clipboard = QApplication.clipboard()
        clipboard.setText(str(self._destination))


def show_extract_with_progress(master, archive: Path, destination: Path, logger, password: str = "", needs_install: bool = False, on_done=None) -> ExtractProgressDialog:
    """Show a progress dialog during extraction, then a result dialog. Blocks until both are done."""
    return ExtractProgressDialog(master, archive, destination, logger, password=password, needs_install=needs_install, on_done=on_done)
