"""The setup wizard: the three folders a fresh PC has to be told.

The catalog's "Set up on this PC" button and the --setup command line both open
this. A QDialog rather than the Application's own window, for the same reason
the batch window is one: the protocol handler runs with no main window, and
this is the only thing that has to appear.

The three boxes are the three things that decide whether an Extract button
works at all - where the games are (the handler refuses a source outside it),
where this app lives (the handler is registered to open it), and where games
are unpacked to. Each has a Browse button, because a path this important is
not one to type, and the checks below the boxes say what is wrong before
anything is saved.

Layout is defined in ui/forms/setup_window.ui and widgets are found at runtime via findChild().
Visual design happens in Qt Designer; behavior (callbacks, data binding) lives here.

2026-12-23: Migrated from CustomTkinter CTkToplevel to PySide6 QDialog.
Layout now loaded from setup_window.ui via QUiLoader;
CTkToplevel/CTkFrame/CTkLabel/CTkEntry/CTkButton/CTkTextbox replaced with QDialog/QFrame/QLabel/
QLineEdit/QPushButton/QTextEdit; grid() replaced with QGridLayout/QVBoxLayout in the .ui file;
tk.StringVar replaced with direct property access; filedialog replaced with QFileDialog;
tag_config replaced with QTextCharFormat.
"""

from __future__ import annotations

import logging
from pathlib import Path
from PySide6.QtWidgets import QDialog, QLabel, QLineEdit, QPushButton, QTextEdit, QFileDialog, QVBoxLayout
from PySide6.QtGui import QTextCharFormat, QColor, QTextCursor

from core.constants import APP_NAME
from core.uri_actions import SetupRequest
from services.setup_service import SetupService
from .theme import load_ui, find_child, ACCENT, ACCENT_HI, ACCENT_HOVER, BG, BORDER, ENTRY_BG, GREEN, MUTED, ORANGE, PANEL, PANEL2, RED, TEXT, QFrame as _QFrame, QLabel as _QLabel, QLineEdit as _QLineEdit, QPushButton as _QPushButton, QTextEdit as _QTextEdit  # noqa: F401

log = logging.getLogger(__name__)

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


