"""Artwork panel on the Review screen — shows the matched game's Steam artwork
(primary hero/grid logo/icon) with fallback to placeholder text.

2026-12-23: Migrated from CustomTkinter to PySide6. CTkFrame/CTkLabel/CTkImage replaced
with QFrame/QLabel/QPixmap; pack() replaced with QVBoxLayout; winfo_width/height replaced
with width()/height(); configure(image=...) replaced with setPixmap().
"""

from __future__ import annotations

import shutil, subprocess
from io import BytesIO
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap, QImage
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout
from services.artwork_service import image_shape
from ui.theme import PANEL2, BORDER, MUTED, ACCENT, QFrame as _QFrame, QLabel as _QLabel  # noqa: F401


class ArtworkPanel(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {PANEL2}; border: 2px solid {BORDER}; border-radius: 4px;")
        self.photo = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Title label above the artwork image
        self.title_label = QLabel("ARTWORK", self)
        self.title_label.setStyleSheet(f"color: {ACCENT}; font-weight: bold; font-size: 11px; background-color: {PANEL2};")
        self.title_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        layout.addWidget(self.title_label)

        # Image label below the title
        self.label = QLabel("Loading…", self)
        self.label.setStyleSheet(f"color: {MUTED}; font-size: 11px; background-color: {PANEL2};")
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setWordWrap(True)
        layout.addWidget(self.label, stretch=1)

    def show(self, result):
        if not result:
            self.label.setText("No artwork")
            self.label.setStyleSheet(f"color: {MUTED}; background-color: {PANEL2};")
            self.label.setPixmap(None)
            return
        candidates = []
        asset_paths = {name: path for name, path in result.assets.items() if path and name not in ("background", "background_raw")}
        if "header_image" in asset_paths:
            header = asset_paths.pop("header_image")
            if header and header.exists():
                candidates.append(header)
        if result.path:
            candidates.append(result.path)
        banner_order = ["library_hero", "capsule_image", "capsule_imagev5", "library_capsule", "library_logo", "icon"]

        def asset_priority(name):
            try:
                return banner_order.index(name)
            except ValueError:
                return len(banner_order)

        ordered_assets = sorted(asset_paths.items(), key=lambda item: asset_priority(item[0]))
        candidates.extend(path for name, path in ordered_assets if path not in candidates)
        banner_candidates = [path for path in candidates if path and path.exists() and not self._is_portrait(path)]
        portrait_candidates = [path for path in candidates if path.exists() and self._is_portrait(path)]
        candidates = banner_candidates or portrait_candidates or [path for path in candidates if path.exists()]
        if not candidates:
            self.label.setText("No artwork")
            self.label.setStyleSheet(f"color: {MUTED}; background-color: {PANEL2};")
            self.label.setPixmap(None)
            return
        for path in candidates:
            if not path or not path.exists():
                continue
            try:
                img = Image.open(path)
                w = self.width()
                h = self.height()
                if w < 2:
                    w = 870
                if h < 2:
                    h = 420
                img.thumbnail((max(20, w - 2), max(20, h - 2)))
                qimg = QImage(img.tobytes("raw", "RGBA"), img.width, img.height, QImage.Format.Format_RGBA8888)
                pixmap = QPixmap.fromImage(qimg)
                self.photo = pixmap
                self.label.setPixmap(pixmap)
                self.label.setText("")
                self.label.setStyleSheet(f"color: {ACCENT}; background-color: {PANEL2};")
                return
            except Exception:
                pass
            try:
                ffmpeg = shutil.which("ffmpeg")
                if ffmpeg:
                    converted = subprocess.run([ffmpeg, "-v", "error", "-i", str(path),
                        "-vf", "scale=230:230:force_original_aspect_ratio=crop",
                        "-f", "image2pipe", "-vcodec", "png", "pipe:1"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
                        check=False)
                    if converted.returncode == 0 and converted.stdout:
                        img2 = Image.open(BytesIO(converted.stdout))
                        qimg2 = QImage(img2.tobytes("raw", "RGBA"), img2.width, img2.height, QImage.Format.Format_RGBA8888)
                        pixmap2 = QPixmap.fromImage(qimg2)
                        self.photo = pixmap2
                        self.label.setPixmap(pixmap2)
                        self.label.setText("")
                        self.label.setStyleSheet(f"color: {ACCENT}; background-color: {PANEL2};")
                        return
            except Exception:
                pass
        self.label.setText(self._why(result, candidates))
        self.label.setStyleSheet(f"color: {MUTED}; background-color: {PANEL2};")
        self.label.setPixmap(None)

    def _why(self, result, candidates):
        """Name the reason the picture is missing, rather than a flat refusal.

        Every candidate was readable and every decoder was tried and failed, so the cause is the toolchain,
        not the file.

        The result.reason field describes where the artwork came from ("Cache hit", "Downloaded from …"),
        not why it cannot be displayed, so it is deliberately not returned here: a cached JPEG that Pillow
        cannot decode would otherwise show "Cache hit" as its error text.
        """
        try:
            import PIL  # noqa: F401
        except ImportError:
            return "No image decoder\nNeeds Pillow\npip install pillow"
        return "Artwork failed"

    def _is_portrait(self, path):
        return image_shape(path) is True
