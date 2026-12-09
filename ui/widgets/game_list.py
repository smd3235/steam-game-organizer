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
        CTkLabel(hdr, text="GAME QUEUE", fg_color=ACCENT_HI, text_color=ACCENT_HI, font=("TkDefaultFont", 16, "bold")).pack(side="left")
        self.count = CTkLabel(hdr, text="0", fg_color=MUTED, text_color=MUTED, font=("TkDefaultFont", 16, "bold"))
        self.count.pack(side="right")
        wrap = CTkFrame(self, fg_color=BG)
        wrap.pack(fill="both", expand=True)
        self.canvas = ctk.CTkCanvas(wrap, highlightthickness=0, bg=BG)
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
        items = [a for a in self.all_items if not q or q in a.display_name.casefold() or q in a.normalized_title.casefold() or q in a.path.name.casefold()]
        def decided(a):
            return bool(a.decision.accepted or a.decision.skipped)
        if mode == "Verified":
            items = [a for a in items if a.steam.found]
        elif mode == "Needs Review":
            items = [a for a in items if not a.decision.accepted and not a.decision.skipped and not a.steam.found]
        elif mode == "New Only":
            items = [a for a in items if not a.decision.accepted and not a.decision.skipped]
        elif mode == "Accepted":
            items = [a for a in items if a.decision.accepted]
        elif mode == "Skipped":
            items = [a for a in items if a.decision.skipped]
        elif mode == "Artwork":
            items = [a for a in items if a.artwork.present() and not decided(a)]
        else:
            # "All" shows the review queue: archives that still need a decision. Accepted and skipped games
            # leave the list so accepting a game moves cleanly to the next one instead of lingering in the queue.
            items = [a for a in items if not decided(a)]
        self.visible_items = items
        # Reuse existing cards instead of destroying and recreating every one on each
        # filter pass. Destroying all cards and rebuilding them on every accept is what
        # made the review screen thrash (resize every panel) and freeze: each card
        # teardown/creation triggers a layout pass, and doing it for the whole queue on
        # every single accept stalls the UI thread. Reusing cards keeps the layout
        # stable and the accept flow cheap.
        by_key = {c.archive.identity_key: c for c in self.cards}
        keep = []
        for a in items:
            card = by_key.get(a.identity_key)
            if card is None:
                card = GameCard(self.inner, a, self.on_select, selected=(a in self.selected_archives))
                self.bind_scroll(card)
            else:
                card.archive = a
                card.select(a in self.selected_archives)
                card.update_status()
            card.pack(fill="x", pady=(0, 7))
            keep.append(card)
        for c in self.cards:
            if c not in keep:
                c.destroy()
        self.cards = keep
        self.count.configure(text=f"{len(items)} / {len(self.all_items)}")
        self.inner.update_idletasks()
        self._content_configure()
        if reset:
            self.canvas.yview_moveto(0)

    def set_filter(self, text, mode=None):
        self.query_text = text
        self.filter_mode = text if mode is None else mode
        self.apply_filter(reset=True)

    def select_archive(self, a):
        """Select exactly one archive, replacing any previous selection.

        Only the previously selected card and the newly selected one are repainted —
        every other card is left untouched. The old version iterated all cards and
        called select() (which recurses through every child widget) on each one,
        causing a full-list repaint on every card click.
        """
        prev = next(iter(self.selected_archives)) if self.selected_archives else None
        self.selected_archives = {a}
        if prev is not None and prev is not a:
            for c in self.cards:
                if c.archive is prev:
                    c.select(False)
                    break
        if a is not None:
            for c in self.cards:
                if c.archive is a:
                    c.select(True)
                    break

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

    def remove_archive(self, a):
        """Remove a single archive card from the visible list without touching any other card.

        Used after accepting/skipping a game so the just-decided archive leaves the "All" view
        without repacking every remaining card. Repacking all cards triggers a full layout
        recalculation that makes every UI widget resize on every accept — the "screen goes crazy
        flashing" bug. Destroying just this one card keeps the rest of the layout stable.
        """
        for i, c in enumerate(self.cards):
            if c.archive is a:
                c.destroy()
                self.cards.pop(i)
                break
        self.visible_items = [item for item in self.visible_items if item.identity_key != a.identity_key]
        self.count.configure(text=f"{len(self.visible_items)} / {len(self.all_items)}")
        self.inner.update_idletasks()
        self._content_configure()

    def card_for_archive(self, a):
        """Return the GameCard widget for archive ``a``, or None if not visible."""
        for c in self.cards:
            if c.archive is a:
                return c
        return None



