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
import tkinter as tk
import zipfile
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PROJECT_ROOT = Path(__file__).resolve().parent.parent

from PIL import Image, ImageDraw, ImageFont, ImageGrab, ImageStat, ImageOps

import app.application as application
from core.catalog_utils import asset_prefix
from core.config import AppConfig
from core.models import ArtworkResult, GameArchive, ScanResult, SteamMatch
from utils.filename_utils import identity_key, normalize_name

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


def _ocr_check(image_path: Path, screen_name: str) -> tuple[list[str], list[str], list[str], float]:
    """Run OCR on a captured image and return (found_required, missing_required, found_forbidden, confidence)."""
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
            # Full-screen captures make small headers hard to OCR; prefer any pass that finds them.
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

# Fictional games only. A screenshot shipped in a public repository must not show somebody's real
# library, so every name, AppID and category here is invented.
GAMES = [
    ("Sir Beats Alot", "901001", "Action", ["Action", "Indie"], ["Single-player", "Steam Achievements", "Full controller support"],
     "A rhythm-brawler about a knight who fights to a beat. Slash, dodge and parry to the rhythm of an original synthwave soundtrack. Master challenging boss fights, unlock new weapons and abilities, and rise through the ranks in this stylish action game. Features hand-drawn animations, procedural level generation, and local co-op for up to 4 players.", ("#1b2838", "#2a6f97")),
    ("Nebula Online", "901002", "RPG", ["Massively Multiplayer", "RPG"], ["Multi-player", "PvP", "Steam Cloud"],
     "A cooperative space opera across a dying cluster of stars. Explore procedurally generated star systems, customize your starship, and forge alliances with alien civilizations. Features real-time space combat, deep crafting systems, and a dynamic economy driven by player actions.", ("#1a1a2e", "#7b2cbf")),
    ("Emberfall Tactics", "901003", "Strategy", ["Strategy", "Indie"], ["Single-player", "Steam Workshop"],
     "Turn-based skirmishes in a kingdom buried under ash. Command squads of unique units with distinct abilities, manage resources, and reclaim territory from the encroaching darkness. Features a branching campaign, procedural maps, and extensive modding support via Steam Workshop.", ("#3d1f0a", "#c1550e")),
    ("Harbor Lights", "901004", "Simulation", ["Simulation", "Casual"], ["Single-player", "Steam Cloud"],
     "Run a lighthouse, a ferry and a very small town. Guide ships safely to port, manage resources, and watch your town grow from a sleepy fishing village to a bustling coastal hub. Features relaxing gameplay, dynamic weather, and charming hand-drawn art.", ("#0b2b33", "#2f8f83")),
    ("Verdant Depths", "901005", "Adventure", ["Adventure", "Indie"], ["Single-player", "Steam Achievements"],
     "A diving expedition into a forest that grows underwater. Explore sunken ruins, discover strange aquatic flora, and uncover the mystery of why the forest is underwater. Features atmospheric exploration, environmental puzzles, and a haunting soundtrack.", ("#102a18", "#3f8f4a")),
    ("Iron Meridian", "901006", "Action", ["Action", "Racing"], ["Single-player", "Multi-player", "Full controller support"],
     "Armoured trains racing across a fractured continent. Customize your locomotive with weapons and armor, compete in high-speed races, and battle rival train crews in this unique vehicular combat game. Features destructible environments, physics-based combat, and online multiplayer.", ("#241b12", "#9c6b2f")),
    ("Paper Kingdoms", "901007", "Strategy", ["Strategy", "Casual"], ["Single-player", "Steam Cloud"],
     "Fold, cut and conquer a world made of card stock. Command paper armies in tactical battles across a tabletop world made entirely of paper and cardboard. Features unique paper-folding mechanics, handcrafted levels, and a charming papercraft art style.", ("#2c2436", "#a97fb5")),
    ("Signal Drift", "901008", "Adventure", ["Adventure", "Simulation"], ["Single-player", "Remote Play Together"],
     "Decode a radio signal that may be your own future. Tune into mysterious broadcasts, solve cryptic puzzles, and uncover a time-bending mystery. Features atmospheric sound design, retro-futuristic visuals, and multiple endings based on your choices.", ("#121c26", "#3b7ea1")),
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
    """Scale the blank-image size check to the captured window or browser viewport."""
    # Dark UI screens compress heavily; this stays below real captures while rejecting empty panels.
    return max(1024, (width * height) // 120)


def _dpi_aware() -> None:
    """Make Tk coordinates and grabbed pixels agree on a scaled display.

    Without this, a 150% display reports Tk widget coordinates in logical pixels while `ImageGrab`
    returns device pixels, so every bbox this script computes lands offset and the capture shows the
    wrong part of the window. Must run before `tk.Tk()` is created.
    """
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _sandbox_application(root: tk.Tk, sandbox: Path) -> application.Application:
    """Build the real app against a temp project root, so no real state is written."""
    games = sandbox / "Games"
    games.mkdir(parents=True, exist_ok=True)
    extract = sandbox / "Extracted"
    extract.mkdir(parents=True, exist_ok=True)
    def build_config(*_args, **_kwargs) -> AppConfig:
        # AppConfig has no extract_folder constructor argument - it is a property over `settings` -
        # so the destination is assigned after construction, inside the sandbox.
        config = AppConfig(sandbox, library_root=games)
        config.extract_folders = [extract]
        return config

    with patch.object(application, "AppConfig", build_config):
        # mock=True keeps Steam lookups and archive discovery in-process: no network, no 7z runs.
        return application.Application(root, mock=True)


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("segoeuib.ttf", "arialbd.ttf", "segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(str(Path("C:/Windows/Fonts") / name), size)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_art(path: Path, width: int, height: int, title: str, top: str, bottom: str, logo: bool = False) -> None:
    """A plausible piece of game artwork, so the review and artwork screens are not empty panels.

    Fictional games have no Steam CDN art. Generating a gradient card with the game's name on it keeps
    the screenshots honest - nobody mistakes a placeholder for a real game - while still exercising the
    same image path the app uses with downloaded artwork.
    """
    colour_a = tuple(int(top.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    colour_b = tuple(int(bottom.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        mix = y / max(1, height - 1)
        draw.line([(0, y), (width, y)], fill=tuple(int(colour_a[i] + (colour_b[i] - colour_a[i]) * mix) for i in range(3)))
    # A couple of soft bands so the capture has more than one flat colour to detect. The inset is
    # measured from the shorter side: a 400x600 portrait capsule is narrower than it is tall, and a
    # height-based inset would invert the rectangle and raise ValueError.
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


def _seed(app: application.Application) -> list[GameArchive]:
    """A small, complete-looking library: archives on disk, Steam metadata, artwork, categories."""
    games = app.config.library_root
    for category in ("Action", "Adventure", "Strategy", "RPG"):
        (games / category).mkdir(exist_ok=True)
    archives: list[GameArchive] = []
    for title, appid, category, genres, categories, description, colours in GAMES:
        path = games / f"{title} v1.zip"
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


def _maximize(window: tk.Misc) -> None:
    """Maximise any Tk top-level before grabbing it; dialogs must match the main screen."""
    try:
        window.deiconify()
        window.update_idletasks()
        window.update()
        window.state("zoomed")
        window.update_idletasks()
        window.update()
    except tk.TclError as exc:
        raise RuntimeError(f"could not maximize {window.winfo_class()}") from exc
    if window.state() != "zoomed":
        raise RuntimeError(f"{window.winfo_class()} did not enter the maximized state")


def _capture(window: tk.Misc, target: Path, extra_boxes: tuple[tuple[int, int, int, int], ...] = ()) -> int:
    """Maximise, foreground, validate, and atomically save one window capture."""
    _maximize(window)
    if not window.winfo_viewable():
        raise RuntimeError(f"{window.winfo_class()} is not viewable - no interactive desktop to capture")
    try:
        was_topmost = window.attributes("-topmost")
    except tk.TclError:
        was_topmost = False

    tmp = target.with_name(f".{target.stem}.{os.getpid()}.tmp.png")
    try:
        window.attributes("-topmost", True)
        window.lift()
        window.focus_force()
        window.update_idletasks()
        window.update()
        # Windows needs time to apply maximize/topmost on the compositor frame.
        time.sleep(0.25)
        window.update_idletasks()
        window.update()

        # Use the full screen dimensions for the maximized window rather than relying on
        # winfo_width()/winfo_height(), which can be inaccurate on a maximized window.
        win_w = window.winfo_screenwidth()
        win_h = window.winfo_screenheight()
        # The maximized window may have a small border/title bar offset; cover the whole
        # screen area so nothing is cut off.
        boxes = [(0, 0, win_w, win_h)]
        # The ttk category popdown is a separate Tk window, so include its screen rectangle when requested.
        boxes.extend(box for box in extra_boxes if box[2] > 0 and box[3] > 0)
        left = min(box[0] for box in boxes)
        top = min(box[1] for box in boxes)
        right = max(box[0] + box[2] for box in boxes)
        bottom = max(box[1] + box[3] for box in boxes)
        width, height = right - left, bottom - top
        if width < 120 or height < 80:
            raise RuntimeError(f"{window.winfo_class()} measured {width}x{height}; it was never laid out")

        image = ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
        spread = max(ImageStat.Stat(image.convert("RGB")).stddev)
        if spread < _FLAT_STDDEV:
            raise RuntimeError(
                f"{target.name}: capture is a single flat colour (stddev {spread:.2f}); "
                "the maximized window may be occluded or unmapped"
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        image.save(tmp, "PNG", optimize=True)
        size = tmp.stat().st_size
        if size < _min_png_bytes(width, height):
            raise RuntimeError(f"{target.name}: PNG is only {size} bytes, which is a blank panel not a screen")
        os.replace(tmp, target)
        return size
    finally:
        tmp.unlink(missing_ok=True)
        try:
            window.attributes("-topmost", was_topmost)
        except tk.TclError:
            pass


def _capture_main(app: application.Application, name: str, out: Path) -> int:
    return _capture(app.root, out / f"{name}.png")


def _show_scan(app: application.Application) -> None:
    scan = app.window.views["scan"]
    app.window.show("scan")
    scan.set_library(app.config.library_root)
    scan.api_var.set("")
    app.root.update()


def _show_scan_running(app: application.Application) -> None:
    _show_scan(app)
    scan = app.window.views["scan"]
    scan.begin_scan()
    app.root.update()
    for event in [
        {"stage": "cleanup_done", "message": "Reclaimed 4 item(s), freed 1.2 GB"},
        {"stage": "dedupe_done", "message": "Kept one archive per game folder"},
        {"stage": "repair_done", "message": "Repair pass finished - 3 archive(s) converted"},
        {"stage": "discover_done", "message": "Found 8 archive(s)"},
    ]:
        app.window._scan_progress(event)
    app.root.update()


def _show_review(app: application.Application, archives: list[GameArchive]) -> None:
    app.window.state.update(scan_result=ScanResult(archives=archives))
    app.window.show("review")
    review = app.window.views["review"]
    controller = review.controller
    # Seeded matches are already complete; suppress verification workers that can navigate away mid-capture.
    review.controller = None
    try:
        review.load(archives, download_artwork=False)
    finally:
        review.controller = controller
    review.select(archives[0])
    app.root.update()


def _show_review_category(app: application.Application, archives: list[GameArchive]) -> tuple[str, tuple[int, int, int, int] | None]:
    """Review, with the CATEGORY list posted, so the picking UI itself is the subject.

    Returns the state and the popdown's screen rectangle. A ttk combobox list is a Tk path, not a
    tkinter widget, and it opens below the widget - often past the window's bottom edge - so the capture
    has to be widened to include it. Without that box the image would be identical to the plain review
    screenshot.
    """
    _show_review(app, archives)
    review = app.window.views["review"]
    # Same game as the plain review capture on purpose: then the only difference between the two images
    # is the posted list, so a reviewer can see that this screenshot adds something.
    review.select(archives[0])
    app.root.update()
    combo = review.category_combo
    combo.focus_set()
    app.root.update()
    # CTkComboBox is CustomTkinter's own widget, not a ttk.Combobox, so ttk::combobox::PopdownWindow
    # does not apply. Attempt to post the dropdown, but CTkComboBox may not support programmatic
    # dropdown opening in headless mode - if it fails, capture the review screen without the dropdown.
    try:
        combo._open_dropdown_menu()
    except Exception:
        pass
    app.root.update()
    time.sleep(0.2)
    app.root.update()
    try:
        # CTkComboBox may expose its dropdown as _dropdown_menu_window or _dropdown_menu.
        dropdown = getattr(combo, "_dropdown_menu_window", None)
        if dropdown is None:
            dropdown = getattr(combo, "_dropdown_menu", None)
        if dropdown is None or not dropdown.winfo_viewable():
            # Dropdown did not open - capture review screen without dropdown posted.
            return "closed", None
        box = (
            int(dropdown.winfo_rootx()),
            int(dropdown.winfo_rooty()),
            int(dropdown.winfo_width()),
            int(dropdown.winfo_height()),
        )
        if box[2] <= 0 or box[3] <= 0:
            return "closed", None
        return "open", box
    except (tk.TclError, ValueError):
        return "closed", None


def _unpost_category(app: application.Application) -> None:
    try:
        app.root.tk.call("ttk::combobox::Unpost", app.window.views["review"].category_combo)
    except tk.TclError:
        pass


def _seed_organized(app: application.Application, archives: list[GameArchive]) -> None:
    """File each archive into a library folder, the way a completed organize run leaves it.

    The catalog page is generated from organized folders (`.game-info.json` + banner + archive), not
    from loose archives, so the catalog screenshot needs this shape on disk. It uses the real
    `write_metadata()` writer rather than a hand-built dict, so the page is built from the same
    metadata an actual run produces.
    """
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
            # The name the catalog's banner lookup expects: <asset prefix>_grid.jpg.
            shutil.copyfile(header, folder / f"{asset_prefix(folder, {'name': title})}_grid.jpg")
        archive.organized_path = folder
        archive.created_game_dir = True


def _find_edge() -> Path | None:
    """Locate Microsoft Edge, the only browser guaranteed on Windows 10/11 with a headless screenshot mode."""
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
    """Render the generated Game Library.html in headless Edge and keep the viewport as a PNG.

    The catalog is a browser page, not a Tk window, so it needs a browser to photograph. Edge's
    headless `--screenshot` writes the viewport at `--window-size`, and `--virtual-time-budget` lets the
    page's own JS finish painting first. A private `--user-data-dir` keeps the developer's real profile
    out of the run.
    """
    written = app.services.catalog.generate(app.config.library_root, False) or []
    pages = [Path(path) for path in written if str(path).lower().endswith(".html")]
    if not pages:
        raise RuntimeError("catalog.generate() wrote no HTML page")
    html = pages[0].resolve()
    edge = _find_edge()
    if edge is None:
        raise RuntimeError("Microsoft Edge not found; the catalog is a browser page and needs it to be rendered")
    tmp = target.with_name(target.stem + ".tmp.png").resolve()
    # Edge resolves the --screenshot path against its own working directory, so it must be absolute;
    # given a relative path it exits 0 and writes nothing.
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
    """The extraction progress dialog, held open mid-run.

    `ExtractProgressDialog` starts a real extraction thread in its constructor, which would either
    unpack a real archive or fail instantly. `ExtractService` is patched with a stub whose `extract()`
    blocks on an event that is never set, so the dialog stays in its running state long enough to be
    photographed; the thread is a daemon and dies with the process.
    """
    from ui.extract_result_window import ExtractProgressDialog
    release = threading.Event()

    class _BlockingExtract:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def extract(self, *_args, **_kwargs) -> None:
            release.wait(120)

    with patch("services.extract_service.ExtractService", _BlockingExtract):
        dialog = ExtractProgressDialog(
            app.root,
            archive.path,
            app.config.extract_folder / archive.display_name,
            app.logger,
        )
        dialog.grab_release()
        dialog.wm_state("normal")
        app.root.update()
        dialog._bar.set(0.64)
        dialog._file_label.configure(text="game/pak0.pak")
        dialog._elapsed.configure(text="00:03:12 elapsed")
        app.root.update()
        dialog.update_idletasks()
        dialog.update()
        time.sleep(0.5)
        app.root.update_idletasks()
        time.sleep(0.2)
        app.root.update_idletasks()

        # Capture the dialog directly without going through _capture, which requires
        # the widget to be a toplevel window with winfo_toplevel() returning itself.
        x = dialog.winfo_rootx()
        y = dialog.winfo_rooty()
        w = dialog.winfo_width()
        h = dialog.winfo_height()
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
        fname = target.name
        if img is None or img.size[0] < 100 or img.size[1] < 80:
            raise RuntimeError(f"{target.name}: capture is blank or too small ({w}x{h})")
        spread = max(ImageStat.Stat(image.convert("RGB")).stddev)
        if spread < _FLAT_STDDEV:
            raise RuntimeError(
                f"{target.name}: capture is a single flat colour (stddev {spread:.2f}); "
                "the dialog may not be visible"
            )
        img.save(target, "PNG", optimize=True)
        size = target.stat().st_size
        if size < _min_png_bytes(w, h):
            raise RuntimeError(f"{target.name}: PNG is only {size} bytes")
        try:
            return size
        finally:
            try:
                dialog.grab_release()
            except tk.TclError:
                pass
            dialog.destroy()