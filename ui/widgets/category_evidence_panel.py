"""The category evidence panel on the Review screen — shows why Steam suggested
a particular category, what terms fired, and how runners-up scored.

Rendered against `decision.suggested_category`, never `decision.category`: a remembered
decision replaces `category` while `suggested_category` keeps the freshly computed value,
and the whole point of the panel is that a person can see the two disagree. Labelling
the winner "(suggested: <the same name>)" made the disagreement invisible, which is the
one thing this panel exists to prevent.

Lines are updated in place instead of destroy/recreated on every `show()` call, so clicking
between cards no longer tears down and rebuilds the whole evidence panel.
"""

from __future__ import annotations

import customtkinter as ctk
from ui.theme import ACCENT_HI, MUTED, ORANGE, PANEL, TEXT, CTkFrame, CTkLabel
from core.constants import CategoryEvidence


class CategoryEvidencePanel(ctk.CTkFrame):
    def __init__(self, parent, **kw):
        super().__init__(parent, fg_color=PANEL, **kw)
        self.heading = CTkLabel(self, text="WHY THIS CATEGORY", fg_color=PANEL, text_color=ACCENT_HI, font=("TkDefaultFont", 16, "bold"), anchor="w")
        self.heading.pack(anchor="w", padx=14, pady=(10, 4))
        self.body = CTkFrame(self, fg_color=PANEL)
        self.body.pack(fill="x", padx=14, pady=(0, 6))
        # Track line labels so they can be updated in place instead of destroyed/recreated.
        self._lines: list = []

    def show(self, decision, genres=()):
        """Render (or update in place) the category evidence for ``decision``."""
        evidence = getattr(decision, "evidence", None)
        remembered = getattr(decision, "category", "") or ""
        suggested = getattr(decision, "suggested_category", "") or ""

        # Build the list of (text, fg, bold, pady) tuples we want on screen.
        wanted: list = []
        if not isinstance(evidence, CategoryEvidence):
            wanted.append(("No category reasoning was recorded for this game.", MUTED, False, 0))
        else:
            wanted.append((f"{suggested or evidence.chosen}  •  {self._reason(evidence, genres)}", TEXT, True, 0))
            if suggested and remembered and remembered != suggested:
                wanted.append(
                    (f"Remembered as {remembered} instead. The suggestion is recomputed from this game, "
                     f"and the remembered value is what an earlier decision stored.",
                     ORANGE, False, (2, 0)))
            if evidence.runners_up:
                tied = {name for name, points in evidence.runners_up if points == evidence.score}
                wanted.append(("Also considered: " + ", ".join(f"{name} (tied)" if name in tied else name for name, _ in evidence.runners_up),
                               MUTED, False, (2, 0)))
            if not evidence.considered:
                wanted.append(("No other category scored at all.", MUTED, False, (2, 0)))

        # Ensure enough line labels exist.
        while len(self._lines) < len(wanted):
            lbl = CTkLabel(self.body, fg_color=PANEL, justify="left", anchor="w")
            lbl.pack(fill="x", padx=14, pady=(0, 4))
            self._lines.append(lbl)
        # Hide excess labels.
        for extra in self._lines[len(wanted):]:
            extra.pack_forget()
        # Update each label in place.
        for i, (text, fg, bold, pady) in enumerate(wanted):
            lbl = self._lines[i]
            lbl.pack_configure(pady=pady)
            lbl.configure(text=text, text_color=fg, font=("TkDefaultFont", 12, "bold" if bold else "normal"))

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
