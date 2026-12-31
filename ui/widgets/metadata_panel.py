"""The metadata panel on the Review screen — shows Steam match details (title, AppID,
release date, confidence, score, suggested category) and artwork-related metadata (genres,
tags, source, publisher, archive path/size) beneath the game card.

2026-12-23: Migrated from CustomTkinter to PySide6. CTkFrame/CTkLabel replaced with
QFrame/QLabel; grid() replaced with QGridLayout; pack() replaced with QVBoxLayout;
configure() replaced with setStyleSheet(); winfo_children()/destroy() replaced with
findChildren()/deleteLater().
"""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QGridLayout, QHBoxLayout
from ui.theme import ACCENT_HI, MUTED, PANEL, TEXT, human_size, pill, QFrame as _QFrame, QLabel as _QLabel  # noqa: F401


class MetadataPanel(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {PANEL}; border: none;")
        self.cells = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._layout = layout

    def show(self, a, copies=None):
        for w in list(self.children()):
            if isinstance(w, (QFrame, QLabel)):
                w.deleteLater()
        s = a.steam

        title = QLabel("STEAM DETAILS", self)
        title.setStyleSheet(f"color: {ACCENT_HI}; font-weight: bold; font-size: 11px; background-color: {PANEL};")
        self._layout.addWidget(title)

        identity = QFrame(self)
        identity.setStyleSheet(f"background-color: {PANEL}; border: none;")
        identity_layout = QGridLayout(identity)
        identity_layout.setContentsMargins(0, 0, 0, 0)
        identity_layout.setHorizontalSpacing(12)
        identity_layout.setVerticalSpacing(0)
        for col in (1, 3, 5, 7, 9, 11):
            identity_layout.setColumnStretch(col, 1)
        vals = [("Steam Title", s.name or "Unresolved"), ("AppID", s.appid or "—"),
            ("Release", s.release_date or "—"), ("Confidence", s.confidence or "—"),
            ("Score", f"{s.score:.0%}" if s.score else "—"),
            ("Suggested", a.decision.suggested_category or a.decision.category)]
        for i, (key, value) in enumerate(vals):
            column = i * 2
            key_label = QLabel(key.upper(), identity)
            key_label.setStyleSheet(f"color: {MUTED}; font-weight: bold; font-size: 11px; background-color: {PANEL};")
            identity_layout.addWidget(key_label, 0, column)
            value_label = QLabel(value, identity)
            value_label.setStyleSheet(f"color: {TEXT}; font-size: 11px; background-color: {PANEL};")
            value_label.setWordWrap(True)
            identity_layout.addWidget(value_label, 0, column + 1)
        self._layout.addWidget(identity)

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
        detail = QFrame(self)
        detail.setStyleSheet(f"background-color: {PANEL}; border: none;")
        detail_layout = QGridLayout(detail)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.setHorizontalSpacing(12)
        detail_layout.setVerticalSpacing(2)
        detail_layout.setColumnStretch(1, 1)
        for row, (key, value) in enumerate(rows):
            key_label = QLabel(key.upper(), detail)
            key_label.setStyleSheet(f"color: {MUTED}; font-weight: bold; font-size: 11px; background-color: {PANEL};")
            detail_layout.addWidget(key_label, row, 0)
            value_label = QLabel(value, detail)
            value_label.setStyleSheet(f"color: {TEXT}; font-size: 11px; background-color: {PANEL};")
            value_label.setWordWrap(True)
            detail_layout.addWidget(value_label, row, 1)
        self._layout.addWidget(detail)

        # Full game description — prominent, like Steam's store page
        if s.description:
            desc_frame = QFrame(self)
            desc_frame.setStyleSheet(f"background-color: {PANEL}; border: none;")
            desc_layout = QGridLayout(desc_frame)
            desc_layout.setContentsMargins(0, 0, 0, 0)
            desc_layout.setHorizontalSpacing(0)
            desc_layout.setVerticalSpacing(2)
            desc_layout.setColumnStretch(0, 1)
            desc_title = QLabel("DESCRIPTION", desc_frame)
            desc_title.setStyleSheet(f"color: {ACCENT_HI}; font-weight: bold; font-size: 11px; background-color: {PANEL};")
            desc_layout.addWidget(desc_title, 0, 0)
            desc_value = QLabel(s.description, desc_frame)
            desc_value.setStyleSheet(f"color: {TEXT}; font-size: 11px; background-color: {PANEL};")
            desc_value.setWordWrap(True)
            desc_layout.addWidget(desc_value, 1, 0)
            self._layout.addWidget(desc_frame)

        if s.source or s.confidence or s.reason:
            trust = QFrame(self)
            trust.setStyleSheet(f"background-color: {PANEL}; border: none;")
            trust_layout = QVBoxLayout(trust)
            trust_layout.setContentsMargins(0, 0, 0, 0)
            trust_layout.setSpacing(0)
            trust_title = QLabel("MATCH TRUST", trust)
            trust_title.setStyleSheet(f"color: {ACCENT_HI}; font-weight: bold; font-size: 11px; background-color: {PANEL};")
            trust_layout.addWidget(trust_title)
            chips = QFrame(trust)
            chips.setStyleSheet(f"background-color: {PANEL}; border: none;")
            chips_layout = QHBoxLayout(chips)
            chips_layout.setContentsMargins(0, 0, 0, 0)
            chips_layout.setSpacing(0)
            if s.source:
                conf_kind = {"High": "good", "Medium": "warn", "Low": "bad"}.get(s.confidence, "muted") if s.confidence else "muted"
                chips_layout.addWidget(pill(chips, s.source, conf_kind))
            if s.confidence:
                conf_kind = {"High": "good", "Medium": "warn", "Low": "bad"}.get(s.confidence, "muted") if s.confidence else "muted"
                chips_layout.addWidget(pill(chips, s.confidence, conf_kind))
            if s.score:
                score_label = QLabel(f"score {s.score:.0%}", chips)
                score_label.setStyleSheet(f"color: {TEXT}; font-size: 11px; background-color: {PANEL};")
                chips_layout.addWidget(score_label)
            chips_layout.addStretch()
            trust_layout.addWidget(chips)
            if s.reason:
                reason_label = QLabel(s.reason, trust)
                reason_label.setStyleSheet(f"color: {MUTED}; font-size: 11px; background-color: {PANEL};")
                reason_label.setWordWrap(True)
                trust_layout.addWidget(reason_label)
            self._layout.addWidget(trust)
