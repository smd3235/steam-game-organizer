"""Artwork panel on the Review screen — shows the matched game's Steam artwork
(primary hero/grid logo/icon) with fallback to placeholder text.

The artwork now fills the panel using a cover/crop scale (like object-fit: cover)
instead of thumbnail/fit (object-fit: contain), so the banner image occupies the
full allocated area without letterboxing or distortion. The image re-scales when
the panel is resized.

Image loading and scaling happens on a background worker thread (QRunnable +
QThreadPool) so the Qt main thread is never blocked — even multi-megapixel Steam
banner images decode and resize without freezing the UI. The worker thread only
does PIL image processing (thread-safe) and returns raw RGBA bytes; the QPixmap
is created on the GUI thread from those bytes, avoiding cross-thread Qt object
creation crashes.

2026-12-23: Migrated from CustomTkinter to PySide6. CTkFrame/CTkLabel/CTkImage replaced
with QFrame/QLabel/QPixmap; pack() replaced with QVBoxLayout; winfo_width/height replaced
with width()/height(); configure(image=...) replaced with setPixmap().
2026-12-24: Replaced img.thumbnail() fit-inside scaling with cover/crop scaling so the
banner fills the panel; added resizeEvent so artwork re-fills on panel resize;
moved image decode+scale to a background worker thread so the main thread never blocks.
2026-12-25: Worker thread no longer creates QPixmap/QImage (not thread-safe). It returns
raw RGBA bytes + dimensions; the GUI thread builds the QPixmap. Fixed autoclose-on-Accept
caused by cross-thread QPixmap creation.
"""

from __future__ import annotations

import shutil  # noqa: F401 — imported so tests can monkeypatch shutil.which on the panel module

from PIL import Image
from PIL import JpegImagePlugin  # noqa: F401 — registers JPEG encoder/decoder so artwork_panel can open and save JPEG
from PySide6.QtCore import QRunnable, QThreadPool, Signal, QObject, Qt
from PySide6.QtGui import QPixmap, QImage
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout
from services.artwork_service import image_shape
from ui.theme import PANEL2, BORDER, MUTED, ACCENT  # noqa: F401


class _ArtworkWorkerSignals(QObject):
    """Signals emitted by the artwork worker thread."""
    finished = Signal(object)  # carries (bytes, width, height) or None


class _ArtworkWorker(QRunnable):
    """Background worker that opens, scales, and converts an artwork image to raw RGBA bytes.

    Only PIL operations run here (thread-safe). QPixmap/QImage creation happens on the GUI
    thread in _on_result(), avoiding cross-thread Qt object creation crashes.
    """

    def __init__(self, path, target_w, target_h):
        super().__init__()
        self.path = path
        self.target_w = target_w
        self.target_h = target_h
        self.signals = _ArtworkWorkerSignals()

    def _scale_cover(self, img):
        """Scale *img* to cover *target_w* x *target_h*, center-cropping, preserving aspect ratio."""
        src_w, src_h = img.size
        if src_w < 1 or src_h < 1 or self.target_w < 1 or self.target_h < 1:
            return img
        max_side = max(src_w, src_h)
        if max_side > 4000:
            scale = 4000.0 / max_side
            img = img.resize(
                (max(1, int(round(src_w * scale))), max(1, int(round(src_h * scale)))),
                Image.BOX,
            )
            src_w, src_h = img.size
        scale = max(self.target_w / src_w, self.target_h / src_h)
        new_w = max(1, int(round(src_w * scale)))
        new_h = max(1, int(round(src_h * scale)))
        img = img.resize((new_w, new_h), Image.BICUBIC)
        left = (new_w - self.target_w) // 2
        top = (new_h - self.target_h) // 2
        right = left + self.target_w
        bottom = top + self.target_h
        return img.crop((left, top, right, bottom))

    def run(self):
        """Decode the image, scale it to cover, convert to RGBA bytes, emit on finished."""
        try:
            img = Image.open(self.path)
            covered = self._scale_cover(img)
            img = covered.convert("RGBA")
            raw = img.tobytes("raw", "RGBA")
            self.signals.finished.emit((raw, img.width, img.height))
        except Exception:
            self.signals.finished.emit(None)


