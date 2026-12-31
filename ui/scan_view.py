"""The scan screen: library settings, run options, API access, phases, progress, metrics, and activity feed.

ScanView shows the live timeline of cleanup, dedupe, repair, discover, audit and catalog; draws a
progress bar split into extract/compress/verify slices keyed off SCAN_STAGE_SPAN; and renders the
activity feed as work completes. It owns the library, scan-mode, conversion, artwork, preview, and
SteamGridDB controls that MainWindow wires to the scan and settings services.

Layout is defined in ui/forms/scan_view.ui and widgets are found at runtime via findChild().
Visual design happens in Qt Designer; behavior (callbacks, data binding, progress updates) lives here.

2026-12-23: Migrated from CustomTkinter to PySide6. Layout now loaded from scan_view.ui via QUiLoader;
CTkFrame/CTkLabel/CTkButton/CTkComboBox/CTkCheckBox/CTkEntry/CTkTextbox/CTkProgressBar replaced with
QFrame/QLabel/QPushButton/QComboBox/QCheckBox/QLineEdit/QTextEdit/QProgressBar; grid()/pack() replaced
with QGridLayout/QVBoxLayout/QHBoxLayout in the .ui file; tk.StringVar/ctk.StringVar/ctk.BooleanVar
replaced with widget value access + signals; configure() replaced with setStyleSheet()/setText()/setEnabled();
after() replaced with QTimer.singleShot(); tk.TclError replaced with RuntimeError.
"""

from __future__ import annotations

from pathlib import Path
import os
import shutil
import threading
from core.connection_pool import _SHARED_POOL
from urllib.parse import urlparse

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame, QLabel, QPushButton, QComboBox, QCheckBox, QLineEdit,
    QTextEdit, QProgressBar, QVBoxLayout,
)

from .phase_timeline import PhaseTimeline
from .theme import (
    load_ui, find_child, BG, PANEL, PANEL2, TEXT, MUTED, ACCENT_HI,
    RED, GREEN, ORANGE, human_size,
)  # noqa: F401
from .custom_theme import panel  # noqa: F401

# 2026-11-20: Bandit B310 — validate URL scheme before requesting to prevent
# file:// or custom scheme attacks. The SteamGridDB URL is hardcoded https,
# but bandit cannot statically confirm this.
# 2026-12-29: Switched from urllib.request.urlopen to core.connection_pool._SHARED_POOL
# (http.client) because urllib.request.urlopen fails from the PyInstaller frozen bundle
# with "No such file or directory: ...\_internal\base_library.zip".
def _safe_urlopen(url, headers=None, timeout=12):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsafe URL scheme: {parsed.scheme}")
    return _SHARED_POOL.request("GET", url, headers=headers or {})  # nosec B310 — scheme validated above

# Every phase a scan runs through, in order. Shown as a live timeline so the user can always see which step
# is running, which already finished, and which were skipped (Preview Only).
SCAN_PHASES = (("cleanup", "Cleanup"), ("dedupe", "Dedupe"), ("repair", "Repair"), ("discover", "Discover"), ("audit", "Audit"), ("catalog", "Catalog"))

# Each stage owns a slice of ONE archive's conversion, so the bar can place the tool's own percentage inside
# it and move continuously. Extraction is cheap against compression at level 9, so it gets the first quarter
# and compression - the part that takes fifteen minutes - gets most of the slice. This is the scan pass's own
# weights and they are deliberately not the organize pass's, measured on a different run: ORGANIZE_STAGE_SPAN
# in organize_view.py gives verification a larger share because that pass re-reads a rebuilt archive. The two
# shared the name STAGE_SPAN while holding different numbers, so editing one silently left the other alone.
SCAN_STAGE_SPAN = {"extracting": (0.0, 0.25), "compressing": (0.25, 0.92), "verifying": (0.92, 1.0)}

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


