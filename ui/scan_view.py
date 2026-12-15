"""The scan screen: library settings, run options, API access, phases, progress, metrics, and activity feed.

ScanView shows the live timeline of cleanup, dedupe, repair, discover, audit and catalog; draws a
progress bar split into extract/compress/verify slices keyed off SCAN_STAGE_SPAN; and renders the
activity feed as work completes. It owns the library, scan-mode, conversion, artwork, preview, and
SteamGridDB controls that MainWindow wires to the scan and settings services.
"""

from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
import threading
import os
import shutil
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlparse
from .custom_theme import CTkFrame, CTkLabel, CTkButton, CTkTextbox, CTkCheckBox, CTkComboBox, CTkEntry, CTkProgressBar, panel
from .phase_timeline import PhaseTimeline
from .theme import BG, PANEL, PANEL2, PANEL3, TEXT, MUTED, ACCENT_HI, ACCENT_HOVER, ACCENT, RED, GREEN, ORANGE, ENTRY_BG, human_size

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
# 2026-12-11: restored the library browse, API key entry/save/test, plan label, and metrics label that the
# migration dropped, and fixed cancel_run (referenced a non-existent self.status) and set_elapsed (compared
# a CTkLabel widget to the string "scan", so the elapsed timer never painted).


class ScanView(ctk.CTkFrame):
    def __init__(self, parent, on_scan, on_choose=None, on_cancel=None, on_scan_artwork=None, scan_summary=None, on_save_api=None):
        super().__init__(parent, fg_color=BG)
        self.on_scan = on_scan
        self.on_choose = on_choose
        self.on_cancel = on_cancel
        self.on_scan_artwork = on_scan_artwork
        self.on_save_api = on_save_api
        self.api_var = tk.StringVar(master=self, value="")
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
        self.discovered_count = 0
        self.discovered_size = 0
        self.supported_count = 0
        self.skipped_count = 0
        self.elapsed_text = "00:00"
        self.archive_queue = []
        self.pending_lookups = {}
        self._scan_state = "idle"
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        CTkLabel(self, text="COMMAND CENTER", fg_color=PANEL, text_color=ACCENT_HI, font=("TkDefaultFont", 13, "bold")).grid(row=0, column=0, sticky="w")
        CTkLabel(self, text="Game Archive Scanner", fg_color=BG, text_color=TEXT, font=("TkDefaultFont", 28, "bold")).grid(row=1, column=0, sticky="nw", pady=(2, 0))
        body = CTkFrame(self, fg_color=BG)
        body.grid(row=2, column=0, sticky="nsew", pady=(10, 0))
        body.columnconfigure(0, weight=1, minsize=550)
        body.columnconfigure(1, weight=0, minsize=350)
        body.rowconfigure(0, weight=0)
        body.rowconfigure(1, weight=0)
        body.rowconfigure(2, weight=0)
        body.rowconfigure(3, weight=0)
        body.rowconfigure(4, weight=1)
        body.rowconfigure(5, weight=0)
        cfg = panel(body)
        cfg.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        cfg.columnconfigure(1, weight=1)
        cfg.columnconfigure(3, weight=1)

        # Keep the active library visible beside its chooser; a hidden path made scans hard to verify.
        CTkLabel(cfg, text="GAMES DIRECTORY", fg_color=PANEL, text_color=MUTED,
                 font=("TkDefaultFont", 13, "bold")).grid(row=0, column=0, sticky="w", padx=(14, 6), pady=(8, 2))
        self.library_label = CTkLabel(cfg, text="Choose a Games folder", fg_color=PANEL, text_color=TEXT,
                                      font=("TkDefaultFont", 12), anchor="w", justify="left", wraplength=600)
        self.library_label.grid(row=0, column=1, columnspan=2, sticky="ew", pady=(8, 2))
        self.browse_btn = CTkButton(cfg, text="Browse…", command=self._choose_library,
                                    fg_color=PANEL2, hover_color=PANEL3, text_color=TEXT,
                                    font=("TkDefaultFont", 12), height=38, width=140)
        self.browse_btn.grid(row=0, column=3, sticky="e", padx=(6, 14), pady=(6, 2))

        self.library_stats = CTkLabel(cfg, text="Library totals unavailable", fg_color=PANEL, text_color=MUTED,
                                      font=("TkDefaultFont", 11), anchor="w")
        self.library_stats.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 4))
        self.last_scan_label = CTkLabel(cfg, text="", fg_color=PANEL, text_color=MUTED,
                                        font=("TkDefaultFont", 11), anchor="e", justify="right")
        self.last_scan_label.grid(row=1, column=2, columnspan=2, sticky="ew", padx=(6, 14), pady=(0, 4))

        options = CTkFrame(cfg, fg_color=PANEL)
        options.grid(row=2, column=0, columnspan=4, sticky="ew", padx=14, pady=(2, 4))
        CTkLabel(options, text="MODE", fg_color=PANEL, text_color=MUTED,
                 font=("TkDefaultFont", 12, "bold")).pack(side="left", padx=(0, 10))
        self.mode_menu = CTkComboBox(options, values=["New Only", "All Archives"], variable=self.mode_var,
                                     state="readonly", width=150, height=38, command=self._refresh_plan)
        self.mode_menu.pack(side="left", padx=(0, 10))
        # MainWindow applies the persisted value after construction; do not shadow CTk's config() method.
        self.convert_var = ctk.BooleanVar(value=False)
        self.convert_var.trace_add("write", self._on_convert_change)
        self.art_var = ctk.BooleanVar(value=True)
        self.convert_cb = CTkCheckBox(options, text="Convert Archives", variable=self.convert_var,
                                      fg_color=PANEL2, text_color=TEXT, hover_color=ACCENT_HOVER,
                                      font=("TkDefaultFont", 12))
        self.convert_cb.pack(side="left", padx=(0, 16))
        self.art_cb = CTkCheckBox(options, text="Download Artwork", variable=self.art_var,
                                  fg_color=PANEL2, text_color=TEXT, hover_color=ACCENT_HOVER,
                                  font=("TkDefaultFont", 12))
        self.art_cb.pack(side="left", padx=(0, 16))
        self.preview_var = ctk.BooleanVar(value=False)
        self.preview_cb = CTkCheckBox(options, text="Preview Only", variable=self.preview_var,
                                      fg_color=PANEL2, text_color=TEXT, hover_color=ACCENT_HOVER,
                                      font=("TkDefaultFont", 12))
        self.preview_cb.pack(side="left", padx=(0, 0))
        for variable in (self.mode_var, self.convert_var, self.art_var, self.preview_var):
            variable.trace_add("write", self._refresh_plan)

        actions = CTkFrame(cfg, fg_color=PANEL)
        actions.grid(row=3, column=0, columnspan=4, sticky="ew", padx=14, pady=(0, 2))
        self.scan_btn = CTkButton(actions, text="Scan Library", command=self.on_scan,
                                  fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color=TEXT,
                                  font=("TkDefaultFont", 12, "bold"), height=38, width=160)
        self.scan_btn.pack(side="left", padx=(0, 12))
        self.artwork_scan_btn = CTkButton(actions, text="Scan + Artwork", command=self.on_scan_artwork,
                                          fg_color=PANEL2, hover_color=PANEL3, text_color=TEXT,
                                          font=("TkDefaultFont", 12), height=38, width=160)
        self.artwork_scan_btn.pack(side="left")
        self.plan_label = CTkLabel(cfg, text="", fg_color=PANEL, text_color=ACCENT_HI,
                                   font=("TkDefaultFont", 11), anchor="w", justify="left", wraplength=900)
        self.plan_label.grid(row=4, column=0, columnspan=4, sticky="ew", padx=14, pady=(2, 6))
        self._refresh_plan()

        # API settings were stored by MainWindow but the migrated view had no entry or save/test buttons.
        api_row = CTkFrame(cfg, fg_color=PANEL)
        api_row.grid(row=5, column=0, columnspan=4, sticky="ew", padx=14, pady=(0, 8))
        CTkLabel(api_row, text="STEAMGRIDDB API", fg_color=PANEL, text_color=MUTED,
                 font=("TkDefaultFont", 12, "bold")).pack(side="left", padx=(0, 12))
        self.api_entry = CTkEntry(api_row, textvariable=self.api_var, show="•", fg_color=ENTRY_BG,
                                  text_color=TEXT, border_width=0, corner_radius=6, width=260, height=38)
        self.api_entry.pack(side="left", padx=(0, 10))
        self.save_api_btn = CTkButton(api_row, text="Save API", command=self._save_api,
                                      fg_color=PANEL2, hover_color=PANEL3, text_color=TEXT,
                                      font=("TkDefaultFont", 11), height=38, width=140)
        self.save_api_btn.pack(side="left", padx=(0, 10))
        self.test_api_btn = CTkButton(api_row, text="Test API", command=self.test_api,
                                      fg_color=PANEL2, hover_color=PANEL3, text_color=TEXT,
                                      font=("TkDefaultFont", 11), height=38, width=140)
        self.test_api_btn.pack(side="left", padx=(0, 12))
        self.api_status = CTkLabel(api_row, text="API key not configured", fg_color=PANEL,
                                   text_color=MUTED, font=("TkDefaultFont", 13), anchor="w")
        self.api_status.pack(side="left", fill="x", expand=True)

        # The previous summary is useful at idle; live counts take its place while work is running.
        self._render_last_scan(self.scan_summary)
        self._refresh_library_summary()

        # Phase timeline strip under the options card.
        row_frame = CTkFrame(body, fg_color=BG)
        row_frame.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))
        CTkLabel(row_frame, text="PHASES", fg_color=MUTED, text_color=MUTED, font=("TkDefaultFont", 11, "bold")).pack(side="left", pady=(0, 4))
        self.timeline = PhaseTimeline(row_frame, SCAN_PHASES)
        self.timeline.pack(side="left", expand=True, fill="x")

        # Progress bar
        prog_frame = CTkFrame(body, fg_color=BG)
        prog_frame.grid(row=2, column=0, sticky="ew", padx=14, pady=(2, 8))
        self.progress = CTkProgressBar(prog_frame, width=500, height=20)
        self.progress.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self.progress.set(0)
        self.stage_label = CTkLabel(prog_frame, text="Idle", fg_color=BG, text_color=MUTED, font=("TkDefaultFont", 11))
        self.stage_label.pack(side="left")
        self.metrics_label = CTkLabel(body, text="Archives: 0  •  Total size: 0 B  •  Supported: 0  •  Skipped: 0  •  Elapsed: 00:00",
                                      fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 11), anchor="w")
        self.metrics_label.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 6))

        # Right column: activity feed
        right = CTkFrame(body, fg_color=BG)
        right.grid(row=1, column=1, rowspan=5, sticky="nsew", padx=(8, 0))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        CTkLabel(right, text="SCAN ACTIVITY", fg_color=PANEL, text_color=ACCENT_HI, font=("TkDefaultFont", 12, "bold")).pack(anchor="w", padx=10, pady=(8, 4))
        self.activity = CTkTextbox(right, width=280, height=200, fg_color=ENTRY_BG, text_color=TEXT,
                                   font=("TkDefaultFont", 11), corner_radius=6, border_width=0)
        self.activity.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.activity.configure(state="disabled")

        # Keep the current operation details in a visible, expanding panel below the telemetry.
        self.current = CTkLabel(body, text="Ready to scan.", fg_color=PANEL2, text_color=TEXT,
                                font=("TkDefaultFont", 12), anchor="nw", justify="left", wraplength=600)
        self.current.grid(row=4, column=0, sticky="nsew", padx=14, pady=(2, 6))

        # The cancel row is mapped by MainWindow._start and removed again by MainWindow._end.
        self._run_controls = CTkFrame(body, fg_color=BG)
        self._run_controls.grid(row=5, column=0, sticky="ew", padx=14, pady=(0, 12))
        self._run_controls.grid_remove()
        self.cancel_btn = CTkButton(self._run_controls, text="Cancel Run", command=self.cancel_run,
                                    fg_color=RED, hover_color="#c0392b", text_color="white",
                                    font=("TkDefaultFont", 12, "bold"), height=38)
        self.cancel_btn.pack(side="left")
        self.cancel_btn.configure(state="disabled")
        self._render_metrics()

    def _on_convert_change(self, *_args):
        """Persist the setting through the same config object the scan controller reads."""
        if self.controller is None:
            return
        config = self.controller.config
        config.convert_archives = bool(self.convert_var.get())
        config.save()

    def _choose_library(self):
        if self.on_choose is not None:
            self.on_choose()

    def _refresh_library_summary(self):
        """Show cheap top-level counts and available space without recursively walking the library."""
        if self.library_root is None:
            self.library_stats.configure(text="Choose a Games folder to see library totals")
            return
        root = Path(self.library_root)
        if not root.is_dir():
            self.library_stats.configure(text="Library folder is unavailable")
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
            self.library_stats.configure(
                text=f"Library totals unavailable: {type(exc).__name__}: {exc}",
                text_color=ORANGE,
            )
            return
        self.library_stats.configure(
            text=f"{folders:,} folders  |  {archives:,} root archives  |  {human_size(free)} free"
        )

    def _render_last_scan(self, summary):
        if not summary:
            self.last_scan_label.configure(text="No previous scan summary")
            return
        archives = summary.get("archives", 0)
        matched = summary.get("matched", 0)
        artwork = summary.get("artwork", 0)
        errors = summary.get("errors", 0)
        self.last_scan_label.configure(
            text=f"Last scan: {archives} archives  •  {matched} matched  •  {artwork} with artwork"
            + (f"  •  {errors} issue(s)" if errors else "")
        )

    def _refresh_plan(self, *_args):
        mode = self.mode_var.get()
        scope = "New Only" if mode == "New Only" else "All Archives"
        if self.preview_var.get():
            details = "Preview only — no files will be moved or converted"
        else:
            conversion = "ZIP/RAR → 7z" if self.convert_var.get() else "conversion off"
            artwork = "artwork enabled" if self.art_var.get() else "artwork off"
            details = f"{conversion}  •  {artwork}"
        self.plan_label.configure(
            text=f"Next scan: {scope}  •  {details}",
            text_color=ORANGE if self.preview_var.get() else ACCENT_HI,
        )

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
        self.progress.set(0)
        self.stage_label.configure(text="Preparing scan", text_color=MUTED)
        self.metrics_label.configure(
            text="Archives: 0  •  Total size: 0 B  •  Supported: 0  •  Skipped: 0  •  Elapsed: 00:00"
        )
        self.discovered_count = 0
        self.discovered_size = 0
        self.supported_count = 0
        self.skipped_count = 0
        self.elapsed_text = "00:00"
        self.current.configure(text="Preparing scan…", text_color=TEXT)
        self.last_scan_label.configure(text="Scan in progress…")
        self.activity.configure(state="normal")
        self.activity.delete("1.0", "end")
        self.activity.configure(state="disabled")

    def scanning(self):
        return self._scan_state == "scanning"

    def set_library(self, path):
        self.library_root = path
        self.library_label.configure(text=str(path) if path else "Choose a Games folder")
        self._refresh_library_summary()
        self._refresh_plan()

    def load_api(self, key):
        value = (key or "").strip()
        self.api_var.set(value)
        self.api_status.configure(
            text="API key configured" if value else "API key not configured",
            text_color=GREEN if value else MUTED,
        )

    def _save_api(self):
        if self.on_save_api is None:
            self.api_status.configure(text="API save is unavailable", text_color=RED)
            return
        self.on_save_api()
        self.api_status.configure(
            text="API key saved" if self.api_var.get().strip() else "API key cleared",
            text_color=GREEN if self.api_var.get().strip() else MUTED,
        )

    def test_api(self):
        """Validate the SteamGridDB API key on a worker thread, then post the result to the UI thread.

        The response body is drained before the response is closed so the SSL socket releases cleanly. The
        result is posted back with after(0); when there is no mainloop to land on, RuntimeError is swallowed
        so the worker thread cannot die with an uncaught traceback.
        """
        key = self.api_var.get().strip()
        if not key:
            self.api_status.configure(text="Enter an API key first", text_color=ORANGE)
            return
        self.api_status.configure(text="Testing SteamGridDB API…", text_color=ACCENT_HI)

        def _worker():
            ok = False
            try:
                api_url = "https://www.steamgriddb.com/api/v2/auth/me"
                # Bandit B310: urlopen with a variable URL could accept any scheme. Validate the
                # scheme is explicitly https before opening, so a fixed SteamGridDB endpoint is
                # the only target this worker ever contacts.
                if urlparse(api_url).scheme != "https":
                    ok = False
                else:
                    req = Request(api_url, headers={"Authorization": f"Bearer {key}"})
                    with _safe_urlopen(req, timeout=12) as response:
                        response.read()  # drain the body so the socket releases cleanly
                        ok = 200 <= getattr(response, "status", 200) < 300
            except Exception:
                ok = False

            def _post():
                try:
                    self.api_status.configure(
                        text="API key: successful" if ok else "API key: failed",
                        text_color=GREEN if ok else RED,
                    )
                except tk.TclError:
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
        if self.on_cancel is not None:
            self.on_cancel()
        else:
            self.current.configure(text="Cancel requested — stopping safely…")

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

    def _render_metrics(self):
        repair = ""
        if self.repair_total:
            grown = f"  •  Grown: {self.repair_grown}" if self.repair_grown else ""
            repair = f"  •  Converted: {self.repair_done}/{self.repair_total}  •  Space: {human_size(self.repair_free)}{grown}"
        self.metrics_label.configure(
            text=(
                f"Archives: {self.discovered_count:,}  •  Total size: {human_size(self.discovered_size)}"
                f"  •  Supported: {self.supported_count:,}  •  Skipped: {self.skipped_count:,}"
                f"{repair}  •  Elapsed: {self.elapsed_text}"
            )
        )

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
        self.current.configure(text=f"Discovering {index} of {total}: {name}" if name else "Discovering…")
        self.stage_label.configure(text=f"Discovering {index}/{total}" if total else "Discovering")
        try:
            self.progress.set((index / total) if total else 0)
        except tk.TclError:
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
        self.current.configure(text="  •  ".join(details), text_color=RED if stage == "failed" else TEXT)
        self.stage_label.configure(text=f"Repair: {stage.replace('_', ' ').title()}")
        try:
            if total and stage in SCAN_STAGE_SPAN:
                start, end = SCAN_STAGE_SPAN[stage]
                fraction = min(1.0, max(0.0, float(percent or 0) / 100))
                completed = max(0, index - 1) + start + (end - start) * fraction
                self.progress.set(min(1.0, completed / total))
            elif total and index:
                self.progress.set(min(1.0, index / total))
        except tk.TclError:
            pass

    def artwork_update(self, index, total, archive, asset_event):
        """Artwork download progress: one line per asset event, plus the current
        archive being processed."""
        message = asset_event.get("message", "") if isinstance(asset_event, dict) else str(asset_event)
        name = getattr(archive, "display_name", None) or str(archive.path.name)
        if message:
            self._feed(f"Artwork [{index} of {total}] {name}: {message}")
        self.current.configure(text=f"Artwork {index} of {total}: {name}")
        self.stage_label.configure(text=f"Artwork {index}/{total}" if total else "Artwork")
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
        self.current.configure(text=f"Verifying {index} of {total}: {name}")
        self.stage_label.configure(text=f"Verifying {index}/{total}" if total else "Verifying")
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
        self.current.configure(
            text=f"Scan complete — {total} archive(s), {matched} matched, {artwork} with artwork"
            + (f", {len(errors)} issue(s)" if errors else ""),
            text_color=ORANGE if errors else TEXT,
        )
        self.stage_label.configure(text="Scan complete", text_color=GREEN)
        try:
            self.progress.set(1.0)
        except tk.TclError:
            pass
