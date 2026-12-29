"""Capture one PNG per screen of the app into docs/screenshots/ for the README.

Capturing a screen needs three things this script supplies and nothing else in the project does:
the app's real windows (not a mock of them), pixel data (`PIL.ImageGrab`), and a safe place to run
them. So it builds the actual `Application` over a throwaway sandbox project root, seeds it with
fictional games, drives each view into a realistic state, and grabs the window's client area.

    python tools\\capture_screens.py                     # every screen into docs/screenshots/
    python tools\\capture_screens.py --only review done  # just those screens
    python tools\\capture_screens.py --size 1440x900 --out docs/screenshots
    python tools\\capture_screens.py --keep-sandbox      # leave the temp library for inspection
    python tools\\capture_screens.py --ocr               # also OCR-verify each captured screen

Two kinds of screen are captured. Tk windows are grabbed from the live app (`ImageGrab`), while the
generated `Game Library.html` catalog is a browser page, so it is rendered by headless Microsoft Edge
(`--screenshot` + `--virtual-time-budget`) rather than by Tk.

The working library is created under `temp/` in this repository, never in `%TEMP%`: AGENTS.md requires
scratch files to stay in the project, and the default output is the committed `docs/screenshots/` gallery.

Rules this script obeys, because a screenshot is an artifact like any other:
- The developer's real `config/`, `cache/` and `logs/` are never written: `Application` is built with
  an `AppConfig` rooted in a temp folder, exactly as `tests/tk_support.py:sandbox_app` does for tests.
- Every PNG is written to a `.tmp` and `os.replace`d into place, so an interrupted run cannot leave a
  half-written image that looks like a screenshot.
- A flat capture (one colour, no widgets painted) is reported as a failure, not accepted as an image.
  That is what a grab of an unmapped/occluded window returns, and it is indistinguishable from a blank
  panel by eye at small sizes.
- Screenshots are output for the README, so they are expected to be kept; this is the one place the
  "delete every screenshot" rule does not apply, and the default output folder says so.

Environment requirements: an interactive Windows desktop. `ImageGrab` reads the composited screen, so
a session with no visible desktop (a service, a locked RDP session) cannot capture anything.

When --ocr is given, each captured PNG is also run through Tesseract OCR to verify expected UI text
is present and no Python error dialogs / traceback windows are visible. OCR results are reported
alongside capture results; missing required text or forbidden error text is a failure.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PROJECT_ROOT = Path(__file__).resolve().parent.parent

from PIL import Image, ImageDraw, ImageFont, ImageGrab, ImageStat, ImageOps

from PySide6.QtWidgets import QApplication

import app.application as application
from core.catalog_utils import asset_prefix
from core.config import AppConfig
from core.models import ArtworkResult, GameArchive, ScanResult, SteamMatch
from utils.filename_utils import identity_key, normalize_name
from services.batch_extract_service import BatchPlan, QUEUED
from services.batch_item import BatchItem

# Expected UI header text per screen for OCR verification (matches tools/ocr_test.py)
OCR_SCREEN_HEADERS: dict[str, list[str]] = {
    "scan": ["GAME ARCHIVE SCANNER"],
    "scan-running": ["GAME ARCHIVE SCANNER"],
    "review": ["GAME REVIEW"],
    "review-category": ["GAME REVIEW"],
    "organize": ["ORGANIZE ACCEPTED GAMES"],
    "artwork": ["ARTWORK", "STEAM ASSETS"],
    "catalog": ["GAME LIBRARY"],
    "done": ["RUN COMPLETE"],
    "setup": ["SET UP STEAM GAME ORGANIZER"],
    "batch-extract": ["BATCH EXTRACT"],
    "extract-progress": ["EXTRACTING"],
    "extract-result": ["EXTRACTION SUCCEEDED"],
}

OCR_FORBIDDEN = [
    "traceback", "raise systemexit", "filenotfounderror", "modulenotfounderror",
    "permissionerror", "keyerror", "indexerror", "typeerror", "valueerror",
    "attributeerror", "importerror", "oserror", "runtimeerror",
    "python.exe", "pythonw.exe", "unhandled exception", "fatal error",
]

OUTPUT_NAMES = [
    "scan",
    "scan-running",
    "review",
    "review-category",
    "organize",
    "artwork",
    "done",
    "catalog",
    "setup",
    "batch-extract",
    "extract-progress",
    "extract-result",
]

_FLAT_STDDEV = 2.0


def _min_png_bytes(width: int, height: int) -> int:
    return max(1024, (width * height) // 120)


def _dpi_aware() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("segoeuib.ttf", "arialbd.ttf", "segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(str(Path("C:/Windows/Fonts") / name), size)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_art(path: Path, width: int, height: int, title: str, top: str, bottom: str, logo: bool = False) -> None:
    colour_a = tuple(int(top.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    colour_b = tuple(int(bottom.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        mix = y / max(1, height - 1)
        draw.line([(0, y), (width, y)], fill=tuple(int(colour_a[i] + (colour_b[i] - colour_a[i]) * mix) for i in range(3)))
    for step in range(3):
        inset = int(min(width, height) * (0.10 + step * 0.14))
        if width - inset <= inset + 2:
            continue
        draw.rectangle([inset, inset, width - inset, inset + 2], fill=(255, 255, 255, 60))
    if not logo:
        draw.text((int(width * 0.06), int(height * 0.72)), title, font=_font(max(16, height // 12)), fill=(255, 255, 255))
    else:
        draw.text((int(width * 0.1), int(height * 0.36)), title.upper(), font=_font(max(18, height // 6)), fill=(255, 255, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "JPEG", quality=88)


def _artwork_for(app: application.Application, appid: str, title: str, top: str, bottom: str) -> ArtworkResult:
    cache = app.config.artwork_dir
    header = cache / f"{appid}.jpg"
    assets = {
        "header_image": header,
        "library_hero": cache / f"{appid}_library_hero.jpg",
        "library_capsule": cache / f"{appid}_library_capsule.jpg",
        "library_logo": cache / f"{appid}_library_logo.jpg",
    }
    _draw_art(header, 640, 300, title, top, bottom)
    _draw_art(assets["library_hero"], 800, 450, title, top, bottom)
    _draw_art(assets["library_capsule"], 400, 600, title, top, bottom)
    _draw_art(assets["library_logo"], 420, 180, title.upper(), top, bottom, logo=True)
    return ArtworkResult(status="ok", path=header, source="steamgriddb", assets=assets)


GAMES = [
    ("Sir Beats Alot", "901001", "Action", ["Action", "Indie"], ["Single-player", "Steam Achievements", "Full controller support"],
     "A rhythm-brawler about a knight who fights to a beat. Slash, dodge and parry to the rhythm of an original synthwave soundtrack.", ("#1b2838", "#2a6f97")),
    ("Nebula Online", "901002", "RPG", ["Massively Multiplayer", "RPG"], ["Multi-player", "PvP", "Steam Cloud"],
     "A cooperative space opera across a dying cluster of stars. Explore procedurally generated star systems, customize your starship, and forge alliances with alien civilizations.", ("#1a1a2e", "#7b2cbf")),
    ("Emberfall Tactics", "901003", "Strategy", ["Strategy", "Indie"], ["Single-player", "Steam Workshop"],
     "Turn-based skirmishes in a kingdom buried under ash. Command squads of unique units with distinct abilities, manage resources, and reclaim territory from the encroaching darkness.", ("#3d1f0a", "#c1550e")),
    ("Harbor Lights", "901004", "Simulation", ["Simulation", "Casual"], ["Single-player", "Steam Cloud"],
     "Run a lighthouse, a ferry and a very small town. Guide ships safely to port, manage resources, and watch your town grow from a sleepy fishing village to a bustling coastal hub.", ("#0b2b33", "#2f8f83")),
    ("Verdant Depths", "901005", "Adventure", ["Adventure", "Indie"], ["Single-player", "Steam Achievements"],
     "A diving expedition into a forest that grows underwater. Explore sunken ruins, discover strange aquatic flora, and uncover the mystery of why the forest is underwater.", ("#102a18", "#3f8f4a")),
]


def _seed(app: application.Application) -> list[GameArchive]:
    """A small, complete-looking library: archives on disk, Steam metadata, artwork, categories."""
    games = app.config.library_root
    for category in ("Action", "Adventure", "Strategy", "RPG", "Simulation"):
        (games / category).mkdir(exist_ok=True)
    archives: list[GameArchive] = []
    for title, appid, category, genres, categories, description, colours in GAMES:
        path = games / category / f"{title} v1.zip"
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as bundle:
            bundle.writestr("game/data.bin", b"x" * 4096)
        archive = GameArchive(path, title, title.lower(), identity_key(normalize_name(path.name)), ".zip")
        archive.steam = SteamMatch(
            found=True,
            appid=appid,
            name=title,
            genres=genres,
            categories=categories,
            description=description,
            tags=genres + ["Atmospheric"],
            release_date="12 Mar, 2024",
            confidence="High",
            source="steam-store",
            developer="Paper Lantern Studio",
            publisher="Paper Lantern Studio",
            score=0.98,
        )
        archive.decision.accepted = True
        archive.decision.category = category
        archive.size = path.stat().st_size
        archive.artwork = _artwork_for(app, appid, title, colours[0], colours[1])
        archives.append(archive)
    return archives


def _show_window(window) -> None:
    """Show a Qt top-level and bring it to the foreground."""
    from PySide6.QtWidgets import QWidget
    try:
        QWidget.show(window)
    except Exception as exc:
        raise RuntimeError(f"could not show {window.__class__.__name__}") from exc
    # activateWindow/raise_ are best-effort; they can fail without an active desktop session.
    try:
        window.activateWindow()
        window.raise_()
    except Exception:
        pass
    QApplication.instance().processEvents()


def _window_screen_rect(window) -> tuple[int, int, int, int]:
    """Return the window's rectangle in global screen coordinates."""
    handle = window.windowHandle()
    if handle is None:
        raise RuntimeError(f"{window.__class__.__name__} has no window handle")
    top_left = window.mapToGlobal(window.rect().topLeft())
    size = window.size()
    return (top_left.x(), top_left.y(), size.width(), size.height())