class SetupWindow(QDialog):
    """Sets the game library, the app folder and the extract folder, and saves them.

    service is injectable so a test can watch a save without touching settings
    or the registry; it defaults to the real SetupService.
    """

    def __init__(self, master, config, logger, prefill=None, service=None):
        super().__init__(master)
        self.config = config
        self.logger = logger
        self.prefill = prefill or SetupRequest()
        self.service = service or SetupService(logger)
        self.saved = False
        self.setWindowTitle(f"Set up {APP_NAME} on this PC")
        self.setMinimumSize(560, 440)
        self.resize(680, 540)

        # A box the link did not fill starts on the app's own answer, not empty:
        # an empty box is an error row on open, and the common case - the app's
        # first run on this PC, or --setup from the command line - has no link
        # at all. The app folder defaults to the copy that is running, because
        # that is the one that knows where it lives.
        import sys

        self.library_value = self.prefill.library or str(config.library_root)
        app_default = self.prefill.app or (
            str(Path(sys.executable).resolve().parent)
            if getattr(sys, "frozen", False)
            else (
                str(Path(__file__).resolve().parents[1])
                if not self.prefill.library
                else str(Path(self.prefill.library).expanduser().resolve())
            )
        )
        self.app_value = app_default
        self.extract_value = self.prefill.extract or str(config.extract_folder)

        # Load the screen layout from the .ui file (designed in Qt Designer).
        # Load without a parent so QUiLoader doesn't try to reparent a QDialog
        # root into another QDialog - that produces a blank/white window. Add
        # it to self's layout below instead.
        self._screen = load_ui(str(_UI_DIR / "setup_window.ui"), None, logger=self.logger)
        # Override the .ui file's hardcoded minimumSize so the screen can
        # shrink on small displays and expand on large ones.
        self._screen.setMinimumSize(0, 0)
        # 2026-12-23: SetupWindow is a QDialog with no layout of its own, so
        # self.layout() was None and addWidget crashed. Give it a layout that
        # holds the loaded .ui screen.
        self.setLayout(QVBoxLayout())
        self.layout().addWidget(self._screen, stretch=1)

        # --- references to widgets defined in setup_window.ui ---
        self.library_entry = find_child(self._screen,QLineEdit, "libraryEntry", logger=self.logger)
        self.app_entry = find_child(self._screen,QLineEdit, "appEntry", logger=self.logger)
        self.extract_entry = find_child(self._screen,QLineEdit, "extractEntry", logger=self.logger)
        # Prefill values computed above must be applied to the entry widgets;
        # the .ui file defines them empty, so we set them here.
        self.library_entry.setText(self.library_value)
        self.app_entry.setText(self.app_value)
        self.extract_entry.setText(self.extract_value)
        self.report = find_child(self._screen,QTextEdit, "report", logger=self.logger)
        self.report.setReadOnly(True)
        self.status = find_child(self._screen,QLabel, "status", logger=self.logger)
        self.save_btn = find_child(self._screen,QPushButton, "saveBtn", logger=self.logger)
        self.save_btn.clicked.connect(self.save)

        # Wire browse buttons
        browse1 = find_child(self._screen,QPushButton, "browseBtn1", logger=self.logger)
        browse1.clicked.connect(lambda *_: self._browse_for(self.library_entry))
        browse2 = find_child(self._screen,QPushButton, "browseBtn2", logger=self.logger)
        browse2.clicked.connect(lambda *_: self._browse_for(self.app_entry))
        browse3 = find_child(self._screen,QPushButton, "browseBtn3", logger=self.logger)
        browse3.clicked.connect(lambda *_: self._browse_for(self.extract_entry))

        # Text formats for the three levels
        self._fmt_error = QTextCharFormat()
        self._fmt_error.setForeground(QColor(RED))
        self._fmt_warn = QTextCharFormat()
        self._fmt_warn.setForeground(QColor(ORANGE))
        self._fmt_ok = QTextCharFormat()
        self._fmt_ok.setForeground(QColor(GREEN))

        # The checks describe the machine as it is right now, before any save,
        # which is the state the reader needs to see to know what the save fixes.
        self.refresh_checks()

    # ------------------------------------------------------------------ behaviour

    def _browse_for(self, entry: QLineEdit):
        chosen = QFileDialog.getExistingDirectory(self, "Choose a folder")
        if chosen:
            entry.setText(chosen)

    def refresh_checks(self):
        """Run the checks against the boxes as they stand and show the rows."""
        rows = self.service.checks(self.library_entry.text(), self.app_entry.text(), self.extract_entry.text())
        self.report.clear()
        for level, message in rows:
            cursor = self.report.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            bullet = "\u2022 "
            cursor.insertText(bullet + message + "\n", self._fmt_for(level))
        # Scroll to top
        cursor = self.report.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        self.report.setTextCursor(cursor)

    def _fmt_for(self, level):
        return {"error": self._fmt_error, "warn": self._fmt_warn, "ok": self._fmt_ok}.get(level, self._fmt_ok)

    def save(self):
        """Save the three folders and register the link, then show what happened."""
        saved, rows = self.service.apply(self.config, self.library_entry.text(), self.app_entry.text(), self.extract_entry.text())
        errors = [message for level, message in rows if level == "error"]
        if errors:
            self.status.setText("Not saved: " + errors[0])
            self.status.setStyleSheet(f"color: {RED}; background-color: {BG}; font-size: 11px;")
        elif saved:
            self.saved = True
            self.status.setText("Saved. The catalog's Extract buttons now work from this PC.")
            self.status.setStyleSheet(f"color: {GREEN}; background-color: {BG}; font-size: 11px;")
            self._show_launch_button()
        else:
            self.status.setText("Not saved.")
            self.status.setStyleSheet(f"color: {RED}; background-color: {BG}; font-size: 11px;")
        self.refresh_checks()

    def _show_launch_button(self):
        """Show a button to close the wizard and launch the main application."""
        if not hasattr(self, "_launch_btn"):
            self._launch_btn = QPushButton("Launch Steam Game Organizer")
            self._launch_btn.setStyleSheet(f"background-color: {ACCENT}; color: white; border: none; border-radius: 4px; padding: 4px 12px; font-weight: bold; font-size: 11px;")
            self._launch_btn.clicked.connect(self._launch_app)
            self.layout().addWidget(self._launch_btn)
        else:
            self._launch_btn.show()

    def _launch_app(self):
        """Close the wizard and start the main application window."""
        import subprocess
        import sys

        entry = Path(self.app_entry.text()) / "steam_game_organizer.exe"
        if not entry.is_file():
            entry = Path(self.app_entry.text()) / "steam_game_organizer.py"
        try:
            if entry.suffix == ".exe":
                subprocess.Popen([str(entry)], start_new_session=True)
            else:
                subprocess.Popen([sys.executable, str(entry)], start_new_session=True)
        except OSError as exc:
            self.logger.warning("SETUP", f"LAUNCH_FAILED entry=[{entry}] error={exc}")
        self.accept()
