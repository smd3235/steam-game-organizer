"""The scan screen: phases, progress bar, activity feed, and the Convert Archives toggle.

ScanView shows the live timeline of cleanup, dedupe, repair, discover, audit and catalog; draws a
progress bar split into extract/compress/verify slices keyed off SCAN_STAGE_SPAN; and renders the
activity feed as work completes. It owns the on-scan, on-choose, on-cancel and on-scan-artwork
callbacks that MainWindow wires up, plus the Convert Archives checkbox whose saved state feeds the
organize pass.

When verification completes, on_verification_done() is called - MainWindow wires this to
show("review"), so the user never lands on Review with unmatched archives because they clicked
Continue before Steam matching finished.
"""

from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
import threading
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlparse
from .custom_theme import CTkEntry, CTkFrame, CTkLabel, CTkButton, CTkTextbox, CTkCheckBox, CTkProgressBar, panel
from .phase_timeline import PhaseTimeline
from .theme import BG, PANEL, PANEL2, PANEL3, TEXT, MUTED, ACCENT_HI, ACCENT_HOVER, ACCENT, RED, ENTRY_BG, GREEN, ORANGE

# 2026-11-20: Bandit B310 — validate URL scheme before urlopen to prevent
# file:// or custom scheme attacks. The SteamGridDB URL is hardcoded https,
# but bandit cannot statically confirm this.
def _safe_urlopen(req, timeout=12):
    parsed = urlparse(req.full_url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsafe URL scheme: {parsed.scheme}")
    return urlopen(req, timeout=timeout)  # nosec B310 — scheme validated above

# Every phase a scan runs through, in order. Shown as a live timeline so the user can always see which step
# is running, which already finished, and which were skipped (Preview Only). Verification is included because
# controller.scan() runs Steam identification inline during the scan job and emits verification/verification_done
# phase events; without it here those events fall through to repair_update() and are mislabeled "Repair ...".
SCAN_PHASES = (("cleanup", "Cleanup"), ("dedupe", "Dedupe"), ("repair", "Repair"), ("discover", "Discover"), ("audit", "Audit"), ("catalog", "Catalog"), ("verification", "Verification"))

# Each stage owns a slice of ONE archive's conversion, so the bar can place the tool's own percentage inside
# it and move continuously. Extraction is cheap against compression at level 9, so it gets the first quarter
# and compression - the part that takes fifteen minutes - gets most of the slice. This is the scan pass's own
# weights and they are deliberately not the organize pass's, measured on a different run: ORGANIZE_STAGE_SPAN
# in organize_view.py gives verification a larger share because that pass re-reads a rebuilt archive. The two
# shared the name STAGE_SPAN while holding different numbers, so editing one silently left the other alone.
SCAN_STAGE_SPAN = {"extracting": (0.0, 0.25), "compressing": (0.25, 0.92), "verifying": (0.92, 1.0)}

# Estimated per-archive processing time for ETA estimation (seconds)
EST_SECONDS_PER_ARCHIVE = 1.5


class ScanView(ctk.CTkFrame):
    def __init__(self, parent, on_scan, on_choose=None, on_cancel=None, scan_summary=None, on_continue=None, on_verification_done=None):
        super().__init__(parent, fg_color=BG)
        self.on_scan = on_scan
        self.on_choose = on_choose
        self.on_cancel = on_cancel
        self.on_continue = on_continue
        self.on_verification_done = on_verification_done
        self.api_var = tk.StringVar(value="")
        self.api_status = None
        self.mode_var = ctk.StringVar(value="New Only")
        self.scanning = False
        self.config = None
        self.library_root = None
        self.controller = None
        self.scan_summary = scan_summary or {}
        self.repair_done = 0
        self.repair_free = 0
        self.repair_total = 0
        self.repair_index = 0
        self.repair_grown = 0
        self.archive_queue = []
        self.pending_lookups = {}
        self._scan_state = "idle"
        self._start_time = None
        self._eta_seconds = None
        # Verification tracking - matched/mismatched archives for the match-rate stat and
        # the "archives that didn't match" list so the user can see what Steam couldn't identify.
        self._matched_count = 0
        self._total_count = 0
        self._unmatched_archives = []
        self._verification_complete = False

        self._build_ui()

    def _build_ui(self):
        """Build the scan view UI with clear sections: header, config, phases, progress, activity, status."""
        self.columnconfigure(0, weight=1)
        self.rowconfigure(5, weight=1)

        # "" Header """"""""""""""""""""""""""""""""""""""""""""""""""""""""""
        header = CTkFrame(self, fg_color=PANEL, corner_radius=8)
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 8))
        header.columnconfigure(1, weight=1)
        CTkLabel(header, text="STEAM GAME ORGANIZER", fg_color=PANEL, text_color=ACCENT_HI,
                 font=("TkDefaultFont", 16, "bold")).grid(row=0, column=0, padx=16, pady=(10, 2), sticky="w")
        CTkLabel(header, text="Scan Library", fg_color=PANEL, text_color=TEXT,
                 font=("TkDefaultFont", 22, "bold")).grid(row=1, column=0, padx=16, pady=(0, 4), sticky="w")
        CTkLabel(header, text="Scan archives, match them to Steam, and prepare them for organization.",
                 fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 16)).grid(row=2, column=0, padx=16, pady=(0, 10), sticky="w")

        # "" Configuration panel """""""""""""""""""""""""""""""""""""""""""""
        cfg = panel(self)
        cfg.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 8))
        cfg.columnconfigure(1, weight=1)

        # Library folder
        CTkLabel(cfg, text="GAMES DIRECTORY", fg_color=PANEL, text_color=MUTED,
                 font=("TkDefaultFont", 16, "bold")).grid(row=0, column=0, padx=14, pady=(10, 2), sticky="w")
        self.lib_label = CTkLabel(cfg, text="Not set", fg_color=PANEL, text_color=TEXT,
                                  font=("TkDefaultFont", 16))
        self.lib_label.grid(row=1, column=0, columnspan=3, padx=14, pady=(0, 4), sticky="w")
        CTkButton(cfg, text="Change Folder", command=self._on_change_folder,
                  fg_color=PANEL2, hover_color=PANEL3, text_color=TEXT,
                  font=("TkDefaultFont", 16), height=40).grid(row=1, column=2, padx=(8, 14), pady=(0, 4), sticky="e")

        # Scan mode + buttons
        mode_row = CTkFrame(cfg, fg_color=PANEL)
        mode_row.grid(row=2, column=0, columnspan=3, sticky="ew", padx=14, pady=(4, 10))
        mode_row.columnconfigure(1, weight=1)
        CTkLabel(mode_row, text="SCAN MODE", fg_color=PANEL, text_color=MUTED,
                 font=("TkDefaultFont", 16, "bold")).grid(row=0, column=0, sticky="w")
        self.mode_combo = ctk.CTkOptionMenu(mode_row, variable=self.mode_var,
                                            values=["New Only", "All Archives"],
                                            fg_color=PANEL2, button_color=PANEL3,
                                            button_hover_color=ACCENT_HOVER,
                                            text_color=TEXT, font=("TkDefaultFont", 16),
                                            width=140)
        self.mode_combo.grid(row=0, column=1, sticky="w", padx=(8, 0))

        self.scan_btn = CTkButton(mode_row, text="Start Scan", command=self.on_scan,
                                  fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="white",
                                  font=("TkDefaultFont", 16, "bold"), height=34, width=130)
        self.scan_btn.grid(row=0, column=2, padx=(16, 0), sticky="e")

        # Convert Archives + Preview Only + Download Artwork + Unlock ZIP
        opts_row = CTkFrame(cfg, fg_color=PANEL)
        opts_row.grid(row=3, column=0, columnspan=3, sticky="ew", padx=14, pady=(0, 10))
        self.convert_var = ctk.BooleanVar(value=self.config.convert_archives if self.config else False)
        self.convert_var.trace_add("write", self._on_convert_change)
        self.unlock_var = self.convert_var  # single toggle controls both Convert & Unlock ZIP
        self.convert_unlock_cb = CTkCheckBox(opts_row, text="Convert & Unlock ZIP", variable=self.convert_var,
                                             fg_color=PANEL2, text_color=TEXT, hover_color=ACCENT_HOVER,
                                             font=("TkDefaultFont", 16))
        self.convert_unlock_cb.grid(row=0, column=0, sticky="w", padx=(0, 16))
        self.preview_var = ctk.BooleanVar(value=False)
        self.preview_cb = CTkCheckBox(opts_row, text="Preview Only", variable=self.preview_var,
                                      fg_color=PANEL2, text_color=TEXT, hover_color=ACCENT_HOVER,
                                      font=("TkDefaultFont", 16))
        self.preview_cb.grid(row=0, column=1, sticky="w", padx=(0, 16))
        self.art_var = ctk.BooleanVar(value=True)
        self.art_cb = CTkCheckBox(opts_row, text="Download Artwork", variable=self.art_var,
                                  fg_color=PANEL2, text_color=TEXT, hover_color=ACCENT_HOVER,
                                  font=("TkDefaultFont", 16))
        self.art_cb.grid(row=0, column=2, sticky="w")
        # Rename Archives is opt-in (defaults off) so an existing settings file never silently
        # starts renaming files. Its saved state feeds the scan pass: when checked, archives
        # whose names don't match their game folder are renamed as part of the scan step,
        # right after the audit phase reports the mismatches.
        self.rename_var = ctk.BooleanVar(value=self.config.rename_archives if self.config else False)
        self.rename_cb = CTkCheckBox(opts_row, text="Rename Archives", variable=self.rename_var,
                                     fg_color=PANEL2, text_color=TEXT, hover_color=ACCENT_HOVER,
                                     font=("TkDefaultFont", 16))
        self.rename_cb.grid(row=0, column=3, sticky="w", padx=(0, 16))

        # API key (optional, for SteamGridDB artwork)
        api_row = CTkFrame(cfg, fg_color=PANEL)
        api_row.grid(row=4, column=0, columnspan=3, sticky="ew", padx=14, pady=(0, 10))
        api_row.columnconfigure(1, weight=1)
        CTkLabel(api_row, text="STEAMGRIDDB API KEY (OPTIONAL)", fg_color=PANEL, text_color=MUTED,
                 font=("TkDefaultFont", 12, "bold")).grid(row=0, column=0, sticky="w", pady=(4, 2))
        self.api_entry = CTkEntry(api_row, textvariable=self.api_var, fg_color=ENTRY_BG,
                                  text_color=TEXT, border_color=PANEL3,
                                  font=("TkDefaultFont", 16), height=40)
        self.api_entry.grid(row=1, column=0, columnspan=2, sticky="ew", padx=(0, 8), pady=(0, 2))
        self.api_btn = CTkButton(api_row, text="Test", command=self.test_api,
                                 fg_color=PANEL2, hover_color=PANEL3, text_color=TEXT,
                                 font=("TkDefaultFont", 16), height=28, width=70)
        self.api_btn.grid(row=1, column=2, sticky="e", pady=(0, 2))
        self.api_status = CTkLabel(api_row, text="", fg_color=PANEL, text_color=MUTED,
                                   font=("TkDefaultFont", 16))
        self.api_status.grid(row=2, column=0, columnspan=3, sticky="w", pady=(2, 4))

        # "" Phases timeline """""""""""""""""""""""""""""""""""""""""""""""""
        CTkLabel(self, text="SCAN PHASES", fg_color=BG, text_color=MUTED,
                 font=("TkDefaultFont", 16, "bold")).grid(row=2, column=0, sticky="w", padx=16, pady=(0, 2))
        self.timeline = PhaseTimeline(self, SCAN_PHASES)
        self.timeline.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 4))

        # "" Progress bar """"""""""""""""""""""""""""""""""""""""""""""""""""
        prog = CTkFrame(self, fg_color=BG)
        prog.grid(row=4, column=0, sticky="ew", padx=16, pady=(0, 4))
        prog.columnconfigure(0, weight=1)
        self.progress = CTkProgressBar(prog, width=400, height=18)
        self.progress.grid(row=0, column=0, sticky="ew", padx=(0, 8), pady=(6, 2))
        self.progress.set(0)
        self.stage_label = CTkLabel(prog, text="Idle", fg_color=BG, text_color=MUTED,
                                    font=("TkDefaultFont", 16))
        self.stage_label.grid(row=1, column=0, sticky="w", pady=(0, 2))
        self.eta_label = CTkLabel(prog, text="", fg_color=BG, text_color=MUTED,
                                  font=("TkDefaultFont", 16))
        self.eta_label.grid(row=1, column=1, sticky="e", pady=(0, 2))

        # "" Body: activity feed left, stats right """""""""""""""""""""""""""
        body = CTkFrame(self, fg_color=BG)
        body.grid(row=5, column=0, sticky="nsew", padx=16, pady=(0, 4))
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        # Left: Activity feed
        left = CTkFrame(body, fg_color=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)
        hdr = CTkFrame(left, fg_color=PANEL, corner_radius=6)
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        hdr.columnconfigure(0, weight=1)
        CTkLabel(hdr, text="SCAN ACTIVITY", fg_color=PANEL, text_color=ACCENT_HI,
                 font=("TkDefaultFont", 16, "bold")).pack(side="left", padx=10, pady=(6, 2))
        CTkLabel(hdr, text="", fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 16)).pack(side="right", padx=10, pady=(6, 2))
        self.activity = CTkTextbox(left, fg_color=ENTRY_BG, text_color=TEXT,
                                   font=("TkDefaultFont", 16), corner_radius=6, border_width=0)
        self.activity.grid(row=1, column=0, sticky="nsew", padx=0, pady=(0, 0))
        self.activity.configure(state="disabled")

        # Right: Stats panel
        right = CTkFrame(body, fg_color=PANEL, corner_radius=8)
        right.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        right.columnconfigure(0, weight=1)
        CTkLabel(right, text="SCAN STATS", fg_color=PANEL, text_color=ACCENT_HI,
                 font=("TkDefaultFont", 16, "bold")).grid(row=0, column=0, padx=14, pady=(12, 8), sticky="w")
        self.stats_archives = CTkLabel(right, text="Archives found: 0", fg_color=PANEL, text_color=TEXT,
                                       font=("TkDefaultFont", 16, "bold"))
        self.stats_archives.grid(row=1, column=0, padx=14, pady=(0, 2), sticky="w")
        self.stats_matched = CTkLabel(right, text="Steam matched: 0", fg_color=PANEL, text_color=GREEN,
                                      font=("TkDefaultFont", 16))
        self.stats_matched.grid(row=2, column=0, padx=14, pady=(0, 2), sticky="w")
        self.stats_unmatched = CTkLabel(right, text="No match: 0", fg_color=PANEL, text_color=ORANGE,
                                        font=("TkDefaultFont", 16))
        self.stats_unmatched.grid(row=3, column=0, padx=14, pady=(0, 2), sticky="w")
        self.stats_match_rate = CTkLabel(right, text="Match rate: 0%", fg_color=PANEL, text_color=TEXT,
                                         font=("TkDefaultFont", 16, "bold"))
        self.stats_match_rate.grid(row=4, column=0, padx=14, pady=(0, 2), sticky="w")
        self.stats_category_count = CTkLabel(right, text="Categories: 0", fg_color=PANEL, text_color=TEXT,
                                             font=("TkDefaultFont", 16))
        self.stats_category_count.grid(row=5, column=0, padx=14, pady=(0, 2), sticky="w")
        CTkFrame(right, fg_color=PANEL3, height=1).grid(row=6, column=0, sticky="ew", padx=14, pady=(8, 4))
        self.stats_eta = CTkLabel(right, text="Est. time: --", fg_color=PANEL, text_color=MUTED,
                                  font=("TkDefaultFont", 16))
        self.stats_eta.grid(row=7, column=0, padx=14, pady=(0, 2), sticky="w")
        self.stats_elapsed = CTkLabel(right, text="Elapsed: --", fg_color=PANEL, text_color=MUTED,
                                      font=("TkDefaultFont", 16))
        self.stats_elapsed.grid(row=8, column=0, padx=14, pady=(0, 12), sticky="w")

        # "" Unmatched archives (collapsible) """"""""""""""""""""""""""""""""
        self._unmatched_frame = CTkFrame(body, fg_color=PANEL, corner_radius=8)
        self._unmatched_frame.grid(row=1, column=0, columnspan=2, sticky="ew", padx=0, pady=(8, 0))
        self._unmatched_frame.columnconfigure(0, weight=1)
        self._unmatched_frame.grid_remove()  # Hidden until there are unmatched archives
        self._unmatched_header = CTkLabel(self._unmatched_frame, text="ARCHIVES WITHOUT STEAM MATCH",
                                          fg_color=PANEL, text_color=ORANGE,
                                          font=("TkDefaultFont", 16, "bold"))
        self._unmatched_header.grid(row=0, column=0, padx=14, pady=(8, 4), sticky="w")
        self._unmatched_list = CTkTextbox(self._unmatched_frame, fg_color=ENTRY_BG,
                                          text_color=TEXT, font=("TkDefaultFont", 16), corner_radius=6, border_width=0)
        self._unmatched_list.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))
        self._unmatched_list.configure(state="disabled")

        # "" Runtime button row (hidden until scanning starts) """""""""""""""
        self._run_controls = CTkFrame(self, fg_color=BG)
        self._run_controls.grid(row=6, column=0, sticky="ew", padx=16, pady=(0, 4))
        self._run_controls.grid_remove()
        self.cancel_btn = CTkButton(self._run_controls, text="Cancel Scan", command=self.cancel_run,
                                    fg_color=RED, hover_color="#c0392b", text_color="white",
                                    font=("TkDefaultFont", 16, "bold"), height=44, width=150)
        self.cancel_btn.pack(side="left", padx=(0, 8))
        # Continue to Review only appears after verification finishes (on_verification_done).
        self.continue_btn = CTkButton(self._run_controls, text="Continue to Review",
                                      command=self._continue_to_review,
                                      fg_color=ACCENT_HI, hover_color=ACCENT_HOVER, text_color=TEXT,
                                      font=("TkDefaultFont", 16, "bold"), height=44, width=150)
        self.continue_btn.pack(side="left")
        self.continue_btn.pack_forget()

        # "" Status line """""""""""""""""""""""""""""""""""""""""""""""""""""
        self.current = CTkLabel(self, text="Idle — ready to scan", fg_color=BG, text_color=TEXT,
                                font=("TkDefaultFont", 16))
        self.current.grid(row=7, column=0, sticky="ew", padx=16, pady=(0, 8))

    # ------------------------------------------------------------------ behaviour

    def _on_convert_change(self, *_args):
        """Called when the Convert & Unlock ZIP toggle changes — both flags stay in sync.

        convert_var and unlock_var reference the same BooleanVar, so flipping this one
        toggle sets both the archive-conversion and ZIP-unlock flags together.
        """
        if self.controller:
            try:
                self.controller.services.archive.convert_archives = bool(self.convert_var.get())
            except AttributeError:
                pass

    def _on_change_folder(self):
        """Open a folder picker for the library directory."""
        from tkinter import filedialog
        folder = filedialog.askdirectory(title="Select Game Library Folder")
        if folder:
            self.library_root = Path(folder)
            self.lib_label.configure(text=str(folder))
            if self.controller:
                try:
                    self.controller.set_library(Path(folder))
                except AttributeError:
                    pass

    def begin_scan(self, quick=False):
        """Prepare the UI for a new scan run."""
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
        self._start_time = None
        self._eta_seconds = None
        # Reset verification tracking
        self._matched_count = 0
        self._total_count = 0
        self._unmatched_archives = []
        self._verification_complete = False

        # Reset UI
        self.progress.set(0)
        self.stage_label.configure(text="Starting…", text_color=MUTED)
        self.eta_label.configure(text="")
        self.stats_archives.configure(text="Archives found: 0")
        self.stats_matched.configure(text="Steam matched: 0")
        self.stats_unmatched.configure(text="No match: 0")
        self.stats_match_rate.configure(text="Match rate: 0%")
        self.stats_category_count.configure(text="Categories: 0")
        self.stats_eta.configure(text="Est. time: --")
        self.stats_elapsed.configure(text="Elapsed: --")
        self.current.configure(text="Initializing scan…")
        self.activity.configure(state="normal")
        self.activity.delete("1.0", "end")
        self.activity.configure(state="disabled")
        self.timeline.reset()
        self._unmatched_list.configure(state="normal")
        self._unmatched_list.delete("1.0", "end")
        self._unmatched_list.configure(state="disabled")
        self._unmatched_frame.grid_remove()

        # Show run controls with Cancel visible during scan; Continue appears only after verification
        self._run_controls.grid()
        self.cancel_btn.pack(side="left")
        self.continue_btn.pack_forget()
        self.scanning = True
        self.scan_btn.configure(state="disabled")

    def set_library(self, path):
        self.library_root = Path(path)
        self.lib_label.configure(text=str(path))

    def load_api(self, key):
        self.api_key = key

    def test_api(self):
        """Validate the SteamGridDB API key on a worker thread."""
        key = self.api_var.get().strip()
        if not key:
            self.api_status.configure(text="Please enter an API key", text_color=ORANGE)
            return

        def _worker():
            ok = False
            try:
                req = Request("https://www.steamgriddb.com/api/v2/auth/me", headers={"Authorization": f"Bearer {key}"})
                with urlopen(req, timeout=12) as response:
                    response.read()
                    ok = 200 <= getattr(response, "status", 200) < 300
            except Exception:
                ok = False

            def _post():
                try:
                    self.api_status.configure(text="API key: successful" if ok else "API key: invalid",
                                              text_color=GREEN if ok else ORANGE)
                except Exception:
                    pass

            try:
                self.after(0, _post)
            except RuntimeError:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def cancel_run(self):
        if not self.scanning:
            return
        self.cancelled = True
        if self._stop_event:
            self._stop_event.set()
        self.current.configure(text="Cancel requested — stopping safely…", text_color=ORANGE)

    def _continue_to_review(self):
        """User pressed Continue to Review after scan + verification completes."""
        if self.on_continue is not None:
            self.on_continue()

    def verification_done(self, archives):
        """Called when Steam verification finishes for all archives.

        Auto-advances to Review via on_verification_done so the user never lands on Review
        with unmatched archives because they clicked Continue before Steam matching finished.
        """
        self._verification_complete = True
        archives = list(archives or [])
        total = len(archives)
        matched = sum(1 for a in archives if getattr(a.steam, "found", False))

        # Rebuild the unmatched list from the full archive list
        self._unmatched_archives = []
        for a in archives:
            if not getattr(a.steam, "found", False):
                name = getattr(a, "display_name", None) or str(a.path.name)
                appid = getattr(a.steam, "appid", None) if getattr(a.steam, None) else None
                self._unmatched_archives.append((name, appid))

        # Update stats with final numbers. Wrap the widget updates so a single bad
        # widget update (e.g. a Tk option passed as None) can't fail verification
        # completion and leave the user stuck on Scan — scan_done already calls
        # show("review") as a safety net if verification_done raises.
        try:
            self.stats_archives.configure(text=f"Archives found: {total}")
            self.stats_matched.configure(text=f"Steam matched: {matched}")
            self.stats_unmatched.configure(text=f"No match: {total - matched}")
            if total > 0:
                rate = int((matched / total) * 100)
                self.stats_match_rate.configure(text=f"Match rate: {rate}%")

            # Show unmatched list if there are any
            if self._unmatched_archives:
                self._unmatched_list.configure(state="normal")
                self._unmatched_list.delete("1.0", "end")
                for name, appid in self._unmatched_archives:
                    label = f"{name}"
                    if appid:
                        label += f"  (AppID: {appid})"
                    self._unmatched_list.insert("end", label + "\n")
                self._unmatched_list.configure(state="disabled")
                self._unmatched_frame.grid()

            # Update category count
            categories = set()
            for a in archives:
                cat = getattr(a.decision, "category", None) or getattr(a, "category", None)
                if cat:
                    categories.add(cat)
            self.stats_category_count.configure(text=f"Categories: {len(categories)}")
        except Exception as exc:
            self.logger.warning("UI", f"verification_done stats update failed: {type(exc).__name__} {str(exc)[:200]}")

        # Auto-advance to Review
        try:
            self.current.configure(text=f"Verification complete — {total} archive(s)", text_color=GREEN)
        except Exception:
            pass
        try:
            self._feed(f"Verification complete — {matched} of {total} matched on Steam", tag="good")
        except Exception:
            pass
        try:
            self.progress.set(1.0)
        except tk.TclError:
            pass

        if self.on_verification_done is not None:
            try:
                self.on_verification_done()
            except Exception as exc:
                self.logger.warning("UI", f"verification_done callback failed: {type(exc).__name__} {str(exc)[:200]}")
                self.scanning = False
                self.scan_btn.configure(state="normal")
        elif self.on_continue is not None:
            # Fallback: show the Continue button so the user can advance manually
            self._run_controls.grid()
            self.continue_btn.pack(side="left", padx=(10, 0))
            self.cancel_btn.pack_forget()

        self.scanning = False
        self.scan_btn.configure(state="normal")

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
            self._feed(message, tag="info")

    def _feed(self, text, tag=None):
        """Add a line to the activity feed, optionally color-coded by tag."""
        self.activity.configure(state="normal")
        # tag may be None when called without a tag — passing None as a Tkinter tag name raises
        # TclError: attribute name must be string, not 'NoneType', which killed the UI pump and
        # left the scan stuck without advancing to Review. Always omit the tag argument when None.
        if text is None:
            text = ""
        try:
            if tag:
                self.activity.insert("end", str(text) + "\n", tag)
            else:
                self.activity.insert("end", str(text) + "\n")
        except tk.TclError:
            pass
        if tag == "good":
            self.activity.tag_config("good", foreground=GREEN)
        elif tag == "warn":
            self.activity.tag_config("warn", foreground=ORANGE)
        elif tag == "error":
            self.activity.tag_config("error", foreground=RED)
        self.activity.see("end")
        self.activity.configure(state="disabled")

    # ------------------------------------------------------------------ live telemetry from the run

    def progress_update(self, *event):
        """Discovery progress: seven positional values (candidates, index, total,
        total_size, supported, skipped, path)."""
        if not event:
            return
        candidates, index, total, total_size, supported, skipped, path = event[:7]
        name = str(Path(path).name) if path else ""
        msg = f"Discovered {index} of {total}  •  {supported} supported  •  {skipped} skipped"
        if name:
            msg += f"  •  {name}"
        self._feed(msg, tag="info")
        # tag="info" prevents None being passed as a Tkinter tag name (see _feed comment)
        self.current.configure(text=f"Discovering: {name}" if name else "Discovering…")
        try:
            self.progress.set((index / total) if total else 0)
        except tk.TclError:
            pass
        # Update stats
        self.stats_archives.configure(text=f"Archives found: {total}")
        self.current_index = index

    def repair_update(self, event):
        """Conversion-repair progress."""
        stage = event.get("stage", "")
        message = event.get("message", "")
        index = event.get("index", 0)
        total = event.get("total", 0)
        file = event.get("file", "")
        game = event.get("game", "")
        if message:
            prefix = f"[{index} of {total}] " if total else ""
            self._feed(f"Repair {stage}: {prefix}{message}", tag="warn")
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
        """Artwork download progress."""
        name = getattr(archive, "display_name", None) or str(archive.path.name)
        if isinstance(asset_event, dict):
            asset = asset_event.get("asset", "")
            state = asset_event.get("state", "")
            detail = asset_event.get("detail", "")
            appid = asset_event.get("appid", "")
            if state == "start":
                self._feed(f"Artwork [{index} of {total}] {name}  {appid}: downloading cover art")
            elif state == "cached":
                self._feed(f"Artwork [{index} of {total}] {name}  {appid}: cached {asset} ({detail})", tag="info")
            elif state == "downloaded":
                self._feed(f"Artwork [{index} of {total}] {name}  {appid}: downloaded {asset} ({detail})", tag="good")
            elif state == "failed":
                self._feed(f"Artwork [{index} of {total}] {name}  {appid}: failed {asset} ({detail})", tag="warn")
            else:
                self._feed(f"Artwork [{index} of {total}] {name}  {appid}: {state} {asset} ({detail})", tag="info")
        else:
            self._feed(f"Artwork [{index} of {total}] {name}: {asset_event}", tag="info")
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
            parts = [f"Verified [{index} of {total}] {name}  {steam.name} (AppID {steam.appid})"]
            if steam.confidence:
                parts.append(f"conf={steam.confidence}")
            if steam.score:
                parts.append(f"score={int(steam.score * 100)}%")
            if steam.source:
                parts.append(f"src={steam.source}")
            if steam.reason:
                parts.append(f"why={steam.reason}")
            self._feed("  ".join(parts), tag="good")
            self._matched_count += 1
        else:
            self._feed(f"Verified [{index} of {total}] {name}  no Steam match", tag="warn")
            appid = getattr(steam, "appid", None) if steam else None
            self._unmatched_archives.append((name, appid))
        self._total_count = index
        self.current.configure(text=f"Verifying: {name}")
        try:
            if total:
                self.progress.set(index / total)
        except tk.TclError:
            pass
        # Update stats
        self.stats_matched.configure(text=f"Steam matched: {self._matched_count}")
        self.stats_unmatched.configure(text=f"No match: {self._total_count - self._matched_count}")
        if self._total_count > 0:
            rate = int((self._matched_count / self._total_count) * 100)
            self.stats_match_rate.configure(text=f"Match rate: {rate}%")

    def finish_artwork_scan(self, archives):
        """Called when a quick artwork scan finishes."""
        self.timeline.done("artwork")
        count = len(archives or [])
        self._feed(f"Artwork scan complete — {count} archive(s) processed", tag="info")
        self.current.configure(text=f"Artwork scan complete — {count} archive(s)")
        try:
            self.progress.set(1.0)
        except tk.TclError:
            pass

    def set_elapsed(self, text):
        """Display elapsed time."""
        self.stats_elapsed.configure(text=f"Elapsed: {text}")

    def set_result(self, result):
        """Keep the last scan result so MainWindow can hand it to Review/Done after verification.

        Steam verification already completed synchronously inside controller.scan()'s work function,
        so the final matched/unmatched counts are known here. verification_update() already updated
        them live as each archive was checked; set_result() previously overwrote them with
        "verifying…" placeholders, wiping out the live numbers the user just saw.
        """
        self.scan_result = result
        archives = list(getattr(result, "archives", []) or [])
        total = len(archives)
        matched = sum(1 for a in archives if getattr(a.steam, "found", False))
        self._feed(f"Scan complete — {total} archive(s) found.", tag="good")
        self.current.configure(text=f"Scan complete — {total} archive(s) found.", text_color=GREEN)
        try:
            self.progress.set(1.0)
        except tk.TclError:
            pass

        # Update stats with final numbers (verification already completed inside the scan job).
        self.stats_archives.configure(text=f"Archives found: {total}")
        self.stats_matched.configure(text=f"Steam matched: {matched}")
        self.stats_unmatched.configure(text=f"No match: {total - matched}")
        if total > 0:
            rate = int((matched / total) * 100)
            self.stats_match_rate.configure(text=f"Match rate: {rate}%")

        # Count categories
        categories = set()
        for a in archives:
            cat = getattr(a.decision, "category", None) or getattr(a, "category", None)
            if cat:
                categories.add(cat)
        self.stats_category_count.configure(text=f"Categories: {len(categories)}")

        self.scanning = False
        self.scan_btn.configure(state="normal")




