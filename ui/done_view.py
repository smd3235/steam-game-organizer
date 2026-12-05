"""The done screen: final run summary with per-archive conversion results, artwork links, and action buttons.

DoneView shows the outcome of an organize run: which archives were converted, skipped, failed, or
not needed, with per-file byte savings and folder links. It also offers Undo (roll back the whole
run), Open Library, and Scan Again actions.
"""

from __future__ import annotations

import customtkinter as ctk
import shutil
from .custom_theme import CTkLabel, CTkButton, CTkTextbox, panel
from .theme import ACCENT_HI, ACCENT_HOVER, BG, CYAN, DANGER, DANGER_HOVER, DANGER_TEXT, GREEN, MUTED, ORANGE, PANEL, PANEL2, PANEL3, RED, TEXT, human_size

# Outcome styling for the run report. Failures are the loudest thing on the screen on purpose: they are the
# only rows the user has to act on, so they must never be scrolled past unnoticed.
CONVERSION_BADGE = {
    "converted": ("converted to 7Z", GREEN),
    "rebuilt": ("rebuilt as 7Z", CYAN),
    "skipped": ("left as-is", ORANGE),
    "failed": ("FAILED", RED),
    "not_needed": ("already correct", MUTED),
    "archived": ("filed under Archive/", MUTED),
    "pending": ("", MUTED),
}


def badge_for(status):
    """Label for a conversion status. The named sections carry their own wording in their headings, but the
    catch-all NO CONVERSION RESULT section has to describe whatever status it finds, so it reads the label
    from here instead of inventing one. Unknown statuses fall back to the raw status text."""
    return CONVERSION_BADGE.get(status, CONVERSION_BADGE["pending"])


def _saved_bytes(note):
    """Bytes actually reclaimed by one conversion.

    Only meaningful once both sizes are known. A rebuild of an existing .7z has no saving, and a failed or
    skipped conversion saved nothing, so reporting a number there would be inventing one.
    """
    before = int(getattr(note, "source_size", 0) or 0)
    after = int(getattr(note, "final_size", 0) or 0)
    return before - after if before > after > 0 else 0


def _saved_label(note):
    """Human-readable size delta for one conversion.

    Positive deltas show as 'saved', negative ones as 'expanded by' (an archive that
    grew is worth flagging rather than hiding), and a zero or no-data conversion
    yields nothing — inventing a number there would be worse than silence.
    """
    saved = _saved_bytes(note)
    before = int(getattr(note, "source_size", 0) or 0)
    after = int(getattr(note, "final_size", 0) or 0)
    if saved > 0:
        share = f" ({saved / before:.0%})" if before else ""
        return f"saved {human_size(saved)}{share}"
    if before and after and after > before:
        share = f" ({abs(after - before) / before:.0%})"
        return f"expanded by {human_size(after - before)}{share}"
    return ""


# 2026-11-24: rebuilt DoneView so it actually shows the run outcome. The old screen held only a single
# summary label ("X artwork copied") and _paint_facts referenced a self.facts dict that was never built,
# so the Done screen was effectively blank. This version renders a facts rail (undo count, library,
# free space) plus a per-archive results list with conversion badges, and wires Undo / Open Library /
# Scan Again.


