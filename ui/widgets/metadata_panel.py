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
        # Sections that may be created/destroyed as content appears/disappears.
        self._desc_frame = None
        self._trust_frame = None
        self._alts_frame = None
        # Dynamic widget references updated in place instead of destroy/recreate.
        self._identity_labels = []   # list of (key_lbl, value_lbl)
        self._detail_labels = []     # list of (key_lbl, value_lbl)
        self._source_lbl = None
        self._size_lbl = None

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
        """Render (or re-render in place) the metadata for archive ``a``.

        Pass ``a=None`` to clear the panel (used by deselect()). The identity grid,
        size row, and detail grid are updated in place — only the optional sections
        (description, match trust, alternatives) are created or destroyed when they
        appear or disappear. This avoids the full-panel destroy / rebuild that made the
        review screen flash on every card click.
        """
        if a is None:
            # Clear everything: destroy optional sections and blank the dynamic labels.
            self._destroy_section("desc")
            self._destroy_section("trust")
            self._destroy_section("alts")
            for key_lbl, val_lbl in self._identity_labels:
                key_lbl.configure(text="")
                val_lbl.configure(text="")
            for key_lbl, val_lbl in self._detail_labels:
                key_lbl.configure(text="")
                val_lbl.configure(text="")
            return
        s = a.steam
        own = int(getattr(a, "size", 0) or 0)
        group = list(copies) if copies else [a]
        total = sum(int(getattr(c, "size", 0) or 0) for c in group)
        size_text = human_size(own) if own else "—"
        if len(group) > 1:
            size_text = f"{size_text}  •  {human_size(total)} across {len(group)} copies"

        # Header
        self._ensure_label("header", text="STEAM DETAILS", fg_color=PANEL, text_color=ACCENT_HI,
                           font=("TkDefaultFont", 16, "bold"), anchor="w", padx=14, pady=(9, 5))

        # Identity grid (always present)
        self._ensure_section("identity")
        vals = [("Steam Title", s.name or "Unresolved"), ("AppID", s.appid or "—"),
            ("Release", s.release_date or "—"), ("Confidence", s.confidence or "—"),
            ("Score", f"{s.score:.0%}" if s.score else "—"),
            ("Suggested", a.decision.suggested_category or a.decision.category)]
        self._rebuild_grid(self._identity_frame, vals, self._identity_labels, font=("TkDefaultFont", 16))

        # Size row
        self._set_text(self._size_lbl, f"{own}  •  {human_size(total)} across {len(group)} copies" if len(group) > 1 else size_text)

        # Detail grid (always present, variable rows)
        self._ensure_section("detail")
        rows = [("Genres", ", ".join(s.genres) or "—"), ("Steam Categories", ", ".join(s.categories) or "—")]
        if s.tags:
            rows.append(("Tags", ", ".join(s.tags) or "—"))
        rows.extend([
            ("Source / Developer", f"{s.source or chr(8212)}  •  {s.developer or chr(8212)}"),
            ("Publisher", s.publisher or "—"),
            ("Archive / Detected", f"{a.path.name}  •  {a.normalized_title}"),
            ("Archive Size", size_text)])
        self._rebuild_grid(self._detail_frame, rows, self._detail_labels, font=("TkDefaultFont", 16), row_offset=0)

        # Description section (optional — created/destroyed as needed)
        desc = (s.description or "").strip()
        if desc:
            self._render_description(desc)
        else:
            self._destroy_section("desc")

        # Match trust section (optional)
        if s.source or s.confidence or s.reason:
            self._render_trust(s)
        else:
            self._destroy_section("trust")

        # Alternatives section (optional)
        alts = getattr(s, "alternatives", None) or []
        if not s.found and alts:
            self._render_alternatives(alts)
        else:
            self._destroy_section("alts")

    # ------------------------------------------------------------------ helpers

    def _ensure_label(self, name, **kw):
        """Create or update a single packed label tracked by name."""
        lbl = getattr(self, f"_{name}_lbl", None)
        if lbl is None:
            lbl = CTkLabel(self, fg_color=PANEL, justify="left", anchor="w")
            setattr(self, f"_{name}_lbl", lbl)
            lbl.pack(anchor="w", **{k: v for k, v in kw.items() if k in ("padx", "pady")})
        lbl.configure(text=kw.get("text", ""), fg_color=kw.get("fg_color", PANEL),
                      text_color=kw.get("text_color", TEXT), font=kw.get("font", ("TkDefaultFont", 16)))
        return lbl

    def _ensure_section(self, name):
        """Ensure a section frame exists, creating it lazily."""
        frame = getattr(self, f"_{name}_frame", None)
        if frame is None:
            frame = CTkFrame(self, fg_color=PANEL)
            setattr(self, f"_{name}_frame", frame)
            frame.pack(fill="x", padx=14, pady=(0, 5))
            frame.columnconfigure(1, weight=1)
        return frame

    def _destroy_section(self, name):
        """Destroy an optional section frame and its widgets."""
        frame = getattr(self, f"_{name}_frame", None)
        if frame is not None:
            frame.destroy()
            setattr(self, f"_{name}_frame", None)

    def _set_text(self, lbl, text):
        if lbl is not None:
            try:
                lbl.configure(text=text)
            except tk.TclError:
                pass

    def _rebuild_grid(self, frame, rows, tracked, font=("TkDefaultFont", 16), row_offset=0):
        """Update a grid of key/value label pairs in place, adding or removing rows as needed."""
        # Ensure enough label pairs exist.
        while len(tracked) < len(rows):
            key_lbl = CTkLabel(frame, fg_color=PANEL, text_color=MUTED, font=("TkDefaultFont", 12, "bold"))
            val_lbl = CTkLabel(frame, fg_color=PANEL, text_color=TEXT, font=font, anchor="w")
            tracked.append((key_lbl, val_lbl))
        # Remove excess pairs.
        while len(tracked) > len(rows):
            key_lbl, val_lbl = tracked.pop()
            key_lbl.destroy()
            val_lbl.destroy()
        # Update each row in place.
        for i, (key, value) in enumerate(rows):
            key_lbl, val_lbl = tracked[i]
            key_lbl.configure(text=key.upper())
            val_lbl.configure(text=value)
            key_lbl.grid(row=i + row_offset, column=0, sticky="nw", padx=(0, 8), pady=2)
            val_lbl.grid(row=i + row_offset, column=1, sticky="ew", pady=2)

    def _render_description(self, desc):
        if self._desc_frame is None:
            self._desc_frame = CTkFrame(self, fg_color=PANEL)
            self._desc_frame.pack(fill="x", padx=14, pady=(0, 6))
            self._desc_frame.columnconfigure(1, weight=1)
            CTkLabel(self._desc_frame, text="DESCRIPTION", fg_color=PANEL, text_color=MUTED,
                     font=("TkDefaultFont", 12, "bold")).grid(row=0, column=0, sticky="nw", padx=(0, 8), pady=2)
            self._desc_val_lbl = CTkLabel(self._desc_frame, fg_color=PANEL, text_color=TEXT,
                                          font=("TkDefaultFont", 16), anchor="w", wraplength=1200, justify="left")
            self._desc_val_lbl.grid(row=0, column=1, sticky="ew", pady=2)
            self._wrap_labels.append(self._desc_val_lbl)
            self._desc_frame.bind("<Configure>", self._update_wraplength)
        self._desc_val_lbl.configure(text=desc)

    def _render_trust(self, s):
        if self._trust_frame is None:
            self._trust_frame = CTkFrame(self, fg_color=PANEL)
            self._trust_frame.pack(fill="x", padx=14, pady=(0, 6))
            CTkLabel(self._trust_frame, text="MATCH TRUST", fg_color=PANEL, text_color=ACCENT_HI,
                     font=("TkDefaultFont", 12, "bold")).pack(anchor="w", pady=(0, 4))
            self._trust_chips = CTkFrame(self._trust_frame, fg_color=PANEL)
            self._trust_chips.pack(fill="x", pady=(0, 4))
            self._trust_reason_lbl = None
        # Rebuild chips (small set, cheap to recreate).
        for w in self._trust_chips.winfo_children():
            w.destroy()
        if s.source:
            conf_kind = {"High": "good", "Medium": "warn", "Low": "bad"}.get(s.confidence, "muted") if s.confidence else "muted"
            pill(self._trust_chips, s.source, conf_kind).pack(side="left", padx=(0, 6))
        if s.confidence:
            conf_kind = {"High": "good", "Medium": "warn", "Low": "bad"}.get(s.confidence, "muted") if s.confidence else "muted"
            pill(self._trust_chips, s.confidence, conf_kind).pack(side="left", padx=(0, 6))
        if s.score:
            CTkLabel(self._trust_chips, text=f"score {s.score:.0%}", fg_color=PANEL, text_color=TEXT,
                     font=("TkDefaultFont", 16)).pack(side="left", padx=(0, 6))
        if s.reason:
            if self._trust_reason_lbl is None:
                self._trust_reason_lbl = CTkLabel(self._trust_frame, fg_color=PANEL, text_color=MUTED,
                                                  font=("TkDefaultFont", 16), anchor="w", wraplength=1200, justify="left")
                self._trust_reason_lbl.pack(fill="x", pady=(2, 0))
                self._wrap_labels.append(self._trust_reason_lbl)
                self._trust_frame.bind("<Configure>", self._update_wraplength)
            self._trust_reason_lbl.configure(text=s.reason)
        elif self._trust_reason_lbl is not None:
            self._trust_reason_lbl.configure(text="")

    def _render_alternatives(self, alts):
        if self._alts_frame is None:
            self._alts_frame = CTkFrame(self, fg_color=PANEL)
            self._alts_frame.pack(fill="x", padx=14, pady=(0, 6))
            CTkLabel(self._alts_frame, text="DID YOU MEAN?", fg_color=PANEL, text_color=ACCENT_HI,
                     font=("TkDefaultFont", 12, "bold")).pack(anchor="w", padx=(0, 4), pady=(0, 4))
        # Rebuild buttons (small set).
        for w in list(self._alts_frame.winfo_children())[1:]:
            w.destroy()
        for alt in alts:
            alt_name = alt.get("name", "")
            alt_appid = alt.get("appid", "")
            alt_score = alt.get("score", 0.0)
            btn = CTkButton(
                self._alts_frame,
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
