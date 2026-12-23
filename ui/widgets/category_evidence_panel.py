"""The category evidence panel on the Review screen — shows why Steam suggested
a particular category, what terms fired, and how runners-up scored.

Rendered against `decision.suggested_category`, never `decision.category`: a remembered
decision replaces `category` while `suggested_category` keeps the freshly computed value,
and the whole point of the panel is that a person can see the two disagree. Labelling
the winner "(suggested: <the same name>)" made the disagreement invisible, which is the
one thing this panel exists to prevent.

2026-12-23: Migrated from CustomTkinter to PySide6. CTkFrame/CTkLabel replaced with
QFrame/QLabel; pack() replaced with QVBoxLayout; winfo_children()/destroy() replaced
with findChildren()/deleteLater().
"""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout
from PySide6.QtCore import Qt
from ui.theme import ACCENT_HI, MUTED, ORANGE, PANEL, TEXT, QFrame as _QFrame, QLabel as _QLabel  # noqa: F401
from core.constants import CategoryEvidence


class CategoryEvidencePanel(QFrame):
    def __init__(self, parent, **kw):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {PANEL}; border: none;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._layout = layout

        self.heading = QLabel("WHY THIS CATEGORY", self)
        self.heading.setStyleSheet(f"color: {ACCENT_HI}; font-weight: bold; font-size: 11px; background-color: {PANEL};")
        self.heading.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._layout.addWidget(self.heading)

        self.body = QFrame(self)
        self.body.setStyleSheet(f"background-color: {PANEL}; border: none;")
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        self._body_layout = body_layout
        self._layout.addWidget(self.body)

    def _line(self, text, fg=TEXT, bold=False, pady=0):
        label = QLabel(text, self.body)
        label.setStyleSheet(f"color: {fg}; font-weight: {'bold' if bold else 'normal'}; font-size: 11px; background-color: {PANEL};")
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._body_layout.addWidget(label)

    def show(self, decision, genres=()):
        for w in [c for c in self.body.children() if isinstance(c, QLabel)]:
            w.deleteLater()
        evidence = getattr(decision, "evidence", None)
        remembered = getattr(decision, "category", "") or ""
        suggested = getattr(decision, "suggested_category", "") or ""
        if not isinstance(evidence, CategoryEvidence):
            self._line("No category reasoning was recorded for this game.", fg=MUTED)
            return
        self._line(f"{suggested or evidence.chosen}  ·  {self._reason(evidence, genres)}", bold=True)
        if suggested and remembered and remembered != suggested:
            self._line(f"Remembered as {remembered} instead. The suggestion is recomputed from this game, and the remembered value is what an earlier decision stored.", fg=ORANGE, pady=0)
        if evidence.runners_up:
            tied = {name for name, points in evidence.runners_up if points == evidence.score}
            self._line("Also considered: " + ", ".join(f"{name} (tied)" if name in tied else name for name, _ in evidence.runners_up), fg=MUTED)
        if not evidence.considered:
            self._line("No other category scored at all.", fg=MUTED)

    @staticmethod
    def _reason(evidence, genres):
        """One phrase naming the rule that won, and for a description or tag win the terms that fired.

        A `genre` win has no terms by design - the genre is the reason - so it is not rendered as missing data.
        A runner-up holding the winner's score is a tie, and is labelled as one rather than shown as a loss.
        """
        if evidence.basis == "fallback":
            return "nothing matched, so this is the fallback"
        if evidence.basis == "genre":
            listed = ", ".join(str(value).strip() for value in (genres or ()) if str(value or "").strip())
            return f"decided by the Steam genres: {listed}" if listed else "decided by the Steam genre list"
        if not evidence.terms:
            return f"won on {evidence.basis}"
        where = "in the description" if evidence.basis == "description" else "in the tags or Steam categories"
        return "matched " + ", ".join(f'"{term}"' for term in evidence.terms) + " " + where
