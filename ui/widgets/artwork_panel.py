"""Artwork panel on the Review screen — shows the matched game's Steam artwork
(primary hero/grid logo/icon) with fallback to placeholder text.

Up to three artwork PNGs are shown side by side (header/banner first, then
capsules/library hero) instead of one image squished into the wide widget box.
Each image scales to fill its own cell while preserving aspect ratio with no
cropping. When nothing can be decoded, a placeholder names the missing decoder.
"""

from __future__ import annotations

import customtkinter as ctk
import shutil, subprocess
from PIL import Image
from services.artwork_service import image_shape
from ui.theme import PANEL2, BORDER, MUTED, ACCENT, CTkLabel


class ArtworkPanel(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color=PANEL2, border_color=BORDER, border_width=1)
        self.photo_refs: list = []
        self._last_key: tuple = ()
        # Placeholder label used when there is no artwork to show. Kept as an
        # attribute so tests can inspect its text/image; only packed when shown.
        self.label = CTkLabel(
            self,
            text="ARTWORK",
            fg_color=PANEL2,
            text_color=MUTED,
            font=("TkDefaultFont", 20, "bold"),
            justify="center",
        )
        self.configure(height=350)

    def show(self, result):
        """Display up to three artwork PNGs side by side, or a placeholder."""
        # Skip the full rebuild when the same artwork result is already shown —
        # clicking between cards whose artwork hasn't changed should not tear
        # down and rebuild every image label.
        key = self._result_key(result)
        if key == self._last_key:
            return
        self._last_key = key

        # Clear previous content so repeated select() calls don't stack images.
        # self.label is the placeholder and must survive; it is only (re)packed when there
        # is nothing to show.
        for child in self.winfo_children():
            if child is self.label:
                continue
            child.destroy()
        self.photo_refs = []

        # Hide the placeholder label until/unless we need it. Clear its text so
        # callers inspecting self.label see an empty text once artwork is shown.
        self.label.pack_forget()
        self.label.configure(text="", image="", compound="center")

        if not result:
            self._placeholder("No artwork")
            return

        candidates = self._candidate_paths(result)
        if not candidates:
            self._placeholder("No artwork")
            return

        # Show up to three images side by side, each scaled to fill its own cell
        # with no cropping.
        picks = candidates[:3]

        w = self.winfo_width() or self.winfo_reqwidth() or 900
        h = self.winfo_height() or self.winfo_reqheight() or 400
        box_w = max(200, w - 4)
        box_h = max(200, h - 4)

        n = len(picks)
        cell_w = max(150, (box_w - (n + 1) * 8) // n)

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(expand=True, fill="both", padx=8, pady=8)

        decoded = False
        for path in picks:
            if not path or not path.exists():
                continue
            try:
                img = Image.open(path)
                iw, ih = img.size
                # Scale so the whole image stays visible (no cropping) while filling
                # as much of its cell as possible, preserving aspect ratio.
                scale = min(cell_w / iw, box_h / ih)
                target = (max(120, int(iw * scale)), max(120, int(ih * scale)))
                img = img.resize(target, Image.LANCZOS)
                ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(img.width, img.height))
                lbl = CTkLabel(row, image=ctk_img, text="", fg_color="transparent")
                lbl.pack(side="left", padx=6)
                self.photo_refs.append(ctk_img)
                decoded = True
            except Exception:
                pass

        if not decoded:
            # Nothing decoded: try the ffmpeg fallback once, then name the missing
            # decoder if that also fails.
            self._ffmpeg_or_placeholder(result, candidates)

    def _placeholder(self, text):
        """Center a single placeholder label when there is nothing to show."""
        self.label.configure(text=text, image="", compound="center", text_color=MUTED)
        self.label.pack(expand=True, padx=4, pady=4)

    def _ffmpeg_or_placeholder(self, result, candidates):
        """Try ffmpeg to decode the first readable candidate; otherwise name the missing decoder."""
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            for path in candidates:
                if not path or not path.exists():
                    continue
                try:
                    converted = subprocess.run(
                        [ffmpeg, "-v", "error", "-i", str(path),
                         "-vf", "scale=1200:1200:force_original_aspect_ratio=crop",
                         "-f", "image2pipe", "-vcodec", "png", "pipe:1"],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
                        check=False)
                    if converted.returncode == 0 and converted.stdout:
                        import io
                        ctk_img = ctk.CTkImage(
                            light_image=Image.open(io.BytesIO(converted.stdout)),
                            dark_image=Image.open(io.BytesIO(converted.stdout)),
                            size=(1200, 1200))
                        for child in self.winfo_children():
                            if child is self.label:
                                continue
                            child.destroy()
                        self.label.pack_forget()
                        self.label.configure(image=ctk_img, text="", compound="center", text_color=ACCENT)
                        self.label.pack(expand=True, padx=4, pady=4)
                        self.photo_refs = [ctk_img]
                        return
                except Exception:
                    pass
        self._placeholder(self._why(result, candidates))

    def _candidate_paths(self, result):
        """Return artwork file paths ordered banner-first, then portrait."""
        asset_paths = {name: path for name, path in result.assets.items() if path and name not in ("background", "background_raw")}
        candidates = []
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
        return banner_candidates or portrait_candidates or [path for path in candidates if path.exists()]

    def _result_key(self, result):
        """Stable key for an artwork result so show() can skip when nothing changed."""
        if not result:
            return ()
        # Use the archive's identity_key plus the first candidate path so we detect
        # both archive changes and artwork changes.
        path = None
        try:
            path = str(getattr(result, "path", None) or "")
        except Exception:
            path = ""
        identity = getattr(result, "identity_key", None) or ""
        assets = tuple(str(p) for p in (getattr(result, "assets", {}) or {}).values() if p)
        return (identity, path, assets)

    def _is_portrait(self, path):
        return image_shape(path) is True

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
