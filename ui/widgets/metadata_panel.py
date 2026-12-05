"""The metadata panel on the Review screen — shows Steam match details (title, AppID,
release date, confidence, score, suggested category) and artwork-related metadata (genres,
tags, source, publisher, archive path/size) beneath the game card."""

from __future__ import annotations

import customtkinter as ctk
import tkinter as tk
from ui.theme import ACCENT_HI, ACCENT_HOVER, MUTED, PANEL, PANEL2, TEXT, human_size, pill
from ui.custom_theme import CTkFrame, CTkLabel, CTkButton


class MetadataPanel(ctk.CTkFrame):
    def __init__(self, parent, on_alt_select=None):
        super().__init__(parent, fg_color=PANEL)
        self.cells = []
        self._wrap_labels = []
        self.on_alt_select = on_alt_select

    def _update_wraplength(self, event=None):
        """Adjust wraplength on full-width labels so text uses the available panel width
        instead of being clamped to a fixed 760px column."""
        try:
            avail = max(200, event.width - 130)
        except AttributeError:
            avail = 1200
        for lbl in self._wrap_labels:
            try:
                lbl.configure(wraplength=avail)
            except tk.TclError:
                pass

    def show(self, a, copies=None):
        for w in self.winfo_children():
            w.destroy()
        s = a.steam
        CTkLabel(self, text="STEAM DETAILS", fg_color=PANEL, text_color=ACCENT_HI, font=("TkDefaultFont", 16, "bold")).pack(anchor="w", padx=14, pady=(9, 5))
        identity = CTkFrame(self, fg_color=PANEL)
        identity.pack(fill="x", padx=14, pady=(0, 5))
        identity.columnconfigure(1, weight=3)
        identity.columnconfigure(3, weight=1)
        identity.columnconfigure(5, weight=1)
        identity.columnconfigure(7, weight=1)
        identity.columnconfigure(9, weight=1)
        identity.columnconfigure(11, weight=1)
        vals = [("Steam Title", s.name or "Unresolved"), ("AppID", s.appid or "—"),
            ("Release", s.release_date or "—"), ("Confidence", s.confidence or "—"),
            ("Score", f"{s.score:.0%}" if s.score else "—"),
            ("Suggested", a.decision.suggested_category or a.decision.category)]
        for i, (key, value) in enumerate(vals):
            column = i * 2
            CTkLabel(identity, text=key.upper(), fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 12, "bold")).grid(row=0, column=column, sticky="w", padx=(0, 4))
            CTkLabel(identity, text=value, fg_color=PANEL, text_color=TEXT, font=("TkDefaultFont", 16), anchor="w").grid(row=0, column=column + 1, sticky="ew", padx=(0, 9))
        own = int(getattr(a, "size", 0) or 0)
        group = list(copies) if copies else [a]
        total = sum(int(getattr(c, "size", 0) or 0) for c in group)
        size_text = human_size(own) if own else "—"
        if len(group) > 1:
            size_text = f"{size_text}  •  {human_size(total)} across {len(group)} copies"
        rows = [("Genres", ", ".join(s.genres) or "—"), ("Steam Categories", ", ".join(s.categories) or "—")]
        if s.tags:
            rows.append(("Tags", ", ".join(s.tags) or "—"))
        rows.extend([
            ("Source / Developer", f"{s.source or chr(8212)}  •  {s.developer or chr(8212)}"),
            ("Publisher", s.publisher or "—"),
            ("Archive / Detected", f"{a.path.name}  •  {a.normalized_title}"),
            ("Archive Size", size_text)])
        detail = CTkFrame(self, fg_color=PANEL)
        detail.pack(fill="x", padx=14, pady=(0, 6))
        detail.columnconfigure(1, weight=1)
        # Steam description — shown full width below the compact identity grid so a long description
        # doesn't crowd the AppID / release / score row. Wraplength adjusts dynamically to panel width.
        desc = (s.description or "").strip()
        if desc:
            CTkLabel(detail, text="DESCRIPTION", fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 12, "bold")).grid(row=0, column=0, sticky="nw", padx=(0, 8), pady=2)
            desc_label = CTkLabel(detail, text=desc, fg_color=PANEL, text_color=TEXT, font=("TkDefaultFont", 16), anchor="w", wraplength=1200, justify="left")
            desc_label.grid(row=0, column=1, sticky="ew", pady=2)
            self._wrap_labels.append(desc_label)
            row_start = 1
        else:
            row_start = 0
        for row, (key, value) in enumerate(rows, start=row_start):
            CTkLabel(detail, text=key.upper(), fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 12, "bold")).grid(row=row, column=0, sticky="nw", padx=(0, 8), pady=2)
            val_label = CTkLabel(detail, text=value, fg_color=PANEL, text_color=TEXT, font=("TkDefaultFont", 16), anchor="w", wraplength=1200, justify="left")
            val_label.grid(row=row, column=1, sticky="ew", pady=2)
            self._wrap_labels.append(val_label)
        detail.bind("<Configure>", self._update_wraplength)
        if s.source or s.confidence or s.reason:
            trust = CTkFrame(self, fg_color=PANEL)
            trust.pack(fill="x", padx=14, pady=(0, 6))
            CTkLabel(trust, text="MATCH TRUST", fg_color=PANEL, text_color=ACCENT_HI, font=("TkDefaultFont", 12, "bold")).pack(anchor="w", pady=(0, 4))
            chips = CTkFrame(trust, fg_color=PANEL)
            chips.pack(fill="x", pady=(0, 4))
            if s.source:
                conf_kind = {"High": "good", "Medium": "warn", "Low": "bad"}.get(s.confidence, "muted") if s.confidence else "muted"
                pill(chips, s.source, conf_kind).pack(side="left", padx=(0, 6))
            if s.confidence:
                conf_kind = {"High": "good", "Medium": "warn", "Low": "bad"}.get(s.confidence, "muted") if s.confidence else "muted"
                pill(chips, s.confidence, conf_kind).pack(side="left", padx=(0, 6))
            if s.score:
                CTkLabel(chips, text=f"score {s.score:.0%}", fg_color=PANEL, text_color=TEXT, font=("TkDefaultFont", 16)).pack(side="left", padx=(0, 6))
            if s.reason:
                reason_label = CTkLabel(trust, text=s.reason, fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 16), anchor="w", wraplength=1200, justify="left")
                reason_label.pack(fill="x", pady=(2, 0))
                self._wrap_labels.append(reason_label)
            trust.bind("<Configure>", self._update_wraplength)
        # Alternative Steam matches — shown when no high-confidence match was found but
        # the store search returned close candidates. Clicking one applies that match.
        alts = getattr(s, "alternatives", None) or []
        if not s.found and alts:
            alts_frame = CTkFrame(self, fg_color=PANEL)
            alts_frame.pack(fill="x", padx=14, pady=(0, 6))
            CTkLabel(alts_frame, text="DID YOU MEAN?", fg_color=PANEL, text_color=ACCENT_HI, font=("TkDefaultFont", 12, "bold")).pack(anchor="w", padx=(0, 4), pady=(0, 4))
            for alt in alts:
                alt_name = alt.get("name", "")
                alt_appid = alt.get("appid", "")
                alt_score = alt.get("score", 0.0)
                btn = CTkButton(
                    alts_frame,
                    text=f"{alt_name}  (AppID {alt_appid}, score {alt_score:.0%})",
                    command=lambda a=alt: self._select_alt(a),
                    fg_color=PANEL2,
                    text_color=TEXT,
                    hover_color=ACCENT_HOVER,
                    font=("TkDefaultFont", 14),
                    height=30,
                )
                btn.pack(fill="x", pady=2)

    def _select_alt(self, alt):
        """Apply an alternative Steam match and notify the parent screen."""
        if self.on_alt_select:
            self.on_alt_select(alt)



