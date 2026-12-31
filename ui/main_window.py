"""The single window: layout, lifecycle, and the view stack.

MainWindow owns the QApplication, maximizes on start (the app is full-screen only), subscribes to
EventBus failures and cancellations, builds all six views (scan, review, organize, artwork, done)
and swaps between them. It also drives the idle clock and the per-phase timer that ticks while
a scan or organize run is in progress.

Layout of each view is defined in its .ui file (ui/forms/) and loaded at runtime via QUiLoader.
MainWindow manages the chrome (header, nav, footer) and view switching.

2026-12-23: Migrated from CustomTkinter to PySide6. View layouts now loaded from .ui files via QUiLoader;
chrome built with QMainWindow/QFrame/QLabel/QPushButton/QVBoxLayout/QHBoxLayout/QGridLayout.
root.after() replaced with QTimer. root.state('zoomed') replaced with showMaximized().
root.protocol replaced with closeEvent. tk.TclError replaced with RuntimeError.
"""

from __future__ import annotations

import time
from pathlib import Path
from PySide6.QtWidgets import (
    QMainWindow, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QGridLayout,
    QApplication,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent
from .custom_theme import QFrame as _QFrame, QLabel as _QLabel, QPushButton as _QPushButton, panel, tooltip, BG, MUTED, PANEL, PANEL2, PANEL3, TEXT, ACCENT_HI  # noqa: F401
from core.constants import APP_NAME
from .scan_view import ScanView
from .review_view import ReviewView
from .organize_view import OrganizeView
from .artwork_view import ArtworkView
from .done_view import DoneView
from utils.desktop import open_folder


class MainWindow(QMainWindow):
    windowClosed = Signal()

    def __init__(self, app: QApplication, config, state, bus, controller, logger, jobs):
        super().__init__()
        self.app = app
        self.config = config
        self.state = state
        self.bus = bus
        self.controller = controller
        self.logger = logger
        self.jobs = jobs
        self.current = "scan"
        self.views = {}
        self.closing = False
        self.busy = False
        self.started_at = None
        self.timer_id = None
        self.run_preview_only = False
        self.run_unlock_zip = False
        self.run_archives = None

        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(1100, 680)
        self._maximize()
        self.bus.subscribe("operation_failed", self._operation_failed)
        self.bus.subscribe("operation_cancelled", self._operation_cancelled)
        self.build()
        self._tick()

    def _maximize(self):
        try:
            self.showMaximized()
        except RuntimeError:
            pass

    def _callback_error(self, exc, val, tb):
        import traceback

        if self.closing or isinstance(val, RuntimeError) and not self._root_alive():
            return
        self.logger.error("UI", "CALLBACK_ERROR " + "".join(traceback.format_exception(exc, val, tb)))

    def _root_alive(self):
        try:
            return self.isVisible() and not self.closing
        except RuntimeError:
            return False

    def closeEvent(self, event: QCloseEvent):
        self.shutdown()
        event.accept()

    def shutdown(self):
        self.closing = True
        try:
            self.views.get("review") and self.views["review"].shutdown()
        except Exception:
            pass
        self.jobs.cancel_all()
        self._cancel_timer()

    def _cancel_timer(self):
        if self.timer_id:
            try:
                self.killTimer(self.timer_id)
            except RuntimeError:
                pass
            self.timer_id = None

    def timerEvent(self, event):
        if event.timerId() == self.timer_id:
            self._tick()

    def _tick(self):
        if self.closing:
            return
        if self.busy and self.started_at:
            e = int(time.monotonic() - self.started_at)
            self.runtime.setText(f"RUNNING  •  {e // 60:02d}:{e % 60:02d}")
            if self.current == "scan":
                self.views["scan"].set_elapsed(f"{e // 60:02d}:{e % 60:02d}")
        if self.timer_id:
            try:
                self.killTimer(self.timer_id)
            except RuntimeError:
                pass
        self.timer_id = self.startTimer(500)

    def build(self):
        outer = QFrame()
        outer.setStyleSheet(f"background-color: {BG}; border: none;")
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(14, 8, 14, 8)
        outer_layout.setSpacing(0)
        outer_layout.setStretch(2, 1)
        self.setCentralWidget(outer)

        self.head = QFrame(outer)
        self.head.setStyleSheet(f"background-color: {BG}; border: none;")
        head_layout = QHBoxLayout(self.head)
        head_layout.setContentsMargins(0, 0, 0, 0)
        head_layout.setSpacing(8)
        outer_layout.addWidget(self.head)

        app_label = QLabel(APP_NAME.upper(), self.head)
        app_label.setStyleSheet(f"color: {ACCENT_HI}; font-weight: bold; font-size: 11px; background-color: {BG};")
        head_layout.addWidget(app_label)

        self.nav = QFrame(outer)
        self.nav.setStyleSheet(f"background-color: {PANEL}; border: none; border-radius: 4px;")
        nav_layout = QHBoxLayout(self.nav)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(2)
        outer_layout.addWidget(self.nav)

        self.nav_buttons = {}
        for key, label in [("scan", "SCAN"), ("review", "REVIEW"), ("organize", "ORGANIZE"), ("artwork", "ARTWORK"), ("done", "DONE")]:
            b = QPushButton(label, self.nav)
            b.setStyleSheet(f"background-color: {PANEL2}; color: {MUTED}; border: none; border-radius: 4px; padding: 8px 16px; font-weight: bold; font-size: 11px;")
            b.setFixedHeight(36)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda k=key: self._nav(k))
            nav_layout.addWidget(b)
            self.nav_buttons[key] = b

        nav_layout.addStretch()
        self.nav_summary = QLabel("", self.nav)
        self.nav_summary.setStyleSheet(f"color: {MUTED}; font-weight: bold; font-size: 11px; background-color: {PANEL};")
        nav_layout.addWidget(self.nav_summary)

        self.body = QFrame(outer)
        self.body.setStyleSheet(f"background-color: {BG}; border: none;")
        body_layout = QGridLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        body_layout.setColumnStretch(0, 1)
        body_layout.setRowStretch(0, 1)
        outer_layout.addWidget(self.body, stretch=1)

        self.views["scan"] = ScanView(
            self.body,
            self.scan,
            self.choose,
            self.cancel_run,
            on_scan_artwork=self.scan_new_artwork,
            scan_summary=self.config.load_scan_summary(),
            on_save_api=self.save_api,
            logger=self.logger,
        )
        body_layout.addWidget(self.views["scan"], 0, 0)
        self.views["scan"].set_library(self.config.library_root)
        self.views["scan"].load_api(self.config.settings.get("steamgriddb_api_key", ""))
        self.views["scan"].convert_var.setChecked(self.config.convert_archives)
        self.views["scan"].controller = self.controller

        self.views["review"] = ReviewView(self.body, self.controller, self.state, self.logger,
            self.jobs, on_next=self._go_to_organize, on_verified=self.verification_done,
            on_verification_progress=self.verification_progress)
        body_layout.addWidget(self.views["review"], 0, 0)

        self.views["organize"] = OrganizeView(self.body, self.controller, self.state, self.finish, self.cancel_run, on_start=self._begin_organize, logger=self.logger)
        body_layout.addWidget(self.views["organize"], 0, 0)

        self.views["artwork"] = ArtworkView(self.body, self.goto_done, on_review=lambda: self.show("review"), logger=self.logger)
        body_layout.addWidget(self.views["artwork"], 0, 0)

        self.views["done"] = DoneView(self.body, lambda: self.show("scan"), self.undo_last,
            self.open_library, self.state, rollback=self.controller.services.rollback,
            config=self.config, on_scan_artwork=self.scan_new_artwork, logger=self.logger)
        body_layout.addWidget(self.views["done"], 0, 0)

        self.foot = QFrame(outer)
        self.foot.setStyleSheet(f"background-color: {BG}; border: none;")
        foot_layout = QHBoxLayout(self.foot)
        foot_layout.setContentsMargins(0, 0, 0, 0)
        foot_layout.setSpacing(4)
        outer_layout.addWidget(self.foot)

        self.status = QLabel("Ready — configure options and scan your Games directory.", self.foot)
        self.status.setStyleSheet(f"color: {MUTED}; font-size: 11px; background-color: {BG};")
        foot_layout.addWidget(self.status)

        foot_layout.addStretch()

        self.setup_btn = QPushButton("Setup", self.foot)
        self.setup_btn.setStyleSheet(f"background-color: {PANEL2}; color: {TEXT}; border: none; border-radius: 4px; padding: 8px 16px; font-size: 11px;")
        self.setup_btn.setFixedSize(130, 38)
        self.setup_btn.clicked.connect(self.open_setup)
        foot_layout.addWidget(self.setup_btn)
        tooltip(self.setup_btn, "Set up game library, app folder, and extract folder")

        self.regen_btn = QPushButton("Regenerate HTML", self.foot)
        self.regen_btn.setStyleSheet(f"background-color: {PANEL2}; color: {TEXT}; border: none; border-radius: 4px; padding: 8px 16px; font-size: 11px;")
        self.regen_btn.setFixedHeight(38)
        self.regen_btn.clicked.connect(self.regenerate_html)
        foot_layout.addWidget(self.regen_btn)
        tooltip(self.regen_btn, "Rewrite Game Library.html from the current library without scanning")

        self.health_btn = QPushButton("System Health", self.foot)
        self.health_btn.setStyleSheet(f"background-color: {PANEL2}; color: {TEXT}; border: none; border-radius: 4px; padding: 8px 16px; font-size: 11px;")
        self.health_btn.setFixedHeight(38)
        self.health_btn.clicked.connect(self.health)
        foot_layout.addWidget(self.health_btn)
        tooltip(self.health_btn, "Check configuration and environment")

        self.diag_btn = QPushButton("Diagnostics", self.foot)
        self.diag_btn.setStyleSheet(f"background-color: {PANEL2}; color: {TEXT}; border: none; border-radius: 4px; padding: 8px 16px; font-size: 11px;")
        self.diag_btn.setFixedHeight(38)
        self.diag_btn.clicked.connect(self.diagnostics)
        foot_layout.addWidget(self.diag_btn)
        tooltip(self.diag_btn, "Full diagnostic report for troubleshooting")

        self.runtime = QLabel("READY", self.foot)
        self.runtime.setStyleSheet(f"color: {ACCENT_HI}; font-weight: bold; font-size: 11px; background-color: {BG};")
        foot_layout.addWidget(self.runtime)

        self.show("scan")

    def _pulse_setup_btn(self):
        pass  # Pulse animation not yet ported to PySide6

    def _nav(self, key):
        self.show(key)

    def show(self, key):
        """Switch to the named view."""
        if key not in self.views:
            return
        self.current = key
        for k, view in self.views.items():
            view.setVisible(k == key)
        self._update_nav_buttons()

    def _update_nav_buttons(self):
        for key, btn in self.nav_buttons.items():
            if key == self.current:
                btn.setStyleSheet(f"background-color: {ACCENT_HI}; color: white; border: none; border-radius: 4px; padding: 8px 16px; font-weight: bold; font-size: 11px;")
            else:
                btn.setStyleSheet(f"background-color: {PANEL2}; color: {MUTED}; border: none; border-radius: 4px; padding: 8px 16px; font-weight: bold; font-size: 11px;")

    # ------------------------------------------------------------------ wired to controller

    def scan(self):
        """Start a scan of the library root from the scan view."""
        view = self.views["scan"]
        if not view.library_root:
            view._feed("Choose a Games folder first")
            return

        def progress(event):
            # Discovery calls with seven positional values packed into a tuple
            # (candidates, index, total, total_size, supported, skipped, path).
            # phase() calls pass a dict. Accept both.
            if isinstance(event, tuple):
                _c, _i, _t, _ts, _sup, _sk, path = event[:7]
                message = str(Path(path).name) if path else ""
            else:
                message = event.get("message", "")
            view.stage_label.setText(message)
            view.current.setText(message)
            view._feed(message)

        view._run_controls.show()
        view.cancel_btn.setEnabled(True)
        view.scan_btn.setEnabled(False)
        view._scan_state = "scanning"
        self.controller.scan(
            view.library_root,
            self.scan_done,
            progress=progress,
            new_only=(view.mode_text == "New Only"),
            unlock_zip=False,
            preview_only=view.preview_var.isChecked(),
            download_artwork=view.art_var.isChecked(),
        )

    def choose(self):
        pass

    def cancel_run(self):
        self.jobs.cancel_all()
        view = self.views["scan"]
        view.cancel_btn.setEnabled(False)
        view._run_controls.hide()
        view.scan_btn.setEnabled(True)
        view._scan_state = "idle"

    def scan_new_artwork(self):
        """Start a quick artwork-only scan from the scan view."""
        view = self.views["scan"]
        if not view.library_root:
            view._feed("Choose a Games folder first")
            return

        def scan_progress(event):
            message = event.get("message", "")
            view.stage_label.setText(message)
            view.current.setText(message)
            view._feed(message)

        def verify_progress(event):
            # Called from the controller with (index, total, archive, steam_match, artwork)
            # or (index, total, archive, steam_match, None, asset_event). Accept tuples.
            if isinstance(event, tuple):
                _i, _t, archive, steam_match, _art = event[:5]
                name = getattr(archive, "display_name", None) or str(archive.path.name)
                steam = getattr(archive, "steam", None)
                message = f"{name} → {steam.name} (AppID {steam.appid})" if steam and steam.found else f"{name} → no Steam match"
            else:
                message = event.get("message", "")
            view.stage_label.setText(message)
            view.current.setText(message)
            view._feed(message)

        view._run_controls.show()
        view.cancel_btn.setEnabled(True)
        view.artwork_scan_btn.setEnabled(False)
        view._scan_state = "scanning"
        self.controller.scan_new_artwork(
            view.library_root,
            scan_progress,
            verify_progress,
            self._scan_new_artwork_done,
            download_artwork=view.art_var.isChecked(),
        )

    def scan_done(self, result):
        self.views["scan"].set_result(result)
        self.views["review"].load(result.archives, download_artwork=True)
        self.status.setText("Scan complete")
        view = self.views["scan"]
        view.cancel_btn.setEnabled(False)
        view._run_controls.hide()
        view.scan_btn.setEnabled(True)
        view._scan_state = "idle"
        self.show("review")

    def _scan_new_artwork_done(self, archives):
        self.views["scan"].finish_artwork_scan(archives)
        self.views["review"].load(archives, download_artwork=True)
        self.status.setText("Artwork scan complete")
        view = self.views["scan"]
        view.cancel_btn.setEnabled(False)
        view._run_controls.hide()
        view.artwork_scan_btn.setEnabled(True)
        view.scan_btn.setEnabled(True)
        view._scan_state = "idle"
        self.show("review")

    def save_api(self):
        key = self.views["scan"].api_entry.text().strip()
        self.config.settings["steamgriddb_api_key"] = key
        self.config.save()

    def verification_done(self):
        pass

    def verification_progress(self, *args):
        pass

    def _go_to_organize(self):
        self.show("organize")

    def _begin_organize(self, *args):
        message = args[0] if args else "Organizing…"
        self.status.setText(message)

    def finish(self, archives):
        self.views["done"].show(list(archives or []))
        self.status.setText(f"Organized {len(archives or [])} game(s)")
        self.show("done")

    def goto_done(self):
        self.show("done")

    def undo_last(self):
        rollback = getattr(self.controller, "services", None)
        if rollback is not None and getattr(rollback, "rollback", None) is not None:
            rollback.rollback.undo_last()

    def open_library(self):
        open_folder(self.config.library_root)

    def open_setup(self):
        from steam_game_organizer import _open_setup
        _open_setup(self, self.config, self.logger)

    def regenerate_html(self):
        from services.catalog_service import CatalogService
        CatalogService(self.logger, extract_folders=self.config.extract_folders).generate(self.config.library_root)
        self.status.setText("Catalog HTML regenerated")
        self.views["scan"]._feed("Catalog HTML regenerated")

    def health(self):
        from debug.diagnostics import Diagnostics
        self.status.setText(Diagnostics(self.config, self.state, self.logger).health_text())

    def diagnostics(self):
        from debug.diagnostics import Diagnostics
        self.status.setText(Diagnostics(self.config, self.state, self.logger).report())

    def _operation_failed(self, *args):
        pass

    def _operation_cancelled(self, *args):
        pass
