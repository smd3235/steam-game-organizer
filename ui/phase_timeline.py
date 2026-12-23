"""Extracted from ui/theme.py.

    PhaseTimeline was moved here during a module split so the original file
    stays under the size threshold. Import it from here instead of defining it
    inline.

2026-12-23: Migrated from CustomTkinter to PySide6. CTkFrame/CTkLabel replaced
with QFrame/QLabel; grid layout replaced with QHBoxLayout; configure() calls
replaced with setStyleSheet()/setText().
"""

from __future__ import annotations

import time
from PySide6.QtWidgets import QFrame, QLabel, QHBoxLayout, QWidget
from utils.formatting import human_duration
from ui.palette import BORDER, GREEN, MUTED, ORANGE, PANEL, PANEL3, RED, ACCENT_HI

# Pill colours mapping from group name to (bg, fg)
PILL_COLOURS = {
    "good": (GREEN, "#071b12"),
    "warn": (ORANGE, "#211505"),
    "bad": (RED, "#260a10"),
    "muted": (PANEL3, MUTED),
    "accent": (ACCENT_HI, "white"),
}


def pill(parent: QWidget, text: str, kind="accent") -> QLabel:
    """Pill-shaped label matching the HTML catalog's data-tip callout.

    Padding is applied by the caller via layout margins instead of widget options.
    """
    bg, fg = PILL_COLOURS.get(kind, PILL_COLOURS["accent"])
    label = QLabel(text, parent)
    label.setStyleSheet(
        f"background-color: {bg}; color: {fg}; border-radius: 12px; "
        f"padding: 4px 10px; font-weight: bold;")
    return label


class PhaseTimeline(QFrame):
    """A row of stage chips showing every step of a run at once, so the current step is obvious and finished
    steps stay visible instead of being replaced by the newest line of text.
    This is what makes a long run legible: 'Converting 4 of 30' is a single overwritable sentence, while the
    timeline shows which of the six phases are done, which is running, and which were skipped entirely.
    Each chip also carries how long its stage took. A stage that always takes 30s reads very differently from
    one that suddenly takes eight minutes, which is usually the first sign of a problem worth stopping for.
    """

    STATE_KIND = {"pending": "muted", "active": "accent", "done": "good", "skipped": "muted", "failed": "bad", "skipped_soft": "muted"}

    def __init__(self, parent, phases, bg=PANEL, show_timing=True, **kw):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {bg}; border: none;")
        self.states = {}
        self.chips = {}
        self.labels = {}
        self.started = {}
        self.elapsed = {}
        self.show_timing = show_timing
        # Each phase chip is placed in its own layout item so all chips
        # distribute evenly across the available width instead of clustering at the left
        # edge. A QHBoxLayout with stretch factors handles distribution.
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        for index, (key, label) in enumerate(phases):
            cell = QWidget(self)
            cell.setStyleSheet(f"background-color: {bg};")
            cell_layout = QHBoxLayout(cell)
            cell_layout.setContentsMargins(0, 0, 0, 0)
            cell_layout.setSpacing(0)
            if index:
                divider = QFrame(cell)
                divider.setStyleSheet(f"background-color: {BORDER};")
                divider.setFixedWidth(2)
                cell_layout.addWidget(divider)
            self.chips[key] = pill(cell, label, "muted")
            cell_layout.addWidget(self.chips[key])
            layout.addWidget(cell)
            if index < len(phases) - 1:
                layout.addStretch()
            self.states[key] = "pending"
            self.labels[key] = label

    def _render(self, key):
        state = self.states[key]
        chip = self.chips[key]
        kind = self.STATE_KIND.get(state, "muted")
        chip.setStyleSheet(
            f"background-color: {PILL_COLOURS[kind][0]}; color: {PILL_COLOURS[kind][1]}; "
            f"border-radius: 12px; padding: 4px 10px; font-weight: bold;")
        mark = {"done": "✓ ", "failed": "✗ ", "active": "▸ ", "skipped": "– "}.get(state, "")
        timing = ""
        if self.show_timing and key in self.elapsed and state in ("done", "failed"):
            timing = f"  {human_duration(self.elapsed[key])}"
        chip.setText(f"{mark}{self.labels[key]}{timing}")

    def set_state(self, key, state, now=None):
        if key not in self.states:
            return
        now = time.monotonic() if now is None else now
        previous = self.states.get(key)
        if state == "active" and previous != "active":
            self.started[key] = now
        if state in ("done", "failed", "skipped") and key in self.started and key not in self.elapsed:
            self.elapsed[key] = now - self.started[key]
        self.states[key] = state
        self._render(key)

    def start(self, key):
        self.set_state(key, "active")

    def done(self, key):
        self.set_state(key, "done")

    def fail(self, key):
        self.set_state(key, "failed")

    def skip(self, key):
        self.set_state(key, "skipped")

    def reset(self):
        self.started = {}
        self.elapsed = {}
        for key in self.states:
            self.states[key] = "pending"
            self._render(key)
