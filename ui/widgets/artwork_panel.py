"""Artwork panel on the Review screen — shows the matched game's Steam artwork
(primary hero/grid logo/icon) with fallback to placeholder text.

The artwork now fills the panel using a cover/crop scale (like object-fit: cover)
instead of thumbnail/fit (object-fit: contain), so the banner image occupies the
full allocated area without letterboxing or distortion. The image re-scales when
the panel is resized.

2026-12-23: Migrated from CustomTkinter to PySide6. CTkFrame/CTkLabel/CTkImage replaced
with QFrame/QLabel/QPixmap; pack() replaced with QVBoxLayout; winfo_width/height replaced
with width()/height(); configure(image=...) replaced with setPixmap().
2026-12-24: Replaced img.thumbnail() fit-inside scaling with cover/crop scaling so the
banner fills the panel; added resizeEvent so artwork re-fills on panel resize.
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
        self._pil_img = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Title label above the artwork image
        self.title_label = QLabel("ARTWORK", self)
        self.title_label.setStyleSheet(f"color: {ACCENT}; font-weight: bold; font-size: 11px; background-color: {PANEL2};")
        self.title_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        layout.addWidget(self.title_label)

        # Image label below the title — stretches to fill the panel
        self.label = QLabel("Loading…", self)
        self.label.setStyleSheet(f"color: {MUTED}; font-size: 11px; background-color: {PANEL2};")
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setWordWrap(True)
        self.label.setScaledContents(False)
        layout.addWidget(self.label, stretch=1)

        # Give the panel a generous minimum height so the banner has room to fill.
        self.setMinimumHeight(260)

    def _target_size(self):
        w = self.width()
        h = self.height()
        if w < 2:
            w = 870
        if h < 2:
            h = 420
        return max(20, w - 2), max(20, h - 2)

    def _scale_cover(self, img, target_w, target_h):
        """Scale *img* to cover *target_w* x *target_h*, center-cropping, preserving aspect ratio.

        Returns a new PIL image exactly target_w x target_h. No distortion: the source
        aspect ratio is preserved; excess edges are cropped (center) to fill the box.

        Uses BICUBIC resampling (fast, good enough for UI banners) instead of LANCZOS
        (slow, overkill for on-screen display). Very large images are downscaled first
        with the fast BOX filter so the main thread is not blocked for seconds.
        """
        src_w, src_h = img.size
        if src_w < 1 or src_h < 1 or target_w < 1 or target_h < 1:
            return img
        # Fast pre-downscale for very large images so LANCZOS/BICUBIC doesn't block
        # the UI thread on multi-megapixel Steam banners.
        max_side = max(src_w, src_h)
        if max_side > 4000:
            scale = 4000.0 / max_side
            img = img.resize(
                (max(1, int(round(src_w * scale))), max(1, int(round(src_h * scale)))),
                Image.BOX,
            )
            src_w, src_h = img.size
        scale = max(target_w / src_w, target_h / src_h)
        new_w = max(1, int(round(src_w * scale)))
        new_h = max(1, int(round(src_h * scale)))
        img = img.resize((new_w, new_h), Image.BICUBIC)
        left = (new_w - target_w) // 2
        top = (new_h - target_h) // 2
        right = left + target_w
        bottom = top + target_h
        return img.crop((left, top, right, bottom))

    def _set_pixmap_from_pil(self, img):
        """Convert a PIL RGBA image to a QPixmap and display it, filling the label."""
        img = img.convert("RGBA")
        qimg = QImage(img.tobytes("raw", "RGBA"), img.width, img.height, QImage.Format.Format_RGBA8888)
        pixmap = QPixmap.fromImage(qimg)
        self.photo = pixmap
        self.label.setPixmap(pixmap)
        self.label.setText("")

    def show(self, result):
        if not result:
            self.label.setPixmap(QPixmap())
            self.label.setText("No artwork")
            self.label.setStyleSheet(f"color: {MUTED}; background-color: {PANEL2};")
            self._pil_img = None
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
            self.label.setPixmap(QPixmap())
            self.label.setText("No artwork")
            self.label.setStyleSheet(f"color: {MUTED}; background-color: {PANEL2};")
            self._pil_img = None
            return
        tw, th = self._target_size()
        for path in candidates:
            if not path or not path.exists():
                continue
            try:
                img = Image.open(path)
                self._pil_img = img
                covered = self._scale_cover(img, tw, th)
                self._set_pixmap_from_pil(covered)
                self.label.setStyleSheet(f"color: {ACCENT}; background-color: {PANEL2};")
                return
            except Exception:
                pass
            try:
                ffmpeg = shutil.which("ffmpeg")
                if ffmpeg:
                    converted = subprocess.run([ffmpeg, "-v", "error", "-i", str(path),
                        "-vf", f"scale={tw}:{th}:force_original_aspect_ratio=crop,crop={tw}:{th}",
                        "-f", "image2pipe", "-vcodec", "png", "pipe:1"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
                        check=False)
                    if converted.returncode == 0 and converted.stdout:
                        img2 = Image.open(BytesIO(converted.stdout))
                        self._pil_img = img2
                        covered = self._scale_cover(img2, tw, th)
                        self._set_pixmap_from_pil(covered)
                        self.label.setStyleSheet(f"color: {ACCENT}; background-color: {PANEL2};")
                        return
            except Exception:
                pass
        self.label.setPixmap(QPixmap())
        self.label.setText(self._why(result, candidates))
        self.label.setStyleSheet(f"color: {MUTED}; background-color: {PANEL2};")
        self._pil_img = None

    def resizeEvent(self, event):
        """Re-scale the current artwork to fill the new panel size (cover/crop)."""
        super().resizeEvent(event)
        if self._pil_img is not None:
            tw, th = self._target_size()
            covered = self._scale_cover(self._pil_img, tw, th)
            self._set_pixmap_from_pil(covered)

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
