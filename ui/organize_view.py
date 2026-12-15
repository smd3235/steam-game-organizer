"""The organize screen: takes accepted archives, converts ZIP/RAR to 7z, moves them into category folders,
writes artwork and catalog pages, and shows a live per-file progress bar with per-stage timing.

OrganizeView displays the batch organization run with a per-file timeline (Move/Extract/Compress/Verify),
a progress bar split across stages, and a live activity feed. It owns the on_done callback that MainWindow
wires to show the Done screen once organization completes.
"""

from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
import time
import ctypes
from pathlib import Path
from .custom_theme import CTkFrame, CTkLabel, CTkTextbox, CTkButton, CTkCheckBox, panel, pill
from .phase_timeline import PhaseTimeline
from .theme import ACCENT_HI, ACCENT_HOVER, BG, BORDER, CYAN, DANGER, DANGER_HOVER, DANGER_TEXT, ENTRY_BG, GREEN, MUTED, ORANGE, PANEL, PANEL2, RED, TEXT, human_size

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

# 2026-11-24: rebuilt OrganizeView so it is actually usable. Added a Start Organize button that kicks off
# the run through the controller, a plan list showing accepted archives, and wired the live work panel to
# render per-file progress. The run_ended() hook MainWindow calls on finish/fail/cancel resets the live panel.