class ScanView(QFrame):
    def __init__(self, parent, on_scan, on_choose=None, on_cancel=None, on_scan_artwork=None, scan_summary=None, on_save_api=None, logger=None):
        super().__init__(parent)
        self.logger = logger
        self.on_scan = on_scan
        self.on_choose = on_choose
        self.on_cancel = on_cancel
        self.on_scan_artwork = on_scan_artwork
        self.on_save_api = on_save_api
        self.api_text = ""
        self.api_status = None
        self.mode_text = "New Only"
        self.scanning = False
        self.config = None
        self.library_root = None
        # Attached by MainWindow.build() once the view exists. The convert checkbox stateChanged below fires on the
        # initial `setChecked()` that shows the saved setting, which happens before there is a controller to
        # write to, so the callback has to tolerate its absence.
        self.controller = None
        # What the previous scan found, read once at construction.
        self.scan_summary = scan_summary or {}
        # Live conversion telemetry.
        self.repair_done = 0
        self.repair_free = 0
        self.repair_total = 0
        self.repair_index = 0
        self.repair_grown = 0
        self.discovered_count = 0
        self.discovered_size = 0
        self.supported_count = 0
        self.skipped_count = 0
        self.elapsed_text = "00:00"
        self.archive_queue = []
        self.pending_lookups = {}
        self._scan_state = "idle"

        # Load the screen layout from the .ui file (designed in Qt Designer).
        self._screen = load_ui(str(_UI_DIR / "scan_view.ui"), self, logger=self.logger)
        # Override the .ui file's hardcoded minimumSize (1400x900) so the screen can
        # shrink on small displays and expand on large ones.
        self._screen.setMinimumSize(0, 0)
        # 2026-12-23: ScanView is a plain QFrame with no layout of its own, so
        # self.layout() was None and addWidget crashed. Give it a layout that
        # holds the loaded .ui screen.
        self.setLayout(QVBoxLayout())
        self.layout().addWidget(self._screen, stretch=1)

        # --- references to widgets defined in scan_view.ui ---
        self.library_label = find_child(self._screen, QLabel, "libraryLabel")
        self.browse_btn = find_child(self._screen, QPushButton, "browseBtn")
        self.browse_btn.clicked.connect(self._choose_library)
        self.library_stats = find_child(self._screen, QLabel, "libraryStats")
        self.last_scan_label = find_child(self._screen,QLabel, "lastScanLabel")
        self.mode_menu = find_child(self._screen,QComboBox, "modeMenu")
        self.mode_menu.addItem("New Only")
        self.mode_menu.addItem("All Archives")
        self.mode_menu.currentTextChanged.connect(self._refresh_plan)
        self.convert_var = find_child(self._screen,QCheckBox, "convertVar")
        self.convert_var.setChecked(False)
        self.convert_var.stateChanged.connect(self._on_convert_change)
        self.convert_var.stateChanged.connect(self._refresh_plan)
        self.art_var = find_child(self._screen,QCheckBox, "artVar")
        self.art_var.setChecked(True)
        self.art_var.stateChanged.connect(self._refresh_plan)
        self.preview_var = find_child(self._screen,QCheckBox, "previewVar")
        self.preview_var.setChecked(False)
        self.preview_var.stateChanged.connect(self._refresh_plan)
        self.scan_btn = find_child(self._screen,QPushButton, "scanBtn")
        self.scan_btn.clicked.connect(self.on_scan)
        self.artwork_scan_btn = find_child(self._screen,QPushButton, "artworkScanBtn")
        self.artwork_scan_btn.clicked.connect(self.on_scan_artwork)
        self.plan_label = find_child(self._screen,QLabel, "planLabel")
        self.api_entry = find_child(self._screen,QLineEdit, "apiEntry")
        self.api_entry.setEchoMode(QLineEdit.Password)
        self.save_api_btn = find_child(self._screen,QPushButton, "saveApiBtn")
        self.save_api_btn.clicked.connect(self._save_api)
        self.test_api_btn = find_child(self._screen,QPushButton, "testApiBtn")
        self.test_api_btn.clicked.connect(self.test_api)
        self.api_status = find_child(self._screen,QLabel, "apiStatus")

        # The previous summary is useful at idle; live counts take its place while work is running.
        self._render_last_scan(self.scan_summary)
        self._refresh_library_summary()
        self._refresh_plan()

        # Phase timeline: replace the .ui placeholder with the real PhaseTimeline widget.
        timeline_placeholder = find_child(self._screen,QFrame, "timeline")
        self.timeline = PhaseTimeline(self._screen, SCAN_PHASES)
        _replace_placeholder(timeline_placeholder, self.timeline, logger=self.logger)

        # Progress bar
        self.progress = find_child(self._screen,QProgressBar, "progress")
        self.stage_label = find_child(self._screen,QLabel, "stageLabel")
        self.metrics_label = find_child(self._screen,QLabel, "metricsLabel")

        # Right column: activity feed
        self.activity = find_child(self._screen,QTextEdit, "activity")
        self.activity.setReadOnly(True)

        # Keep the current operation details in a visible, expanding panel below the telemetry.
        self.current = find_child(self._screen,QLabel, "current")
        self.current.setWordWrap(True)

        # The cancel row is mapped by MainWindow._start and removed again by MainWindow._end.
        self._run_controls = find_child(self._screen,QFrame, "runControls")
        self.cancel_btn = find_child(self._screen,QPushButton, "cancelBtn")
        self.cancel_btn.clicked.connect(self.cancel_run)
        self.cancel_btn.setEnabled(False)
        self._run_controls.hide()

        self._render_metrics()

    def _on_convert_change(self, state):
        """Persist the setting through the same config object the scan controller reads."""
        if self.controller is None:
            return
        config = self.controller.config
        config.convert_archives = bool(state == Qt.Checked)
        config.save()

    def _choose_library(self):
        if self.on_choose is not None:
            self.on_choose()

    def _refresh_library_summary(self):
        """Show cheap top-level counts and available space without recursively walking the library."""
        if self.library_root is None:
            self.library_stats.setText("Choose a Games folder to see library totals")
            return
        root = Path(self.library_root)
        if not root.is_dir():
            self.library_stats.setText("Library folder is unavailable")
            return
        try:
            folders = 0
            archives = 0
            with os.scandir(root) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        folders += 1
                    elif Path(entry.name).suffix.lower() in {".7z", ".zip", ".rar"}:
                        archives += 1
            free = shutil.disk_usage(root).free
        except OSError as exc:
            self.library_stats.setText(f"Library totals unavailable: {type(exc).__name__}: {exc}")
            self.library_stats.setStyleSheet(f"color: {ORANGE}; font-size: 11px; background-color: {PANEL};")
            return
        self.library_stats.setText(f"{folders:,} folders  |  {archives:,} root archives  |  {human_size(free)} free")
        self.library_stats.setStyleSheet(f"color: {MUTED}; font-size: 11px; background-color: {PANEL};")

    def _render_last_scan(self, summary):
        if not summary:
            self.last_scan_label.setText("No previous scan summary")
            return
        archives = summary.get("archives", 0)
        matched = summary.get("matched", 0)
        artwork = summary.get("artwork", 0)
        errors = summary.get("errors", 0)
        text = f"Last scan: {archives} archives  •  {matched} matched  •  {artwork} with artwork"
        if errors:
            text += f"  •  {errors} issue(s)"
        self.last_scan_label.setText(text)

    def _refresh_plan(self, *_args):
        mode = self.mode_menu.currentText()
        self.mode_text = mode  # keep mode_text in sync with the dropdown so scan() can read it
        scope = "New Only" if mode == "New Only" else "All Archives"
        if self.preview_var.isChecked():
            details = "Preview only — no files will be moved or converted"
        else:
            conversion = "ZIP/RAR → 7z" if self.convert_var.isChecked() else "conversion off"
            artwork = "artwork enabled" if self.art_var.isChecked() else "artwork off"
            details = f"{conversion}  •  {artwork}"
        color = ORANGE if self.preview_var.isChecked() else ACCENT_HI
        self.plan_label.setText(f"Next scan: {scope}  •  {details}")
        self.plan_label.setStyleSheet(f"color: {color}; font-size: 11px; background-color: {PANEL};")

    # ------------------------------------------------------------------ behaviour

    def begin_scan(self, quick=False):
        self.scan_dir = None
        self.scan_files = None
        self.files_to_scan = None
        self.current_index = 0
        self.files_remaining = 0
        self.current_file = None
        self.archive_queue.clear()
        self.pending_lookups.clear()
        self.current_archive = None
        self.current_archive_index = None
        self.current_file_index = None
        self.current_archive_name = None
        self.current_size = None
        self.current_size_str = None
        self.cancelled = False
        self.active_task = None
        self.last_progress_ts = None
        self.last_progress_interval = None
        self.bytes_read = 0
        self.total_size = None
        self._stop_event = None
        self._stop_event = threading.Event()
        self.active_job = None
        self.scanning = True
        self.repair_done = 0
        self.repair_free = 0
        self.repair_total = 0
        self.repair_index = 0
        self.repair_grown = 0
        self.timeline.reset()
        self.progress.setValue(0)
        self.stage_label.setText("Preparing scan")
        self.stage_label.setStyleSheet(f"color: {MUTED}; font-size: 11px; background-color: {BG};")
        self.metrics_label.setText("Archives: 0  •  Total size: 0 B  •  Supported: 0  •  Skipped: 0  •  Elapsed: 00:00")
        self.discovered_count = 0
        self.discovered_size = 0
        self.supported_count = 0
        self.skipped_count = 0
        self.elapsed_text = "00:00"
        self.current.setText("Preparing scan…")
        self.current.setStyleSheet(f"color: {TEXT}; font-size: 12px; background-color: {PANEL2};")
        self.last_scan_label.setText("Scan in progress…")
        self.activity.setReadOnly(False)
        self.activity.clear()
        self.activity.setReadOnly(True)

    # Removed the shadowed scanning() method: self.scanning is a bool attribute set in
    # begin_scan(); keeping a method with the same name made it unreachable. Callers that
    # need the scan state should read self._scan_state == "scanning" instead.

    def set_library(self, path):
        self.library_root = path
        self.library_label.setText(str(path) if path else "Choose a Games folder")
        self._refresh_library_summary()
        self._refresh_plan()

    def load_api(self, key):
        value = (key or "").strip()
        self.api_text = value
        self.api_entry.setText(value)
        self.api_status.setText("API key configured" if value else "API key not configured")
        self.api_status.setStyleSheet(f"color: {GREEN if value else MUTED}; font-size: 13px; background-color: {PANEL};")

    def _save_api(self):
        if self.on_save_api is None:
            self.api_status.setText("API save is unavailable")
            self.api_status.setStyleSheet(f"color: {RED}; font-size: 13px; background-color: {PANEL};")
            return
        self.on_save_api()
        self.api_status.setText("API key saved" if self.api_entry.text().strip() else "API key cleared")
        self.api_status.setStyleSheet(f"color: {GREEN if self.api_entry.text().strip() else MUTED}; font-size: 13px; background-color: {PANEL};")

    def test_api(self):
        """Validate the SteamGridDB API key on a worker thread, then post the result to the UI thread."""
        key = self.api_entry.text().strip()
        if not key:
            self.api_status.setText("Enter an API key first")
            self.api_status.setStyleSheet(f"color: {ORANGE}; font-size: 13px; background-color: {PANEL};")
            return
        self.api_status.setText("Testing SteamGridDB API…")
        self.api_status.setStyleSheet(f"color: {ACCENT_HI}; font-size: 13px; background-color: {PANEL};")

        def _worker():
            ok = False
            try:
                api_url = "https://www.steamgriddb.com/api/v2/auth/me"
                if urlparse(api_url).scheme != "https":
                    ok = False
                else:
                    response = _safe_urlopen(api_url, headers={"Authorization": f"Bearer {key}"}, timeout=12)
                    response.read()
                    ok = 200 <= getattr(response, "status", 200) < 300
            except Exception:
                ok = False

            def _post():
                try:
                    self.api_status.setText("API key: successful" if ok else "API key: failed")
                    self.api_status.setStyleSheet(f"color: {GREEN if ok else RED}; font-size: 13px; background-color: {PANEL};")
                except RuntimeError:
                    pass

            try:
                QTimer.singleShot(0, _post)
            except RuntimeError:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def cancel_run(self):
        if not self.scanning:
            return
        self.cancelled = True
        if self._stop_event:
            self._stop_event.set()
        if self.on_cancel is not None:
            self.on_cancel()
        else:
            self.current.setText("Cancel requested — stopping safely…")

    def accept_archive(self, archive):
        pass

    def skip_archive(self, archive):
        pass

    def phase_update(self, event):
        """Advance the phase timeline for a pipeline-stage event."""
        stage = event.get("stage", "")
        message = event.get("message", "")
        key = stage[:-5] if stage.endswith("_done") else stage

        if key in self.timeline.states:
            if stage.endswith("_done") or stage == "artwork":
                self.timeline.done(key)
            else:
                self.timeline.start(key)
        if message:
            self._feed(message)

    def _feed(self, text):
        self.activity.setReadOnly(False)
        self.activity.append(text)
        self.activity.setReadOnly(True)
        scrollbar = self.activity.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _render_metrics(self):
        repair = ""
        if self.repair_total:
            grown = f"  •  Grown: {self.repair_grown}" if self.repair_grown else ""
            repair = f"  •  Converted: {self.repair_done}/{self.repair_total}  •  Space: {human_size(self.repair_free)}{grown}"
        self.metrics_label.setText(
            f"Archives: {self.discovered_count:,}  •  Total size: {human_size(self.discovered_size)}"
            f"  •  Supported: {self.supported_count:,}  •  Skipped: {self.skipped_count:,}"
            f"{repair}  •  Elapsed: {self.elapsed_text}"
        )

    # ------------------------------------------------------------------ live telemetry from the run

    def progress_update(self, *event):
        """Discovery progress: seven positional values (candidates, index, total,
        total_size, supported, skipped, path). Rendered as a feed line and a
        live 'current file' label."""
        if not event:
            return
        candidates, index, total, total_size, supported, skipped, path = event[:7]
        self.discovered_count = int(candidates or 0)
        self.discovered_size = int(total_size or 0)
        self.supported_count = int(supported or 0)
        self.skipped_count = int(skipped or 0)
        self._render_metrics()
        name = str(Path(path).name) if path else ""
        msg = f"Discovered {index} of {total}  •  {supported} supported  •  {skipped} skipped"
        if name:
            msg += f"  •  {name}"
        self._feed(msg)
        self.current.setText(f"Discovering {index} of {total}: {name}" if name else "Discovering…")
        self.current.setStyleSheet(f"color: {TEXT}; font-size: 12px; background-color: {PANEL2};")
        self.stage_label.setText(f"Discovering {index}/{total}" if total else "Discovering")
        try:
            self.progress.setValue(int((index / total) if total else 0))
        except RuntimeError:
            pass

    def repair_update(self, event):
        """Conversion-repair progress: a structured dict with stage, message, and
        optional index/total/file/game. Rendered into the feed and the current label."""
        if isinstance(event, str):
            event = {"stage": "working", "message": event}
        stage = event.get("stage", "")
        message = event.get("message", "")
        index = int(event.get("index") or 0)
        total = int(event.get("total") or 0)
        file = event.get("file", "")
        game = event.get("game", "")
        percent = event.get("tool_percent")
        source_bytes = int(event.get("source_bytes") or 0)
        extracted_bytes = int(event.get("extracted_bytes") or 0)
        target_bytes = int(event.get("target_bytes") or 0)
        if total:
            self.repair_total = total
            self.repair_index = index or self.repair_index
            self._render_metrics()
        if stage == "converted":
            self.repair_done += 1
            self.repair_free += source_bytes - target_bytes
            if target_bytes > source_bytes:
                self.repair_grown += 1
            self._render_metrics()
        elif stage in ("failed", "skipped"):
            self._render_metrics()
        if message:
            prefix = f"[{index} of {total}] " if total else ""
            self._feed(f"Repair {stage}: {prefix}{message}")
        elif file:
            parts = [f"{stage}: {file}"]
            if source_bytes:
                parts.append(human_size(source_bytes))
            if extracted_bytes:
                parts.append(f"extracted {human_size(extracted_bytes)}")
            if target_bytes:
                parts.append(human_size(target_bytes))
                saved = source_bytes - target_bytes
                if saved > 0:
                    parts.append(f"{human_size(saved)} saved")
            self._feed(" • ".join(parts))
        details = [f"{stage.replace('_', ' ').title()}"]
        if total:
            details.append(f"{index} of {total}")
        if percent is not None:
            details.append(f"{percent}%")
        level = event.get("level")
        if level is not None:
            details.append(f"level {level}")
        if file or game:
            details.append(str(file or game))
        if event.get("tool_file"):
            details.append(Path(str(event["tool_file"])).name)
        if source_bytes:
            details.append(f"source {human_size(source_bytes)}")
        if extracted_bytes:
            details.append(f"extracted {human_size(extracted_bytes)}")
        if target_bytes:
            details.append(f"output {human_size(target_bytes)}")
        self.current.setText("  •  ".join(details))
        self.current.setStyleSheet(f"color: {RED if stage == 'failed' else TEXT}; font-size: 12px; background-color: {PANEL2};")
        self.stage_label.setText(f"Repair: {stage.replace('_', ' ').title()}")
        try:
            if total and stage in SCAN_STAGE_SPAN:
                start, end = SCAN_STAGE_SPAN[stage]
                fraction = min(1.0, max(0.0, float(percent or 0) / 100))
                completed = max(0, index - 1) + start + (end - start) * fraction
                self.progress.setValue(min(100, int(completed / total * 100)))
            elif total and index:
                self.progress.setValue(min(100, int(index / total * 100)))
        except RuntimeError:
            pass

    def artwork_update(self, index, total, archive, asset_event):
        """Artwork download progress: one line per asset event, plus the current
        archive being processed."""
        message = asset_event.get("message", "") if isinstance(asset_event, dict) else str(asset_event)
        name = getattr(archive, "display_name", None) or str(archive.path.name)
        if message:
            self._feed(f"Artwork [{index} of {total}] {name}: {message}")
        self.current.setText(f"Artwork {index} of {total}: {name}")
        self.stage_label.setText(f"Artwork {index}/{total}" if total else "Artwork")
        try:
            if total:
                self.progress.setValue(int(index / total * 100))
        except RuntimeError:
            pass

    def verification_update(self, index, total, archive, steam_match):
        """Steam verification progress: one line per archive with the match result."""
        name = getattr(archive, "display_name", None) or str(archive.path.name)
        steam = getattr(archive, "steam", None)
        if steam and steam.found:
            self._feed(f"Verified [{index} of {total}] {name} → {steam.name} (AppID {steam.appid})")
        else:
            self._feed(f"Verified [{index} of {total}] {name} → no Steam match")
        self.current.setText(f"Verifying {index} of {total}: {name}")
        self.stage_label.setText(f"Verifying {index}/{total}" if total else "Verifying")
        try:
            if total:
                self.progress.setValue(int(index / total * 100))
        except RuntimeError:
            pass

    def finish_artwork_scan(self, archives):
        """Called when a quick artwork scan finishes. Marks the artwork phase done
        and reports the count."""
        self.timeline.done("artwork")
        count = len(archives or [])
        self._feed(f"Artwork scan complete — {count} archive(s) processed")
        self.current.setText(f"Artwork scan complete — {count} archive(s)")
        try:
            self.progress.setValue(100)
        except RuntimeError:
            pass

    def set_elapsed(self, text):
        self.elapsed_text = text
        self._render_metrics()

    def set_result(self, result):
        """Keep the last scan result so MainWindow can hand it to Review/Done after verification."""
        self.scan_result = result
        archives = list(getattr(result, "archives", []) or [])
        total = len(archives)
        matched = sum(1 for a in archives if getattr(a.steam, "found", False))
        artwork = sum(1 for a in archives if getattr(a, "artwork", None) and a.artwork.present())
        errors = list(getattr(result, "errors", []) or [])
        self._render_last_scan({"archives": total, "matched": matched, "artwork": artwork, "errors": len(errors)})
        self._feed(f"Scan complete — {total} archive(s) found, {matched} matched on Steam")
        self.current.setText(f"Scan complete — {total} archive(s), {matched} matched, {artwork} with artwork" + (f", {len(errors)} issue(s)" if errors else ""))
        self.current.setStyleSheet(f"color: {ORANGE if errors else TEXT}; font-size: 12px; background-color: {PANEL2};")
        self.stage_label.setText("Scan complete")
        self.stage_label.setStyleSheet(f"color: {GREEN}; font-size: 11px; background-color: {BG};")
        try:
            self.progress.setValue(100)
        except RuntimeError:
            pass