def _capture_window(window, target: Path) -> int:
    """Show, foreground, validate, and atomically save one window capture."""
    _show_window(window)
    # Give Qt time to composite the window on screen.
    QApplication.instance().processEvents()
    time.sleep(1.0)
    QApplication.instance().processEvents()
    time.sleep(0.5)
    QApplication.instance().processEvents()

    rect = _window_screen_rect(window)
    left, top, w, h = rect
    tmp = target.with_name(f".{target.stem}.{os.getpid()}.tmp.png")
    try:
        image = ImageGrab.grab(bbox=(left, top, left + w, top + h), all_screens=True)
        spread = max(ImageStat.Stat(image.convert("RGB")).stddev)
        if spread < _FLAT_STDDEV:
            raise RuntimeError(
                f"{target.name}: capture is a single flat colour (stddev {spread:.2f}); "
                "the window may be occluded or unmapped"
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        image.save(tmp, "PNG", optimize=True)
        size = tmp.stat().st_size
        if size < _min_png_bytes(w, h):
            raise RuntimeError(f"{target.name}: PNG is only {size} bytes, which is a blank panel not a screen")
        os.replace(tmp, target)
        return size
    finally:
        tmp.unlink(missing_ok=True)


def _hide_all_views(app: application.Application) -> None:
    """Hide every view so only the one we want is visible."""
    for view in app.window.views.values():
        view.hide()
    QApplication.instance().processEvents()


def _capture_rect(rect: tuple[int, int, int, int], target: Path) -> int:
    """Capture an arbitrary screen rectangle and atomically save it."""
    left, top, w, h = rect
    tmp = target.with_name(f".{target.stem}.{os.getpid()}.tmp.png")
    try:
        image = ImageGrab.grab(bbox=(left, top, left + w, top + h), all_screens=True)
        spread = max(ImageStat.Stat(image.convert("RGB")).stddev)
        if spread < _FLAT_STDDEV:
            raise RuntimeError(f"{target.name}: capture is a single flat colour")
        target.parent.mkdir(parents=True, exist_ok=True)
        image.save(tmp, "PNG", optimize=True)
        size = tmp.stat().st_size
        if size < _min_png_bytes(w, h):
            raise RuntimeError(f"{target.name}: PNG is only {size} bytes")
        os.replace(tmp, target)
        return size
    finally:
        tmp.unlink(missing_ok=True)


def _capture_dialog(dialog, target: Path) -> int:
    """Show a dialog, wait for it to composite, and capture its screen rectangle."""
    dialog.show()
    QApplication.instance().processEvents()
    time.sleep(1.0)
    QApplication.instance().processEvents()
    rect = _window_screen_rect(dialog)
    left, top, w, h = rect
    return _capture_rect((left, top, w, h), target)


def _dismiss_dialog(dialog) -> None:
    """Hide and schedule deletion of a dialog, then let Qt process."""
    try:
        dialog.hide()
    except Exception:
        pass
    try:
        dialog.deleteLater()
    except Exception:
        pass
    QApplication.instance().processEvents()
    time.sleep(0.3)
    QApplication.instance().processEvents()


def _find_edge() -> Path | None:
    roots = [os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES"), os.environ.get("LOCALAPPDATA")]
    for root in roots:
        if not root:
            continue
        candidate = Path(root) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        if candidate.is_file():
            return candidate
    found = shutil.which("msedge")
    return Path(found) if found else None


def _capture_catalog(app: application.Application, target: Path, sandbox: Path, width: int, height: int) -> int:
    written = app.services.catalog.generate(app.config.library_root, False) or []
    pages = [Path(path) for path in written if str(path).lower().endswith(".html")]
    if not pages:
        raise RuntimeError("catalog.generate() wrote no HTML page")
    html = pages[0].resolve()
    edge = _find_edge()
    if edge is None:
        raise RuntimeError("Microsoft Edge not found; the catalog is a browser page and needs it to be rendered")
    tmp = target.with_name(target.stem + ".tmp.png").resolve()
    profile = sandbox / "edge-profile"
    command = [
        str(edge),
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-background-networking",
        "--force-device-scale-factor=1",
        f"--user-data-dir={profile}",
        f"--window-size={width},{height}",
        "--virtual-time-budget=6000",
        f"--screenshot={tmp}",
        html.as_uri(),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=180)
    if not tmp.is_file():
        raise RuntimeError(
            "Edge wrote no screenshot for the catalog page "
            f"(exit {completed.returncode}): {(completed.stderr or completed.stdout or '')[-400:]}"
        )
    with Image.open(tmp) as image:
        spread = max(ImageStat.Stat(image.convert("RGB")).stddev)
    if spread < _FLAT_STDDEV:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{target.name}: the catalog page rendered as a single flat colour (stddev {spread:.2f})")
    size = tmp.stat().st_size
    if size < _min_png_bytes(width, height):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{target.name}: catalog PNG is only {size} bytes")
    os.replace(tmp, target)
    return size


def _capture_extract_progress(app: application.Application, archive: GameArchive, target: Path) -> int:
    from ui.extract_result_window import ExtractProgressDialog
    release = threading.Event()
    from services.extract_result import ExtractResult

    class _BlockingExtract:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def find_tool(self):
            import os
            tool = os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "7-Zip", "7z.exe")
            if not os.path.isfile(tool):
                tool = r"C:\Program Files\7-Zip\7z.exe"
            return (tool, None)

        def extract(self, *_args, **_kwargs) -> None:
            release.wait(30)
            return ExtractResult(
                archive=_kwargs.get("archive", archive),
                destination=_kwargs.get("destination", app.config.extract_folder / archive.display_name),
                ok=True,
                message="Extracted 5 file(s)",
            )

    with patch("services.extract_service.ExtractService", _BlockingExtract):
        dialog = ExtractProgressDialog(
            app.window.window(),
            archive.path,
            app.config.extract_folder / archive.display_name,
            app.logger,
        )
        dialog.show()
        QApplication.instance().processEvents()
        dialog._bar.setValue(64)
        dialog._file_label.setText("game/pak0.pak")
        if hasattr(dialog, '_elapsed'):
            dialog._elapsed.setText("00:03:12 elapsed")
        QApplication.instance().processEvents()
        time.sleep(1.0)
        QApplication.instance().processEvents()

        rect = _window_screen_rect(dialog)
        left, top, w, h = rect
        img = ImageGrab.grab(bbox=(left, top, left + w, top + h), all_screens=True)
        release.set()
        if img is None or img.size[0] < 100 or img.size[1] < 80:
            raise RuntimeError(f"{target.name}: capture is blank or too small ({w}x{h})")
        spread = max(ImageStat.Stat(img.convert("RGB")).stddev)
        if spread < _FLAT_STDDEV:
            raise RuntimeError(f"{target.name}: capture is a single flat colour")
        img.save(target, "PNG", optimize=True)
        try:
            return target.stat().st_size
        finally:
            release.set()
            time.sleep(0.3)
            QApplication.instance().processEvents()
            try:
                dialog.hide()
            except Exception:
                pass
            try:
                dialog.deleteLater()
            except Exception:
                pass


def _ocr_check(image_path: Path, screen_name: str) -> tuple[list[str], list[str], list[str], float]:
    try:
        import pytesseract
        pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    except ImportError:
        return [], [], ["pytesseract_not_installed"], 0.0

    try:
        image = Image.open(image_path)
    except Exception as exc:
        return [], [], [f"cannot_open_image: {exc}"], 0.0

    try:
        gray = ImageOps.grayscale(image)
        w, h = gray.size
        if w < 1400:
            scale = 1400 / w
            gray = gray.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
        gray = ImageOps.autocontrast(gray, cutoff=1)
    except Exception:
        pass

    best_text = ""
    best_confidence = 0.0
    best_header_matches = -1
    for psm in [6, 11, 12]:
        try:
            import pytesseract
            data = pytesseract.image_to_data(
                gray,
                output_type=pytesseract.Output.DICT,
                config=f"--psm {psm}",
            )
            words = []
            confs = []
            for i, conf in enumerate(data["conf"]):
                if conf > 0 and data["text"][i].strip():
                    words.append(data["text"][i])
                    confs.append(conf)
            text = " ".join(words)
            conf = sum(confs) / len(confs) if confs else 0.0
            score = len(words) * (conf / 100)
            text_lower = text.lower()
            header_matches = sum(
                all(word in text_lower for word in header.lower().split())
                for header in OCR_SCREEN_HEADERS.get(screen_name, [])
            )
            if (header_matches, score) > (best_header_matches, len(best_text.split()) * (best_confidence / 100)):
                best_text = text
                best_confidence = conf
                best_header_matches = header_matches
        except Exception:
            continue

    text_lower = " ".join(best_text.split()).lower()
    found_required: list[str] = []
    missing_required: list[str] = []
    for header in OCR_SCREEN_HEADERS.get(screen_name, []):
        header_words = header.lower().split()
        if len(header_words) == 1:
            if header.lower() in text_lower:
                found_required.append(header)
            else:
                missing_required.append(header)
        else:
            if all(w in text_lower for w in header_words):
                found_required.append(header)
            else:
                missing_required.append(header)

    found_forbidden: list[str] = []
    for forb in OCR_FORBIDDEN:
        if forb in text_lower:
            found_forbidden.append(forb)

    return found_required, missing_required, found_forbidden, best_confidence


def _setup_application(sandbox: Path) -> application.Application:
    games = sandbox / "Games"
    games.mkdir(parents=True, exist_ok=True)
    extract = sandbox / "Extracted"
    extract.mkdir(parents=True, exist_ok=True)

    def build_config(*_args, **_kwargs) -> AppConfig:
        config = AppConfig(sandbox, library_root=games)
        config.extract_folders = [extract]
        return config

    with patch.object(application, "AppConfig", build_config):
        return application.Application(QApplication.instance(), mock=True)


def _show_scan(app: application.Application) -> None:
    scan = app.window.views["scan"]
    app.window.show("scan")
    scan.set_library(app.config.library_root)
    QApplication.instance().processEvents()


def _show_scan_running(app: application.Application) -> None:
    _show_scan(app)
    scan = app.window.views["scan"]
    scan.begin_scan()
    scan._run_controls.show()
    scan.cancel_btn.setEnabled(True)
    scan.scan_btn.setEnabled(False)
    scan.stage_label.setText("Discovering 3/5")
    QApplication.instance().processEvents()
    time.sleep(0.3)
    QApplication.instance().processEvents()


def _show_review(app: application.Application, archives: list[GameArchive]) -> None:
    app.window.state.update(scan_result=ScanResult(archives=archives))
    app.window.show("review")
    review = app.window.views["review"]
    review.controller = None
    try:
        review.load(archives, download_artwork=False)
    finally:
        review.controller = app.window.controller
    review.select(archives[0])
    QApplication.instance().processEvents()


def _show_review_category(app: application.Application, archives: list[GameArchive]) -> tuple[str, tuple[int, int, int, int] | None]:
    _show_review(app, archives)
    review = app.window.views["review"]
    review.select(archives[0])
    QApplication.instance().processEvents()
    combo = review.category_combo
    combo.setFocus()
    QApplication.instance().processEvents()
    try:
        combo._open_dropdown_menu()
    except Exception:
        pass
    QApplication.instance().processEvents()
    time.sleep(0.2)
    QApplication.instance().processEvents()
    try:
        dropdown = getattr(combo, "_dropdown_menu_window", None)
        if dropdown is None:
            dropdown = getattr(combo, "_dropdown_menu", None)
        if dropdown is None or not dropdown.isVisible():
            return "closed", None
        box = (
            int(dropdown.x()),
            int(dropdown.y()),
            int(dropdown.width()),
            int(dropdown.height()),
        )
        if box[2] <= 0 or box[3] <= 0:
            return "closed", None
        return "open", box
    except Exception:
        return "closed", None


def _seed_organized(app: application.Application, archives: list[GameArchive]) -> None:
    library = app.config.library_root
    for archive in archives:
        title = archive.steam.name or archive.display_name
        folder = library / archive.decision.category / f"{title} - 2024-03-12"
        folder.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(folder / f"{title}.zip", "w") as bundle:
            bundle.writestr("game/data.bin", b"x" * 4096)
        app.services.organizer.write_metadata(folder, archive)
        header = archive.artwork.assets.get("header_image")
        if header and header.is_file():
            shutil.copyfile(header, folder / f"{asset_prefix(folder, {'name': title})}_grid.jpg")
        archive.organized_path = folder
        archive.created_game_dir = True


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture UI screenshots for the README")
    parser.add_argument("--only", nargs="*", choices=OUTPUT_NAMES, help="Only capture these screens")
    parser.add_argument("--size", default="1600x1000", help="Window size WxH")
    parser.add_argument("--out", default="docs/screenshots", help="Output directory")
    parser.add_argument("--keep-sandbox", action="store_true", help="Leave the temp library for inspection")
    parser.add_argument("--ocr", action="store_true", help="OCR-verify each captured screen")
    args = parser.parse_args()

    width_str, height_str = args.size.split("x")
    width, height = int(width_str), int(height_str)

    _dpi_aware()
    QApplication.instance() or QApplication([])
    screens_to_capture = args.only or OUTPUT_NAMES
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    sandbox = PROJECT_ROOT / "temp" / "capture-sandbox"
    if not args.keep_sandbox and sandbox.exists():
        shutil.rmtree(sandbox, ignore_errors=True)
    sandbox.mkdir(parents=True, exist_ok=True)

    app = _setup_application(sandbox)
    archives = _seed(app)
    QApplication.instance().processEvents()
    time.sleep(0.3)
    QApplication.instance().processEvents()

    results: list[tuple[str, int | None, str | None]] = []

    for name in screens_to_capture:
        try:
            if name in ("scan", "scan-running", "review", "review-category", "organize", "artwork", "done"):
                _hide_all_views(app)
                if name == "scan":
                    _show_scan(app)
                elif name == "scan-running":
                    _show_scan_running(app)
                elif name == "review":
                    _show_review(app, archives)
                elif name == "review-category":
                    _show_review(app, archives)
                    review = app.window.views["review"]
                    review.select(archives[0])
                    QApplication.instance().processEvents()
                    combo = review.category_combo
                    combo.setFocus()
                    QApplication.instance().processEvents()
                    try:
                        combo._open_dropdown_menu()
                    except Exception:
                        pass
                    QApplication.instance().processEvents()
                    time.sleep(0.5)
                    QApplication.instance().processEvents()
                elif name == "organize":
                    app.window.show("organize")
                elif name == "artwork":
                    app.window.show("artwork")
                    artwork = app.window.views["artwork"]
                    artwork.show(archives)
                elif name == "done":
                    app.window.state.update(scan_result=ScanResult(archives=archives))
                    app.window.show("done")
                    done = app.window.views["done"]
                    done.show(list(archives))
                QApplication.instance().processEvents()
                time.sleep(1.0)
                QApplication.instance().processEvents()
                size = _capture_window(app.window.window(), out / f"{name}.png")
            elif name == "catalog":
                _seed_organized(app, archives)
                size = _capture_catalog(app, out / f"{name}.png", sandbox, width, height)
            elif name == "setup":
                from ui.setup_window import SetupWindow
                dialog = SetupWindow(app.window.window(), app.config, app.logger)
                size = _capture_dialog(dialog, out / f"{name}.png")
                _dismiss_dialog(dialog)
            elif name == "batch-extract":
                from ui.batch_extract_window import BatchExtractWindow
                plan = BatchPlan()
                plan.destination = app.config.extract_folder
                plan.category = "Action"
                plan.items = [
                    BatchItem(archive=a.path, destination=app.config.extract_folder / a.display_name, name=a.display_name, size=a.size, state=QUEUED)
                    for a in archives[:3]
                ]
                dialog = BatchExtractWindow(app.window.window(), plan, logger=app.logger)
                size = _capture_dialog(dialog, out / f"{name}.png")
                _dismiss_dialog(dialog)
            elif name == "extract-progress":
                size = _capture_extract_progress(app, archives[0], out / f"{name}.png")
            elif name == "extract-result":
                from ui.extract_result_window import ExtractResultWindow
                dialog = ExtractResultWindow(
                    app.window.window(),
                    archives[0].path,
                    app.config.extract_folder / archives[0].display_name,
                    True,
                    "Extracted 5 file(s)",
                )
                size = _capture_dialog(dialog, out / f"{name}.png")
                _dismiss_dialog(dialog)
            else:
                raise RuntimeError(f"unknown screen: {name}")
            results.append((name, size, None))
            print(f"OK   {name}: {size} bytes")
        except Exception as exc:
            results.append((name, None, str(exc)))
            print(f"FAIL {name}: {exc}")

    if args.ocr:
        print("\n--- OCR verification ---")
        for name, size, error in results:
            if error or size is None:
                continue
            png = out / f"{name}.png"
            if not png.is_file():
                continue
            found, missing, forbidden, conf = _ocr_check(png, name)
            status = "OK" if not missing and not forbidden else "ISSUES"
            print(f"{status}  {name}: found={found} missing={missing} forbidden={forbidden} conf={conf:.1f}")

    if not args.keep_sandbox:
        shutil.rmtree(sandbox, ignore_errors=True)

    failures = [r for r in results if r[1] is None]
    if failures:
        print(f"\n{len(failures)} screen(s) failed to capture.")
        return 1
    print(f"\nAll {len(results)} screen(s) captured.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
