"""The vertical game list on the Review screen — one GameCard per archive with filtering,
scrolling, selection tracking, and auto-scroll to newest when running."""

from __future__ import annotations

import customtkinter as ctk
from .game_card import GameCard
from ui.theme import ACCENT_HI, BG, MUTED, CTkFrame, CTkLabel, CTkScrollbar, pin_bottom  # CTkFrame/CTkLabel used below were dropped from the import, causing NameError


class GameList(ctk.CTkFrame):
    def __init__(self, parent, on_select):
        super().__init__(parent, fg_color=BG)
        self.on_select = on_select
        self.cards = []
        self.all_items = []
        self.visible_items = []
        self.selected_archives = set()
        self.auto_scroll = False
        hdr = CTkFrame(self, fg_color=BG)
        hdr.pack(fill="x", pady=(0, 7))
        CTkLabel(hdr, text="GAME QUEUE", fg_color=ACCENT_HI, text_color=ACCENT_HI, font=("TkDefaultFont", 11, "bold")).pack(side="left")
        self.count = CTkLabel(hdr, text="0", fg_color=MUTED, text_color=MUTED, font=("TkDefaultFont", 11, "bold"))
        self.count.pack(side="right")
        wrap = CTkFrame(self, fg_color=BG)
        wrap.pack(fill="both", expand=True)
        # Tk's default canvas is SystemButtonFace, which leaves a white strip below dark game cards.
        self.canvas = ctk.CTkCanvas(wrap, bg=BG, highlightthickness=0)
        self.scroll = CTkScrollbar(wrap, orientation="vertical", command=self.canvas.yview)
        self.inner = CTkFrame(self.canvas, fg_color=BG)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scroll.pack(side="right", fill="y")
        self.inner.bind("<Configure>", self._content_configure)
        self.canvas.bind("<Configure>", self._canvas_configure)
        self._bind_wheel_target(self)
        self._bind_wheel_target(self.inner)
        self._bind_wheel_target(self.canvas)

    def _content_configure(self, e=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _canvas_configure(self, e):
        self.canvas.itemconfigure(self.win, width=max(1, e.width))

    def _wheel(self, e):
        if str(getattr(e.widget, "winfo_class", lambda: "")()) in ("TCombobox", "Listbox"):
            return None
        delta = int(getattr(e, "delta", 0))
        step = -max(1, abs(delta) // 120) * (1 if delta > 0 else -1) if delta else -1 if getattr(e, "num", 0) == 4 else 1
        self.canvas.yview_scroll(step, "units")
        return "break"

    def bind_scroll(self, w):
        if str(getattr(w, "winfo_class", lambda: "")()) in ("TCombobox", "Listbox", "Entry", "TEntry", "Text"):
            return
        self._bind_wheel_target(w)
        for child in w.winfo_children():
            self.bind_scroll(child)

    def _bind_wheel_target(self, w):
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            w.bind(sequence, self._wheel, add="+")

    def set_items(self, items):
        self.all_items = []
        seen = set()
        for archive in items:
            if archive.identity_key in seen:
                continue
            seen.add(archive.identity_key)
            self.all_items.append(archive)
        self.apply_filter(reset=True)

    def set_auto_scroll(self, enabled):
        self.auto_scroll = bool(enabled)

    def apply_filter(self, reset=False):
        q = getattr(self, "query_text", "").casefold()
        mode = getattr(self, "filter_mode", "All")
        # Accepted and skipped games are decided - they clear out of the queue so the
        # left list only ever shows games that still need a decision. Once a game is
        # accepted or skipped it vanishes from the list instead of lingering behind.
        items = [a for a in self.all_items if not a.decision.accepted and not a.decision.skipped]
        if q:
            items = [a for a in items if q in a.display_name.casefold() or q in a.normalized_title.casefold() or q in a.path.name.casefold()]
        if mode == "Verified":
            items = [a for a in items if a.steam.found]
        elif mode == "Needs Review":
            items = [a for a in items if not a.steam.found]
        elif mode == "Artwork":
            items = [a for a in items if a.artwork.present()]
        self.visible_items = items
        for c in self.cards:
            c.destroy()
        self.cards = []
        self.count.configure(text=f"{len(items)} / {len(self.all_items)}")
        for a in items:
            c = GameCard(self.inner, a, self.on_select, selected=(a in self.selected_archives))
            c.pack(fill="x", pady=(0, 7))
            self.cards.append(c)
            self.bind_scroll(c)
        self.inner.update_idletasks()
        self._content_configure()
        if reset:
            self.canvas.yview_moveto(0)

    def set_filter(self, text, mode=None):
        self.query_text = text
        self.filter_mode = text if mode is None else mode
        self.apply_filter(reset=True)

    def select_archive(self, a):
        """Single-selection: clear all other cards and select only this one."""
        self.selected_archives = {a}
        for c in self.cards:
            c.select(c.archive is a)

    def refresh(self):
        # While a run is streaming into the queue, stay parked on the newest card instead of holding the
        # previous offset, which would otherwise leave the view stuck partway up as the list grows.
        if self.auto_scroll:
            self.apply_filter(reset=False)
            pin_bottom(self.canvas)
            return
        y = self.canvas.yview()[0] if self.canvas.winfo_exists() else 0
        self.apply_filter(reset=False)
        self.canvas.yview_moveto(min(y, 1.0))