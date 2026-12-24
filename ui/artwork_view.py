"""Artwork review screen: shows each accepted game's downloaded artwork assets (hero/grid/logo/icon)
with a clickable card per game and an "Open Game Folder" button that launches the archive's folder.

Layout is defined in ui/forms/artwork_view.ui and widgets are found at runtime via findChild().
The artwork cards themselves are built dynamically in show() since they're created per-archive.
Visual design happens in Qt Designer; behavior (callbacks, data binding) lives here.

2026-12-23: Migrated from CustomTkinter to PySide6. Layout now loaded from artwork_view.ui via QUiLoader;
CTkFrame/CTkLabel/CTkButton/CTkCanvas/CTkScrollbar/panel replaced with QFrame/QLabel/QPushButton/
QScrollArea; grid()/pack() replaced with QGridLayout/QVBoxLayout/QHBoxLayout in the .ui file;
winfo_children()/destroy() replaced with findChildren()/deleteLater(); grid_propagate(False) replaced
with setFixedSize(); configure(width=, height=) replaced with setFixedSize(); mouse-wheel binding
removed (Qt QScrollArea handles wheel natively); pin_bottom removed.
"""

from __future__ import annotations

from pathlib import Path
import logging
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout, QGridLayout, QScrollArea
from PySide6.QtCore import Qt

from .theme import load_ui, find_child, ACCENT_HI, ACCENT_HOVER, BG, BORDER, GREEN, MUTED, ORANGE, PANEL, PANEL2, PANEL3, TEXT, QFrame as _QFrame, QLabel as _QLabel, QPushButton as _QPushButton  # noqa: F401
from .widgets.artwork_panel import ArtworkPanel
from services.organizer_service import OrganizerService

log = logging.getLogger(__name__)

_UI_DIR = Path(__file__).resolve().parent / "forms"


def _asset_prefix_for(archive):
    """The filename prefix this game's artwork actually carries on disk.

    Taken from OrganizerService._asset_prefix, which is what writes the files, rather than a second opinion
    formed here. The screen used to collapse whitespace with ' '.join(name.split()), which agrees with the
    sanitiser on ordinary names and disagrees on every name holding a character the sanitiser removes - so
    'Settlements: Legacy' was listed as 'Settlements: Legacy_grid.jpg' while the file on disk was
    'Settlements Legacy_grid.jpg', and a name that is nothing but punctuation was listed as '???' against a
    file called 'Unnamed Game'. Four of twelve real Steam names were wrong.
    """
    # Delegated to OrganizerService._asset_prefix(), which is the function move() writes the filenames with,
    # rather than a copy of its body. A second copy of that expression is exactly how this screen came to name
    # files that do not exist: the prefix here had drifted from the prefix there. _asset_prefix() reads no
    # instance state, so it can be called on an unbound instance.
    return OrganizerService._asset_prefix(archive)