class OrganizeView(ctk.CTkFrame):
    def __init__(self, parent, controller, state, on_done, on_cancel=None, on_start=None):
        super().__init__(parent, fg_color=BG)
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
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        CTkLabel(self, text="ORGANIZE", fg_color=PANEL, text_color=ACCENT_HI, font=("TkDefaultFont", 11, "bold")).grid(row=0, column=0, sticky="w")
        CTkLabel(self, text="Organize accepted games", fg_color=BG, text_color=TEXT, font=("TkDefaultFont", 26, "bold")).grid(row=1, column=0, sticky="nw")

        # Toolbar: plan summary, start/cancel buttons, preview toggle.
        toolbar = CTkFrame(self, fg_color=PANEL, corner_radius=8)
        toolbar.grid(row=2, column=0, sticky="ew", pady=(12, 8))
        toolbar.columnconfigure(1, weight=1)

        self.plan_label = CTkLabel(toolbar, text="No accepted games yet. Review games on the Review page, then return here.", fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 11), anchor="w")
        self.plan_label.grid(row=0, column=0, sticky="w", padx=14, pady=(10, 4))

        btn_row = CTkFrame(toolbar, fg_color=PANEL)
        btn_row.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 10))
        btn_row.columnconfigure(0, weight=1)

        self.start_btn = CTkButton(btn_row, text="Start Organize", command=self.start_organize, fg_color=ACCENT_HI, text_color="white",
            font=("TkDefaultFont", 11, "bold"), hover_color=ACCENT_HOVER, height=38, width=150, cursor="hand2")
        self.start_btn.pack(side="left", padx=(0, 12))

        self.cancel_btn = CTkButton(btn_row, text="Stop Run", command=self.cancel_run, fg_color=DANGER, text_color=DANGER_TEXT,
            font=("TkDefaultFont", 11, "bold"), hover_color=DANGER_HOVER, height=38, width=140, cursor="hand2", state="disabled")
        self.cancel_btn.pack(side="left", padx=(0, 12))

        self.preview_var = ctk.BooleanVar(value=self.preview_only)
        self.preview_cb = CTkCheckBox(btn_row, text="Preview Only (no files moved)", variable=self.preview_var, command=self._toggle_preview,
            fg_color=PANEL2, text_color=TEXT, hover_color=ACCENT_HOVER, font=("TkDefaultFont", 11))
        self.preview_cb.pack(side="right")

        # Plan: list of accepted archives ready to organize.
        self.card = panel(self)
        self.card.grid(row=3, column=0, sticky="nsew", pady=(0, 0))
        self.card.rowconfigure(1, weight=1)
        self.card.columnconfigure(0, weight=1)

        CTkLabel(self.card, text="PLAN", fg_color=PANEL, text_color=ACCENT_HI, font=("TkDefaultFont", 11, "bold")).grid(row=0, column=0, sticky="w", padx=18, pady=(14, 6))
        self.list = CTkTextbox(self.card, fg_color=ENTRY_BG, text_color=TEXT, font=("TkDefaultFont", 11), corner_radius=6, border_width=0, width=1, height=11)
        self.list.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 10))
        self.list.configure(state="disabled")

        # Live per-file panel: stage timeline, progress bar, running totals, timestamped feed, stop button.
        # Organized into three visual zones: HEADER (stage + file), BODY (bar + timeline + feed), FOOTER (metrics + space).
        self.work = CTkFrame(self.card, fg_color=PANEL2, border_color=BORDER, border_width=1)
        self.work.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 14))
        # work expands to fill card width (sticky="ew"), but without columnconfigure/rowconfigure its
        # children (header_frame, timeline, feed_frame) stay at natural width, leaving empty space on
        # the right side of the bordered panel. Weight column 0 and row 2 so header/timeline/feed
        # expand to fill work's full width at every window size.
        self.work.columnconfigure(0, weight=1)
        self.work.rowconfigure(2, weight=1)
        self.work.grid_remove()

        # ── HEADER ── Stage pill + file name + game name
        header_frame = CTkFrame(self.work, fg_color=PANEL2)
        header_frame.grid(row=0, column=0, sticky="ew", padx=(12, 0), pady=(10, 0))
        header_frame.columnconfigure(1, weight=1)
        self.stage_pill = pill(header_frame, "WORKING", "muted")
        self.stage_pill.grid(row=0, column=0, padx=(0, 10), pady=0, sticky="w")
        self.file_label = CTkLabel(header_frame, text="", fg_color=PANEL2, text_color=TEXT, font=("TkDefaultFont", 12, "bold"), anchor="w")
        self.file_label.grid(row=0, column=1, sticky="ew")

        # Per-file stage timeline and live feed
        self.timeline = PhaseTimeline(self.work, STAGE_PHASES)
        self.timeline.grid(row=1, column=0, sticky="ew", padx=12, pady=(10, 0))
        self.timeline.columnconfigure(0, weight=1)
        feed_frame = CTkFrame(self.work, fg_color=PANEL2)
        feed_frame.grid(row=2, column=0, sticky="nsew", padx=12, pady=(6, 10))
        feed_frame.rowconfigure(0, weight=1)
        feed_frame.columnconfigure(0, weight=1)
        self.feed = CTkTextbox(feed_frame, fg_color=ENTRY_BG, text_color=TEXT, font=("TkDefaultFont", 11), corner_radius=6, border_width=0, height=105)
        self.feed.grid(row=0, column=0, sticky="nsew")
        self.feed.configure(state="disabled")
        self.feed.clear = self._clear_feed

        # Footer: live metrics (stage progress) and pressure (level + current entry + RAM/swap).
        footer = CTkFrame(self.work, fg_color=PANEL2)
        footer.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 10))
        footer.columnconfigure(0, weight=1)
        footer.columnconfigure(1, weight=1)
        self.pressure = CTkLabel(footer, text="", fg_color=PANEL2, text_color=MUTED, font=("TkDefaultFont", 10), anchor="w")
        self.pressure.grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.metrics = CTkLabel(footer, text="", fg_color=PANEL2, text_color=TEXT, font=("TkDefaultFont", 10, "bold"), anchor="e")
        self.metrics.grid(row=0, column=1, sticky="e")

    def _clear_feed(self):
        self.feed.configure(state="normal")
        self.feed.delete("1.0", "end")
        self.feed.configure(state="disabled")

    def _feed(self, text):
        self.feed.configure(state="normal")
        self.feed.insert("end", text + "\n")
        self.feed.see("end")
        self.feed.configure(state="disabled")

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
                for k, v in self.timeline.states.items():
                    if v == "active":
                        self.timeline.done(k)
            self.timeline.start(key)
        if stage == "converted":
            if key and key in self.timeline.states:
                self.timeline.done(key)
        if stage == "failed":
            # The stage that died is marked failed; earlier stages are done, later ones pending.
            # Find the currently active phase and fail it.
            for k, v in self.timeline.states.items():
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
            self.stage_pill.configure(text=stage_label.upper())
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
            self.pressure.configure(text=" • ".join(parts))
        # Live metrics: stage progress percent.
        tool_percent = event.get("tool_percent")
        if tool_percent is not None:
            self.metrics.configure(text=f"{tool_percent}%")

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
        self.preview_var.set(self.preview_only)

    def _toggle_preview(self):
        self.preview_only = self.preview_var.get()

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
        self.list.configure(state="normal")
        self.list.delete("1.0", "end")
        if lines:
            self.list.insert("end", "\n".join(lines))
        else:
            self.list.insert("end", "No accepted games yet. Review games on the Review page, then return here.")
        self.list.configure(state="disabled")
        self.plan_label.configure(text=f"{len(accepted)} game(s) accepted and ready to organize" if accepted else "No accepted games yet — review games first.")
        self.start_btn.configure(state="normal" if accepted else "disabled")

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
            from tkinter import messagebox
            messagebox.showinfo("Library folder required", "Choose a valid Games library folder before organizing.", parent=self.winfo_toplevel())
            return
        if self.on_start is not None:
            self.on_start("Organizing…")
        self.started_at = time.monotonic()
        self.work.grid()
        self.start_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.timeline.reset()
        self._clear_feed()
        self.file_label.configure(text="")
        self.stage_pill.configure(text="WORKING")

        def done(result_archives):
            self._organize_done(result_archives)

        def on_progress(event):
            try:
                self.after(0, lambda: self.progress_update(event))
            except tk.TclError:
                pass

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
        self.cancel_btn.configure(state="disabled", text="Stopping…")

    def show_cancel_requested(self, message):
        # The footer is outside the active view, so mirror cancellation in the live organize panel.
        self.stage_pill.configure(text="STOPPING")
        self._feed(message)

    def _organize_done(self, archives):
        """Called by the controller when the organize run completes."""
        self.ctx = None
        self.started_at = 0.0
        self.start_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled", text="Stop Run")
        self.work.grid_remove()
        if self.on_done is not None:
            self.on_done(archives or [])

    def run_ended(self):
        """Called by MainWindow when an organize run ends (completed, failed, or cancelled).

        Resets the live per-file panel so the next run starts clean instead of inheriting
        the previous run's stage timeline and totals.
        """
        self._reset_live_state()
        try:
            self.work.grid_remove()
        except Exception:
            pass
        self.start_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled", text="Stop Run")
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