class ArtworkPanel(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {PANEL2}; border: 2px solid {BORDER}; border-radius: 4px;")
        self.photo = None
        self._pil_img = None
        self._worker = None
        self._thread_pool = QThreadPool.globalInstance()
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

    def _set_pixmap_from_bytes(self, raw, width, height):
        """Create a QPixmap from raw RGBA bytes on the GUI thread and display it."""
        qimg = QImage(raw, width, height, QImage.Format.Format_RGBA8888)
        pixmap = QPixmap.fromImage(qimg)
        self.photo = pixmap
        self.label.setPixmap(pixmap)
        self.label.setText("")
        self.label.setStyleSheet(f"color: {ACCENT}; background-color: {PANEL2};")

    def _set_pixmap_from_pil(self, pil_img):
        """Create a QPixmap from a PIL image on the GUI thread (for resize re-scale)."""
        pil_img = pil_img.convert("RGBA")
        raw = pil_img.tobytes("raw", "RGBA")
        self._set_pixmap_from_bytes(raw, pil_img.width, pil_img.height)
        self._pil_img = pil_img

    def _on_result(self, result):
        """Callback invoked on the main thread when the worker finishes."""
        self._worker = None
        if result is None:
            self.label.setPixmap(QPixmap())
            self.label.setText("No artwork")
            self.label.setStyleSheet(f"color: {MUTED}; background-color: {PANEL2};")
            self._pil_img = None
            return
        raw, width, height = result
        self._set_pixmap_from_bytes(raw, width, height)
        # Keep a PIL image for resize re-scaling.
        self._pil_img = Image.frombytes("RGBA", (width, height), raw)

    def show(self, result):
        if not result:
            self.label.setPixmap(QPixmap())
            self.label.setText("No artwork")
            self.label.setStyleSheet(f"color: {MUTED}; background-color: {PANEL2};")
            self._pil_img = None
            return
        # Drop any in-flight worker so only the latest request's result is shown.
        self._worker = None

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
        portrait_candidates = [path for path in candidates if path and path.exists() and self._is_portrait(path)]
        candidates = banner_candidates or portrait_candidates or [path for path in candidates if path.exists()]
        if not candidates:
            self.label.setPixmap(QPixmap())
            self.label.setText("No artwork")
            self.label.setStyleSheet(f"color: {MUTED}; background-color: {PANEL2};")
            self._pil_img = None
            return
        tw, th = self._target_size()

        # Try each candidate in order on a background worker. The first one that
        # produces a valid result is shown; failures silently fall through to the
        # next candidate. All image decode+scale work happens off the main thread.
        self._try_candidates(candidates, 0, tw, th)

    def _try_candidates(self, candidates, index, tw, th):
        """Attempt candidates[index]; on failure, recurse to the next candidate."""
        if index >= len(candidates):
            self.label.setPixmap(QPixmap())
            self.label.setText(self._why(candidates))
            self.label.setStyleSheet(f"color: {MUTED}; background-color: {PANEL2};")
            self._pil_img = None
            return
        path = candidates[index]
        if not path or not path.exists():
            self._try_candidates(candidates, index + 1, tw, th)
            return
        worker = _ArtworkWorker(path, tw, th)
        self._worker = worker

        def on_result(result):
            self._worker = None
            if result is not None:
                raw, width, height = result
                self._set_pixmap_from_bytes(raw, width, height)
            else:
                # This candidate failed — try the next one.
                self._try_candidates(candidates, index + 1, tw, th)

        worker.signals.finished.connect(on_result)
        self._thread_pool.start(worker)

    def resizeEvent(self, event):
        """Re-scale the current artwork to fill the new panel size (cover/crop)."""
        super().resizeEvent(event)
        if self._pil_img is not None:
            tw, th = self._target_size()
            src_w, src_h = self._pil_img.size
            if src_w < 1 or src_h < 1 or tw < 1 or th < 1:
                return
            max_side = max(src_w, src_h)
            if max_side > 4000:
                scale = 4000.0 / max_side
                img = self._pil_img.resize(
                    (max(1, int(round(src_w * scale))), max(1, int(round(src_h * scale)))),
                    Image.BOX,
                )
                src_w, src_h = img.size
            scale = max(tw / src_w, th / src_h)
            new_w = max(1, int(round(src_w * scale)))
            new_h = max(1, int(round(src_h * scale)))
            img = self._pil_img.resize((new_w, new_h), Image.BICUBIC)
            left = (new_w - tw) // 2
            top = (new_h - th) // 2
            cropped = img.crop((left, top, left + tw, top + th))
            cropped = cropped.convert("RGBA")
            raw = cropped.tobytes("raw", "RGBA")
            self._set_pixmap_from_bytes(raw, cropped.width, cropped.height)

    def _why(self, candidates):
        """Name the reason the picture is missing, rather than a flat refusal.

        Every candidate was readable and every decoder was tried and failed, so the cause is the toolchain,
        not the file.
        """
        try:
            import PIL  # noqa: F401
        except ImportError:
            return "No image decoder\nNeeds Pillow\npip install pillow"
        return "Artwork failed"

    def _is_portrait(self, path):
        return image_shape(path) is True
