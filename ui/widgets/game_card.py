"""A single game card in the Review list — shows category, Steam match status,
category badge, confidence pill, and category decision. Clicking toggles selection
and triggers an accept/skip review on the parent screen.

2026-12-23: Migrated from CustomTkinter to PySide6. CTkFrame/CTkLabel replaced
with QFrame/QLabel; pack() replaced with QVBoxLayout/QHBoxLayout; configure()
replaced with setStyleSheet(); bind() replaced with event filters; after()
replaced with QTimer.singleShot().
"""

from __future__ import annotations

from PySide6.QtCore import QTimer, QEvent
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QHBoxLayout
from ui.theme import PANEL, PANEL3, TEXT, MUTED, ACCENT, ACCENT_HI, GREEN, ORANGE, CYAN, BORDER, CHART_COLORS, QFrame as _QFrame, QLabel as _QLabel  # noqa: F401
from core.constants import ALL_CATEGORIES

# Category-to-color mapping for the left accent strip. Cycles through CHART_COLORS
# so every category gets a distinct, palette-approved hue.
_CATEGORY_COLORS = {}
for _i, _cat in enumerate(ALL_CATEGORIES):
    _hue = CHART_COLORS[_i % len(CHART_COLORS)]
    _CATEGORY_COLORS[_cat] = _hue
_CATEGORY_COLORS["Unsorted"] = MUTED