class ArtworkView(QFrame):
    def __init__(self, parent, on_done, on_review=None, logger=None):
        super().__init__(parent)
        self.logger = logger
        self.on_done = on_done
        self.on_review = on_review
        self.archives = []

        # Load the screen layout from the .ui file (designed in Qt Designer).
        self._screen = load_ui(str(_UI_DIR / "artwork_view.ui"), self, logger=self.logger)
        # Override the .ui file's hardcoded minimumSize so the screen can
        # shrink on small displays and expand on large ones.
        self._screen.setMinimumSize(0, 0)
        # 2026-12-23: ArtworkView is a plain QFrame with no layout of its own,
        # so self.layout() was None and addWidget crashed. Give it a layout that
        # holds the loaded .ui screen.
        self.setLayout(QVBoxLayout())
        self.layout().addWidget(self._screen, stretch=1)

        # --- references to widgets defined in artwork_view.ui ---
        self.scroll_area = find_child(self._screen,QScrollArea, "scrollArea", logger=self.logger)
        self.inner = self.scroll_area.widget()
        self.inner_layout = self.inner.layout()

        self.summary = find_child(self._screen,QLabel, "summary", logger=self.logger)
        self.done_btn = find_child(self._screen,QPushButton, "doneBtn", logger=self.logger)
        self.done_btn.clicked.connect(self.on_done)

    def _open_folder(self, path):
        from utils.desktop import open_folder

        open_folder(path)

    def show(self, archives):
        self.archives = list(archives)
        for child in self.inner.findChildren(QFrame):
            child.deleteLater()
        artwork_count = 0
        asset_count = 0
        accepted_count = sum(1 for archive in self.archives if archive.decision.accepted)
        if not accepted_count:
            empty_frame = QFrame(self.inner)
            empty_frame.setStyleSheet(f"background-color: {PANEL}; border-radius: 4px; border: none;")
            empty_layout = QVBoxLayout(empty_frame)
            empty_layout.setContentsMargins(30, 40, 30, 40)
            empty_layout.setSpacing(0)
            empty_label1 = QLabel("No organized games have artwork to review.", empty_frame)
            empty_label1.setStyleSheet(f"color: {MUTED}; font-size: 13px; background-color: {PANEL};")
            empty_label1.setAlignment(Qt.AlignCenter)
            empty_label1.setWordWrap(True)
            empty_layout.addWidget(empty_label1)
            empty_label2 = QLabel("Return to Review, accept a verified game, and organize it first.", empty_frame)
            empty_label2.setStyleSheet(f"color: {MUTED}; font-size: 12px; background-color: {PANEL};")
            empty_label2.setAlignment(Qt.AlignCenter)
            empty_label2.setWordWrap(True)
            empty_layout.addWidget(empty_label2)
            empty_layout.addSpacing(6)
            empty_layout.addSpacing(14)
            if self.on_review:
                review_btn = QPushButton("← Go to Review", empty_frame)
                review_btn.setStyleSheet(f"background-color: {ACCENT_HI}; color: white; border: none; border-radius: 4px; padding: 4px 12px; font-weight: bold; font-size: 11px;")
                review_btn.clicked.connect(self.on_review)
                empty_layout.addWidget(review_btn)
            self.inner_layout.addWidget(empty_frame)
        for archive in self.archives:
            if not archive.decision.accepted:
                continue
            card = QFrame(self.inner)
            card.setStyleSheet(f"background-color: {PANEL2}; border: 1px solid {BORDER}; border-radius: 4px;")
            card_layout = QGridLayout(card)
            card_layout.setContentsMargins(0, 0, 0, 0)
            card_layout.setSpacing(0)
            card_layout.setColumnStretch(1, 1)
            self.inner_layout.addWidget(card)

            preview = ArtworkPanel(card)
            preview.setFixedSize(150, 190)
            card_layout.addWidget(preview, 0, 0, 3, 1)

            name_label = QLabel(archive.steam.name or archive.display_name, card)
            name_label.setStyleSheet(f"color: {TEXT}; font-weight: bold; font-size: 14px; background-color: {PANEL2};")
            card_layout.addWidget(name_label, 0, 1)

            folder_label = QLabel(f"Folder: {archive.path.parent}", card)
            folder_label.setStyleSheet(f"color: {MUTED}; font-size: 11px; background-color: {PANEL2};")
            folder_label.setWordWrap(True)
            card_layout.addWidget(folder_label, 1, 1)

            prefix = _asset_prefix_for(archive)
            names = []
            if archive.artwork.path and archive.artwork.path.is_file():
                names.append(f"{prefix}_grid{archive.artwork.path.suffix}")
                artwork_count += 1
            for key, path in archive.artwork.assets.items():
                if path.is_file():
                    names.append(f"{prefix}_{key}{path.suffix}")
                    asset_count += 1
            link = "Steam Chrome shortcut created" if archive.steam.appid else "No Steam shortcut"
            assets_label = QLabel(f"{link}\nAssets: {', '.join(names) if names else 'No artwork downloaded'}", card)
            assets_label.setStyleSheet(f"color: {GREEN if names else ORANGE}; font-size: 11px; background-color: {PANEL2};")
            assets_label.setWordWrap(True)
            card_layout.addWidget(assets_label, 2, 1)

            open_btn = QPushButton("OPEN GAME FOLDER", card)
            open_btn.setStyleSheet(f"background-color: {PANEL2}; color: {TEXT}; border: none; border-radius: 4px; padding: 4px 12px; font-size: 11px;")
            open_btn.clicked.connect(lambda _, p=archive.path.parent: self._open_folder(p))
            card_layout.addWidget(open_btn, 0, 2, 3, 1)

        self.inner_layout.addStretch()
        self.summary.setText(f"{artwork_count} primary artwork files • {asset_count} additional Steam assets • {accepted_count} organized games")
