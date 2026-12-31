"""The vertical game list on the Review screen — one GameCard per archive with filtering,
scrolling, selection tracking, and auto-scroll to newest when running.

2026-12-23: Migrated from CustomTkinter to PySide6. CTkFrame/CTkScrollbar/CTkCanvas replaced
with QFrame/QScrollArea/QVBoxLayout; pack() replaced with layout management; canvas scrolling
replaced with QScrollArea; bind() replaced with event filters.
"""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QHBoxLayout, QLabel, QWidget
from .game_card import GameCard
from ui.theme import ACCENT_HI, BG, MUTED  # noqa: F401


class GameList(QFrame):
    def __init__(self, parent, on_select):
        super().__init__(parent)
        self.on_select = on_select
        self.cards = []
        self.all_items = []
        self.visible_items = []
        self.selected_archives = set()
        self.auto_scroll = False
        self.setStyleSheet(f"background-color: {BG}; border: none;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        hdr = QFrame(self)
        hdr.setStyleSheet(f"background-color: {BG}; border: none;")
        hdr_layout = QHBoxLayout(hdr)
        hdr_layout.setContentsMargins(0, 0, 0, 0)
        hdr_layout.setSpacing(0)
        title_label = QLabel("GAME QUEUE", hdr)
        title_label.setStyleSheet(f"color: {ACCENT_HI}; font-weight: bold; font-size: 11px; background-color: {BG};")
        hdr_layout.addWidget(title_label)
        self.count = QLabel("0", hdr)
        self.count.setStyleSheet(f"color: {MUTED}; font-weight: bold; font-size: 11px; background-color: {BG};")
        hdr_layout.addStretch()
        hdr_layout.addWidget(self.count)
        layout.addWidget(hdr)

        wrap = QFrame(self)
        wrap.setStyleSheet(f"background-color: {BG}; border: none;")
        wrap_layout = QVBoxLayout(wrap)
        wrap_layout.setContentsMargins(0, 0, 0, 0)
        wrap_layout.setSpacing(0)

        # QScrollArea replaces the Canvas + Scrollbar pattern: built-in scrollbar,
        # dark palette via stylesheet, no white strip below game cards.
        self.scroll_area = QScrollArea(wrap)
        self.scroll_area.setStyleSheet(f"background-color: {BG}; border: none;")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameStyle(QFrame.NoFrame)
        self.inner = QWidget()
        self.inner.setStyleSheet(f"background-color: {BG}; border: none;")
        self.inner_layout = QVBoxLayout(self.inner)
        self.inner_layout.setContentsMargins(0, 0, 0, 0)
        self.inner_layout.setSpacing(7)
        self.scroll_area.setWidget(self.inner)
        wrap_layout.addWidget(self.scroll_area)
        layout.addWidget(wrap)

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
            c.deleteLater()
        self.cards = []
        self.count.setText(f"{len(items)} / {len(self.all_items)}")
        for a in items:
            c = GameCard(self.inner, a, self.on_select, selected=(a in self.selected_archives))
            self.inner_layout.addWidget(c)
            self.cards.append(c)
        self.inner.update()
        if reset:
            scrollbar = self.scroll_area.verticalScrollBar()
            scrollbar.setValue(0)

    def set_filter(self, text, mode=None):
        self.query_text = text
        self.filter_mode = getattr(self, "filter_mode", "All") if mode is None else mode
        self.apply_filter(reset=True)

    def select_archive(self, a):
        """Single-selection: clear all other cards and select only this one."""
        self.selected_archives = {a}
        for c in self.cards:
            c.select(c.archive is a)

    def refresh(self):
        if self.auto_scroll:
            self.apply_filter(reset=False)
            scrollbar = self.scroll_area.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())
            return
        scrollbar = self.scroll_area.verticalScrollBar()
        y = scrollbar.value() / max(1, scrollbar.maximum()) if scrollbar.maximum() > 0 else 0
        self.apply_filter(reset=False)
        scrollbar.setValue(int(y * max(1, scrollbar.maximum())))
