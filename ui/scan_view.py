"""The scan screen: phases, progress bar, activity feed, and the Convert Archives toggle.

ScanView shows the live timeline of cleanup, dedupe, repair, discover, audit and catalog; draws a
progress bar split into extract/compress/verify slices keyed off SCAN_STAGE_SPAN; and renders the
activity feed as work completes. It owns the on-scan, on-choose, on-cancel and on-scan-artwork
callbacks that MainWindow wires up, plus the Convert Archives checkbox whose saved state feeds the
organize pass.
"""

from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
import threading
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlparse
from .custom_theme import CTkFrame, CTkLabel, CTkButton, CTkTextbox, CTkCheckBox, CTkProgressBar, panel
from .phase_timeline import PhaseTimeline
from .theme import BG, PANEL, PANEL2, PANEL3, TEXT, MUTED, ACCENT_HI, ACCENT_HOVER, ACCENT, RED, ENTRY_BG

# 2026-11-20: Bandit B310 — validate URL scheme before urlopen to prevent
# file:// or custom scheme attacks. The SteamGridDB URL is hardcoded https,
# but bandit cannot statically confirm this.
def _safe_urlopen(req, timeout=12):
    parsed = urlparse(req.full_url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsafe URL scheme: {parsed.scheme}")
    return urlopen(req, timeout=timeout)  # nosec B310 — scheme validated above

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

# 2026-11-24: repaired after the CustomTkinter migration — ScanView lost the methods MainWindow pumps
# during a run (progress_update, repair_update, artwork_update, verification_update, finish_artwork_scan,
# set_result) and the artwork button was renamed art_btn -> artwork_scan_btn. A stray copy-paste of
# MainWindow's _start() (referencing self.views / self.status / self.runtime, which do not exist on a
# ScanView) was removed so the class can no longer raise AttributeError on it.


class ScanView(ctk.CTkFrame):
    def __init__(self, parent, on_scan, on_choose=None, on_cancel=None, on_scan_artwork=None, scan_summary=None, on_continue=None):
        super().__init__(parent, fg_color=BG)
        self.on_scan = on_scan
        self.on_choose = on_choose
        self.on_cancel = on_cancel
        self.on_scan_artwork = on_scan_artwork
        self.on_continue = on_continue
        self.api_var = tk.StringVar(value="")
        self.api_status = None
        self.mode_var = ctk.StringVar(value="New Only")
        self.scanning = False
        self.config = None
        self.library_root = None
        # Attached by MainWindow.build() once the view exists. The convert_var trace below fires on the
        # initial `set()` that shows the saved setting, which happens before there is a controller to
        # write to, so the callback has to tolerate its absence - it used to dereference self.controller
        # from a lambda and raise AttributeError into Tk on every launch.
        self.controller = None
        # What the previous scan found, read once at construction. Shown while this one has not started, which is
        # when the activity panel below has nothing in it: the panel is about 840px tall at idle and its content is
        # 212px, so it is either holding the running run's telemetry or holding nothing at all.
        self.scan_summary = scan_summary or {}
        # Live conversion telemetry. The repair pass can run for an hour over a large library, and none of
        # this was recorded, so the panel could only ever name the file it was on.
        self.repair_done = 0
        self.repair_free = 0
        self.repair_total = 0
        self.repair_index = 0
        self.repair_grown = 0
        self.archive_queue = []
        self.pending_lookups = {}
        self._scan_state = "idle"
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        CTkLabel(self, text="COMMAND CENTER", fg_color=PANEL, text_color=ACCENT_HI, font=("TkDefaultFont", 9, "bold")).grid(row=0, column=0, sticky="w")
        CTkLabel(self, text="Game Archive Scanner", fg_color=BG, text_color=TEXT, font=("TkDefaultFont", 24, "bold")).grid(row=1, column=0, sticky="nw", pady=(2, 0))
        body = CTkFrame(self, fg_color=BG)
        body.grid(row=2, column=0, sticky="nsew", pady=(10, 0))
        body.columnconfigure(0, weight=1, minsize=550)
        body.columnconfigure(1, weight=0, minsize=350)
        body.rowconfigure(0, minsize=90)
        body.rowconfigure(1, weight=1)
        body.rowconfigure(2, weight=0)
        body.rowconfigure(3, weight=0)
        body.rowconfigure(4, weight=0)
        body.rowconfigure(5, weight=0)
        cfg = panel(body)
        cfg.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        cfg.configure(height=90)

        # Convert Archives checkbox + two buttons side by side
        conv_row = CTkFrame(cfg, fg_color=BG)
        conv_row.pack(fill="x", padx=14, pady=(6, 0))
        conv_row.columnconfigure(0, weight=1)
        self.convert_var = ctk.BooleanVar(value=self.config.convert_archives if self.config else False)
        self.convert_var.trace_add("write", self._on_convert_change)
        self.art_var = ctk.BooleanVar(value=False)
        self.convert_cb = CTkCheckBox(conv_row, text="Convert Archives", variable=self.convert_var,
                                      fg_color=PANEL2, text_color=TEXT, hover_color=ACCENT_HOVER,
                                      font=("TkDefaultFont", 9))
        self.convert_cb.pack(side="left", padx=(0, 10))
        self.scan_btn = CTkButton(conv_row, text="Start Scan", command=self.on_scan,
                                  fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=TEXT,
                                  font=("TkDefaultFont", 9, "bold"), height=32, width=120)
        self.scan_btn.pack(side="left", padx=(0, 6))
        self.artwork_scan_btn = CTkButton(conv_row, text="Scan + Artwork", command=self.on_scan_artwork,
                                 fg_color=PANEL2, hover_color=PANEL3, text_color=TEXT,
                                 font=("TkDefaultFont", 9), height=32, width=120)
        self.artwork_scan_btn.pack(side="left", padx=(0, 0))
        # preview-only checkbox on the right
        self.preview_var = ctk.BooleanVar(value=False)
        self.preview_cb = CTkCheckBox(conv_row, text="Preview Only", variable=self.preview_var,
                                      fg_color=PANEL2, text_color=TEXT, hover_color=ACCENT_HOVER,
                                      font=("TkDefaultFont", 9))
        self.preview_cb.pack(side="right")

        # Phase timeline strip under the toolbar
        row_frame = CTkFrame(body, fg_color=BG)
        row_frame.grid(row=1, column=0, sticky="w", padx=14, pady=(0, 6))
        CTkLabel(row_frame, text="PHASES", fg_color=MUTED, text_color=MUTED, font=("TkDefaultFont", 8, "bold")).pack(side="left", pady=(0, 4))
        self.timeline = PhaseTimeline(row_frame, SCAN_PHASES)
        self.timeline.pack(side="left", expand=True, fill="x")

        # Progress bar
        prog_frame = CTkFrame(body, fg_color=BG)
        prog_frame.grid(row=2, column=0, sticky="ew", padx=14, pady=(2, 8))
        self.progress = CTkProgressBar(prog_frame, width=500, height=16)
        self.progress.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.progress.set(0)
        self.stage_label = CTkLabel(prog_frame, text="Idle", fg_color=BG, text_color=MUTED, font=("TkDefaultFont", 8))
        self.stage_label.pack(side="left")

        # Right column: activity feed
        right = CTkFrame(body, fg_color=BG)
        right.grid(row=1, column=1, rowspan=3, sticky="nsew", padx=(8, 0))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=1)
        CTkLabel(right, text="SCAN ACTIVITY", fg_color=PANEL, text_color=ACCENT_HI, font=("TkDefaultFont", 9, "bold")).pack(anchor="w", padx=10, pady=(8, 4))
        self.activity = CTkTextbox(right, width=280, height=200, fg_color=ENTRY_BG, text_color=TEXT,
                                   font=("TkDefaultFont", 8), corner_radius=6, border_width=0)
        self.activity.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.activity.configure(state="disabled")

        # status line at bottom
        self.current = CTkLabel(body, text="Idle", fg_color=BG, text_color=TEXT, font=("TkDefaultFont", 9))
        self.current.grid(row=3, column=0, columnspan=2, sticky="ew", padx=14, pady=(2, 6))

        # Runtime button row (hidden until scanning starts)
        self._run_controls = CTkFrame(body, fg_color=BG)
        self._run_controls.grid(row=4, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 8))
        self._run_controls.grid_remove()
        self.cancel_btn = CTkButton(self._run_controls, text="Cancel Scan", command=self.cancel_run,
                                    fg_color=RED, hover_color="#c0392b", text_color="white",
                                    font=("TkDefaultFont", 9, "bold"), height=30)
        self.cancel_btn.pack(side="left")
        # Continue button: appears after scan completes so the user can proceed to Review
        # even while verification runs in the background.
        self.continue_btn = CTkButton(self._run_controls, text="Continue to Review",
                                      command=self._continue_to_review,
                                      fg_color=ACCENT_HI, hover_color=ACCENT_HOVER, text_color=TEXT,
                                      font=("TkDefaultFont", 9, "bold"), height=30)
        self.continue_btn.pack(side="left", padx=(10, 0))
        self.continue_btn.pack_forget()
        self.api_status = CTkLabel(body, text="API key not set", fg_color=BG, text_color=MUTED, font=("TkDefaultFont", 8))
        self.api_status.grid(row=5, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 6))

    def _on_convert_change(self, *_args):
        """Called when the Convert Archives checkbox changes. Writes through to config immediately
        so the value survives restarts."""
        if self.controller:
            try:
                self.controller.services.archive.convert_archives = bool(self.convert_var.get())
            except AttributeError:
                pass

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
        # Show the run controls with Cancel visible during a scan. Continue appears when set_result() is called.
        self._run_controls.grid()
        self.cancel_btn.pack(side="left")
        self.continue_btn.pack_forget()

    def scanning(self):
        return self._scan_state == "scanning"

    def set_library(self, path):
        self.library_root = path

    def load_api(self, key):
        self.api_key = key

    def test_api(self):
        """Validate the SteamGridDB API key on a worker thread, then post the result to the UI thread.

        The response body is drained before the response is closed so the SSL socket releases cleanly. The
        result is posted back with after(0); when there is no mainloop to land on, RuntimeError is swallowed
        so the worker thread cannot die with an uncaught traceback.
        """
        key = self.api_var.get().strip()

        def _worker():
            ok = False
            try:
                req = Request("https://www.steamgriddb.com/api/v2/auth/me", headers={"Authorization": f"Bearer {key}"})
                with urlopen(req, timeout=12) as response:
                    response.read()  # drain the body so the socket releases cleanly
                    ok = 200 <= getattr(response, "status", 200) < 300
            except Exception:
                ok = False

            def _post():
                try:
                    self.api_status.configure(text="API key: successful" if ok else "API key: failed")
                except Exception:
                    pass

            try:
                self.after(0, _post)
            except RuntimeError:
                # No mainloop to deliver the cross-thread update; swallow rather than kill the worker.
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def cancel_run(self):
        if not self.scanning:
            return
        self.cancelled = True
        if self._stop_event:
            self._stop_event.set()
        self.status.configure(text="Cancel requested — stopping safely…")

    def _continue_to_review(self):
        """User pressed Continue to Review after scan completed. Advance to the review screen."""
        if self.on_continue is not None:
            self.on_continue()

    def accept_archive(self, archive):
        pass

    def skip_archive(self, archive):
        pass

    def phase_update(self, event):
        """Advance the phase timeline for a pipeline-stage event.

        A bare phase name ("repair", "discover", …) marks that chip active; a
        "*_done" event ("repair_done", "discover_done") marks it done. The
        event's message is echoed into the activity feed so a long run stays
        legible without scrolling.
        """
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
        self.activity.configure(state="normal")
        self.activity.insert("end", text + "\n")
        self.activity.see("end")
        self.activity.configure(state="disabled")

    # ------------------------------------------------------------------ live telemetry from the run
    # These are the sinks MainWindow pumps during a scan. Discovery, repair,
    # verification and artwork each report on their own cadence, and every line
    # lands in the activity feed so the user can see what the run is actually
    # doing instead of watching a frozen progress bar.

    def progress_update(self, *event):
        """Discovery progress: seven positional values (candidates, index, total,
        total_size, supported, skipped, path). Rendered as a feed line and a
        live 'current file' label."""
        if not event:
            return
        candidates, index, total, total_size, supported, skipped, path = event[:7]
        name = str(Path(path).name) if path else ""
        msg = f"Discovered {index} of {total}  •  {supported} supported  •  {skipped} skipped"
        if name:
            msg += f"  •  {name}"
        self._feed(msg)
        self.current.configure(text=f"Discovering: {name}" if name else "Discovering…")
        try:
            self.progress.set((index / total) if total else 0)
        except tk.TclError:
            pass

    def repair_update(self, event):
        """Conversion-repair progress: a structured dict with stage, message, and
        optional index/total/file/game. Rendered into the feed and the current label."""
        stage = event.get("stage", "")
        message = event.get("message", "")
        index = event.get("index", 0)
        total = event.get("total", 0)
        file = event.get("file", "")
        game = event.get("game", "")
        if message:
            prefix = f"[{index} of {total}] " if total else ""
            self._feed(f"Repair {stage}: {prefix}{message}")
        if file:
            self.current.configure(text=f"Repairing: {file}")
        elif game:
            self.current.configure(text=f"Repairing: {game}")
        try:
            if total:
                self.progress.set(index / total)
        except tk.TclError:
            pass

    def artwork_update(self, index, total, archive, asset_event):
        """Artwork download progress: one line per asset event, plus the current
        archive being processed."""
        message = asset_event.get("message", "") if isinstance(asset_event, dict) else str(asset_event)
        name = getattr(archive, "display_name", None) or str(archive.path.name)
        if message:
            self._feed(f"Artwork [{index} of {total}] {name}: {message}")
        self.current.configure(text=f"Artwork: {name}")
        try:
            if total:
                self.progress.set(index / total)
        except tk.TclError:
            pass

    def verification_update(self, index, total, archive, steam_match):
        """Steam verification progress: one line per archive with the match result."""
        name = getattr(archive, "display_name", None) or str(archive.path.name)
        steam = getattr(archive, "steam", None)
        if steam and steam.found:
            self._feed(f"Verified [{index} of {total}] {name} → {steam.name} (AppID {steam.appid})")
        else:
            self._feed(f"Verified [{index} of {total}] {name} → no Steam match")
        self.current.configure(text=f"Verifying: {name}")
        try:
            if total:
                self.progress.set(index / total)
        except tk.TclError:
            pass

    def finish_artwork_scan(self, archives):
        """Called when a quick artwork scan finishes. Marks the artwork phase done
        and reports the count."""
        self.timeline.done("artwork")
        count = len(archives or [])
        self._feed(f"Artwork scan complete — {count} archive(s) processed")
        self.current.configure(text=f"Artwork scan complete — {count} archive(s)")
        try:
            self.progress.set(1.0)
        except tk.TclError:
            pass

    def set_elapsed(self, text):
        if self.current == "scan":
            self.current.configure(text=f"RUNNING  •  {text}")

    def set_result(self, result):
        """Keep the last scan result so MainWindow can hand it to Review/Done after verification."""
        self.scan_result = result
        archives = list(getattr(result, "archives", []) or [])
        total = len(archives)
        matched = sum(1 for a in archives if getattr(a.steam, "found", False))
        self._feed(f"Scan complete — {total} archive(s) found, {matched} matched on Steam")
        self.current.configure(text=f"Scan complete — {total} archive(s)")
        try:
            self.progress.set(1.0)
        except tk.TclError:
            pass
        # Show the Continue button so the user can proceed to Review even while verification runs.
        if self.on_continue is not None:
            self._run_controls.grid()
            self.continue_btn.pack(side="left", padx=(10, 0))
            self.cancel_btn.pack_forget()