class GameCard(QFrame):
    def __init__(self, parent, archive, on_select, selected=False):
        super().__init__(parent)
        self.archive = archive
        self.on_select = on_select
        self.selected = selected
        self._pulse_timer = None
        self._pulse_state = {"i": 0, "run": True}
        self.setStyleSheet(f"background-color: {PANEL}; border: 1px solid {BORDER}; border-radius: 4px;")
        self.setFrameStyle(QFrame.StyledPanel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        # Left accent strip: a thin colored bar showing the matched category at a glance.
        cat = archive.decision.category or "Unsorted"
        strip_color = _CATEGORY_COLORS.get(cat, MUTED)
        self._strip = QFrame(self)
        self._strip.setFixedHeight(16)
        self._strip.setStyleSheet(f"background-color: {strip_color}; border: none; border-radius: 2px;")
        layout.addWidget(self._strip)

        top = QFrame(self)
        top.setStyleSheet(f"background-color: {PANEL}; border: none;")
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(8)
        self.title = QLabel(archive.steam.name or archive.display_name, top)
        self.title.setStyleSheet(f"color: {TEXT}; font-weight: bold; font-size: 14px; background-color: {PANEL};")
        self.title.setWordWrap(True)
        top_layout.addWidget(self.title, stretch=1)
        self.badge = QLabel("NEW", top)
        self.badge.setStyleSheet(f"background-color: {ACCENT}; color: white; border-radius: 5px; padding: 3px 8px; font-weight: bold; font-size: 11px;")
        top_layout.addWidget(self.badge)
        self.conf = QLabel("", top)
        self.conf.setStyleSheet(f"color: {MUTED}; background-color: {PANEL}; font-weight: bold; font-size: 11px;")
        top_layout.addWidget(self.conf)
        layout.addWidget(top)

        self.status = QLabel("Steam match pending", self)
        self.status.setStyleSheet(f"color: {MUTED}; background-color: {PANEL}; font-size: 12px; font-weight: bold;")
        layout.addWidget(self.status)
        self.meta = QLabel(archive.extension.upper().lstrip(".") + "  •  " + archive.path.name, self)
        self.meta.setStyleSheet(f"color: {MUTED}; background-color: {PANEL}; font-size: 12px;")
        layout.addWidget(self.meta)

        self._overlay = None
        self._make_overlay()
        self._bind_widgets(self)
        self.select(selected)
        self.update_status()

    def _make_overlay(self):
        """Hover overlay showing genre and release date metadata."""
        self._overlay = QLabel("", self)
        self._overlay.setStyleSheet(f"color: {TEXT}; background-color: {PANEL3}; border: none; font-size: 11px;")
        self._overlay.setWordWrap(True)
        self._overlay.hide()
        self.enterEvent = lambda event: self._on_enter() or None
        self.leaveEvent = lambda event: self._on_leave() or None

    def _on_enter(self):
        self._show_overlay()
        if not self.selected:
            self._set_bg_recursive(self, PANEL3)

    def _on_leave(self):
        self._hide_overlay()
        if not self.selected:
            self._set_bg_recursive(self, PANEL)

    def _set_bg_recursive(self, widget: QFrame, bg: str):
        """Apply a background colour to this card and every child."""
        if getattr(widget, "_fixed_bg", False):
            return
        try:
            widget.setStyleSheet(f"background-color: {bg};")
        except RuntimeError:
            pass
        for c in widget.findChildren(QFrame):
            if getattr(c, "_fixed_bg", False):
                continue
            try:
                c.setStyleSheet(f"background-color: {bg};")
            except RuntimeError:
                pass

    def _start_badge_pulse(self):
        """Animate the badge background with a subtle breathing effect."""
        self._pulse_state = {"i": 0, "run": True}
        self._pulse_step()

    def _pulse_step(self):
        if not self._pulse_state["run"]:
            return
        colors = [ACCENT, ACCENT_HI]
        self._pulse_state["i"] = (self._pulse_state["i"] + 1) % len(colors)
        try:
            self.badge.setStyleSheet(
                f"background-color: {colors[self._pulse_state['i']]}; color: white; "
                f"border-radius: 4px; padding: 2px 6px; font-weight: bold; font-size: 11px;")
        except RuntimeError:
            self._pulse_state["run"] = False
            return
        if self._pulse_timer is None:
            self._pulse_timer = QTimer(self)
            self._pulse_timer.timeout.connect(self._pulse_step)
        self._pulse_timer.start(800)

    def _stop_badge_pulse(self):
        """Stop the badge breathing animation if it is running."""
        self._pulse_state["run"] = False
        if self._pulse_timer:
            try:
                self._pulse_timer.stop()
            except RuntimeError:
                pass
            self._pulse_timer = None

    def _show_overlay(self):
        s = self.archive.steam
        lines = []
        if getattr(s, "release_date", ""):
            lines.append(f"Release: {s.release_date}")
        if getattr(s, "genres", []):
            lines.append(f"Genres: {', '.join(s.genres[:3])}")
        if getattr(s, "developer", ""):
            lines.append(f"Dev: {s.developer}")
        if self.archive.decision.category:
            lines.append(f"Category: {self.archive.decision.category}")
        self._overlay.setText("\n".join(lines) if lines else "No preview metadata")
        self._overlay.adjustSize()
        self._overlay.show()
        self._overlay.raise_()

    def _hide_overlay(self):
        self._overlay.hide()

    def _bind_widgets(self, w):
        w.installEventFilter(self)
        for c in w.findChildren(QFrame):
            c.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.MouseButtonPress:
            self.on_select(self.archive)
            return True
        return super().eventFilter(obj, event)

    def select(self, value):
        self.selected = value
        bg = PANEL3 if value else PANEL
        border = ACCENT_HI if value else BORDER
        self.setStyleSheet(f"background-color: {bg}; border: 2px solid {border}; border-radius: 4px;" if value else f"background-color: {bg}; border: 1px solid {BORDER}; border-radius: 4px;")
        self._stop_badge_pulse()
        self._set_bg_recursive(self, bg)
        self.update_status()

    def update_status(self):
        s = self.archive.steam
        self.conf.setText("")
        self._stop_badge_pulse()
        if s.found:
            self.title.setText(s.name or self.archive.display_name)
            self.status.setText(f"✓  {s.name}  •  AppID {s.appid}")
            self.status.setStyleSheet(f"color: {GREEN}; background-color: {PANEL}; font-size: 12px; font-weight: bold;")
            self.badge.setText("MATCHED")
            self.badge.setStyleSheet(f"background-color: {GREEN}; color: #071b12; border-radius: 5px; padding: 3px 8px; font-weight: bold; font-size: 11px;")
            self._show_confidence(s)
        else:
            self.status.setText("!  Steam match not found")
            self.status.setStyleSheet(f"color: {ORANGE if s.reason else MUTED}; background-color: {PANEL}; font-size: 12px; font-weight: bold;")
            self.badge.setText("REVIEW")
            self.badge.setStyleSheet(f"background-color: {ORANGE}; color: #211505; border-radius: 5px; padding: 3px 8px; font-weight: bold; font-size: 11px;")
        if self.archive.decision.skipped:
            self.status.setText("↷  Skipped — archive will remain untouched")
            self.status.setStyleSheet(f"color: {MUTED}; background-color: {PANEL}; font-size: 12px; font-weight: bold;")
            self.badge.setText("SKIPPED")
            self.badge.setStyleSheet(f"background-color: {PANEL3}; color: {MUTED}; border-radius: 5px; padding: 3px 8px; font-weight: bold; font-size: 11px;")
            self.conf.setText("")
            self.conf.setStyleSheet(f"color: {MUTED}; background-color: {PANEL}; font-weight: bold; font-size: 11px;")
        elif s.found:
            edited = " • edited" if self.archive.decision.changed_from_suggestion else ""
            self.meta.setText(f"{self.archive.decision.category}{edited}  •  {self.archive.path.name}")
            self.meta.setStyleSheet(f"color: {CYAN if edited else MUTED}; background-color: {PANEL}; font-size: 12px;")
        elif not self.archive.decision.skipped:
            self._start_badge_pulse()

    def _show_confidence(self, s):
        """The confidence pill: a colour, and the score when there is one."""
        level = (s.confidence or "").strip().casefold()
        score = getattr(s, "score", 0) or 0
        text = level.title() if level else "Unscored"
        if score:
            text = f"{text} {score:.2f}"
        if level == "high":
            self.conf.setText(text)
            self.conf.setStyleSheet(f"color: #071b12; background-color: {GREEN}; border-radius: 4px; padding: 2px 6px; font-weight: bold; font-size: 11px;")
        else:
            self.conf.setText(text)
            self.conf.setStyleSheet(f"color: #211505; background-color: {ORANGE}; border-radius: 4px; padding: 2px 6px; font-weight: bold; font-size: 11px;")