class DoneView(ctk.CTkFrame):
    def __init__(self, parent, on_scan, on_undo=None, on_open_library=None, state=None, rollback=None, config=None, on_review=None):
        super().__init__(parent, fg_color=BG)
        self.on_scan = on_scan
        self.on_undo = on_undo
        self.on_open_library = on_open_library
        self.on_review = on_review
        self.state = state
        # The rollback service and the library path are asked for directly rather than read off the state
        # snapshot, which never carried them. They used to be pulled out of it with getattr(snap,'config') and
        # getattr(snap,'rollback_pending') - two names AppState has never had, so both silently read None and the
        # screen reported "nothing to undo" and an em dash for the library on every run, including a run with a
        # full journal waiting to be rolled back. That is the one fact on this screen a user comes to check.
        # The whole config is held rather than the one path, because a Path is an immutable snapshot: MainWindow
        # rebinds config.library_root when the Games directory changes and pushes the new value into the scan
        # screen, and a value taken here at construction could never follow it - this screen would name the
        # previous directory and report the previous volume's free space for the rest of the session.
        self.rollback = rollback
        self.config = config
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        CTkLabel(self, text="DONE", fg_color=PANEL, text_color=GREEN, font=("TkDefaultFont", 16, "bold")).grid(row=0, column=0, sticky="w")
        CTkLabel(self, text="Run complete", fg_color=BG, text_color=TEXT, font=("TkDefaultFont", 26, "bold")).grid(row=1, column=0, sticky="nw")
        self.summary = CTkLabel(self, text="", fg_color=BG, text_color=TEXT, font=("TkDefaultFont", 16), anchor="w")
        self.summary.grid(row=2, column=0, sticky="w", padx=14, pady=(10, 0))

        # Facts rail: undo count, library root, free space.
        facts = panel(self)
        facts.grid(row=3, column=0, sticky="ew", padx=14, pady=(8, 4))
        facts.columnconfigure(1, weight=1)
        facts.columnconfigure(3, weight=1)
        facts.columnconfigure(5, weight=1)
        self.facts = {}
        for col, (key, label_text) in enumerate([
            ("undo", "Moves to undo:"),
            ("where", "Library:"),
            ("free", "Free space:"),
        ]):
            ct = col * 2
            CTkLabel(facts, text=label_text.upper(), fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 16, "bold")).grid(row=0, column=ct, sticky="w", padx=(14, 6))
            val = CTkLabel(facts, text="—", fg_color=PANEL, text_color=TEXT, font=("TkDefaultFont", 16), anchor="w")
            val.grid(row=0, column=ct + 1, sticky="w", padx=(0, 14))
            self.facts[key] = val

        # Results list: one row per archive with its conversion badge.
        self.result_list = CTkTextbox(self, fg_color=PANEL, text_color=TEXT, font=("TkDefaultFont", 16), corner_radius=6, border_width=0, height=300)
        self.result_list.grid(row=4, column=0, sticky="nsew", padx=14, pady=(0, 8))
        self.result_list.configure(state="disabled")

        # Action bar.
        actions = panel(self)
        actions.grid(row=5, column=0, sticky="ew", padx=14, pady=(0, 14))
        actions.columnconfigure(0, weight=1)

        self.undo_btn = CTkButton(actions, text="Undo Organization", command=self._undo, fg_color=DANGER, text_color=DANGER_TEXT,
            font=("TkDefaultFont", 16, "bold"), hover_color=DANGER_HOVER, height=32, width=120, state="disabled", cursor="hand2")
        self.undo_btn.pack(side="left", padx=(0, 8))

        CTkButton(actions, text="Open Library", command=self._open_library, fg_color=PANEL2, text_color=TEXT,
            font=("TkDefaultFont", 16), hover_color=PANEL3, height=32, width=100, cursor="hand2").pack(side="left", padx=(0, 8))

        if self.on_review:
            CTkButton(actions, text="Review Again", command=self.on_review, fg_color=ACCENT_HI, text_color=TEXT,
                font=("TkDefaultFont", 16), hover_color=ACCENT_HOVER, height=32, width=100, cursor="hand2").pack(side="left", padx=(0, 8))

        CTkButton(actions, text="Scan Again", command=self.on_scan, fg_color=ACCENT_HI, text_color=TEXT,
            font=("TkDefaultFont", 16), hover_color=ACCENT_HOVER, height=32, width=100, cursor="hand2").pack(side="left", padx=(0, 8))

        CTkButton(actions, text="View Organized Games", command=self._view_organized, fg_color=ACCENT_HI, text_color=TEXT,
            font=("TkDefaultFont", 16), hover_color=ACCENT_HOVER, height=32, width=140, cursor="hand2").pack(side="left", padx=(0, 8))

    def show(self, games):
        """Render the done summary: per-archive conversion results with badges, plus the facts rail."""
        self._paint_facts()
        games = list(games or [])
        total = len(games)
        converted = sum(1 for g in games if getattr(getattr(g, "conversion", None), "status", "") == "converted")
        rebuilt = sum(1 for g in games if getattr(getattr(g, "conversion", None), "status", "") == "rebuilt")
        skipped = sum(1 for g in games if getattr(getattr(g, "conversion", None), "status", "") == "skipped")
        failed = sum(1 for g in games if getattr(getattr(g, "conversion", None), "status", "") == "failed")
        not_needed = sum(1 for g in games if getattr(getattr(g, "conversion", None), "status", "") == "not_needed")
        artwork_count = 0
        for game in games:
            artwork = getattr(game, "artwork", None)
            if artwork is not None:
                artwork_count += len(artwork.files())

        lines = [
            f"Run complete — {total} game(s) organized: {converted} converted, {rebuilt} rebuilt, {skipped} skipped, {not_needed} already correct",
            f"{failed} failed, {artwork_count} artwork file(s) copied.",
            "",
        ]
        self.summary.configure(text=lines[0] + " " + lines[1])
        for game in games:
            note = getattr(game, "conversion", None)
            status = getattr(note, "status", "pending") if note else "pending"
            label, color = badge_for(status)
            name = getattr(game, "display_name", None) or str(game.path.name)
            saved = _saved_label(note) if note else ""
            line = f"{name}  •  {label}" + (f"  —  {saved}" if saved else "")
            lines.append(line)
        self.result_list.configure(state="normal")
        self.result_list.delete("1.0", "end")
        self.result_list.insert("end", "\n".join(lines))
        self.result_list.configure(state="disabled")

    def _paint_facts(self, durations=None, copies=None, notes=None):
        """Paint the RUN FACTS rail from the run's real outputs, never from a stale state snapshot."""
        pending = 0
        rollback = getattr(self, "rollback", None)
        if rollback is not None and getattr(rollback, "pending_count", None) is not None:
            try:
                pending = int(rollback.pending_count())
            except Exception:
                pending = 0
        self.facts["undo"].configure(text=f"{pending} move(s)")
        self.undo_btn.configure(state="normal" if pending > 0 else "disabled")
        config = getattr(self, "config", None)
        library_root = getattr(config, "library_root", None) if config is not None else None
        if library_root is not None:
            self.facts["where"].configure(text=str(library_root))
            try:
                self.facts["free"].configure(text=human_size(shutil.disk_usage(str(library_root)).free))
            except Exception:
                self.facts["free"].configure(text="—")
        else:
            self.facts["where"].configure(text="—")
            self.facts["free"].configure(text="—")

    def _undo(self):
        if self.on_undo is not None:
            self.on_undo()

    def _open_library(self):
        if self.on_open_library is not None:
            self.on_open_library()

    def _view_organized(self):
        """Open the organized games folder, grouped by category."""
        config = getattr(self, "config", None)
        library_root = getattr(config, "library_root", None) if config is not None else None
        if library_root is not None:
            from utils.desktop import open_folder
            open_folder(library_root)




