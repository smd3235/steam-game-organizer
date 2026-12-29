"""Extracted from steam_game_organizer.py.

    main was moved here during a module split so the original file
    stays under the size threshold. Import it from here instead of defining it
    inline.
"""

from pathlib import Path
import argparse
from core.constants import APP_NAME, ENTRY_POINT
from core.config import AppConfig
from core.logger import AppLogger
from core.state import StateStore
from debug.diagnostics import Diagnostics
from services.setup_service import SetupService
from steam_game_organizer import _extract_to_disk
from steam_game_organizer import _needs_setup
from steam_game_organizer import _open_setup
from utils.filename_utils import normalize_name
from core.safe_folder_name import safe_folder_name


def _audit_archive_names(library_root, logger):
    r"""Walk every archive in the library root and rename any whose filename still carries
    version stamps, dots, or release-group tags (e.g. Farm.Factory.Simulator.v2026.12.22.7z
    → Farm Factory Simulator.7z).

    Also corrects any archive whose filename does not match its parent game folder so both
    share the same name (e.g. Adventure\Denizen - 2026-10-09\Denizen.Wrong.Name.7z →
    Denizen - 2026-10-09.7z). Launch dates in filenames are preserved — only release-group
    tags and version stamps are stripped, never the date.

    Runs once at startup so already-organized archives are corrected without waiting for
    a re-extract. Best-effort: a rename that fails (locked file, target exists, permissions)
    is logged and skipped, never blocking the app from opening.
    """
    if not library_root or not library_root.is_dir():
        return
    renamed = 0
    skipped = 0
    for archive in sorted(library_root.rglob("*")):
        if not archive.is_file():
            continue
        if archive.suffix.lower() not in {".zip", ".rar", ".7z", ".iso"}:
            continue
        parent = archive.parent
        if parent == library_root:
            # Archive sits directly on the library root: clean its name using normalize_name
            # (strips dots, release-group tags, version stamps — dates included because there's
            # no parent folder to carry the date).
            clean_leaf = safe_folder_name(normalize_name(archive.stem)) + archive.suffix
            if clean_leaf == archive.name:
                continue
            target = archive.with_name(clean_leaf)
            if target.exists():
                logger.info("ARCHIVE_AUDIT", f"SKIP target_exists archive=[{archive.name}] target=[{clean_leaf}]")
                skipped += 1
                continue
            try:
                archive.rename(target)
                logger.info("ARCHIVE_AUDIT", f"RENAMED archive=[{archive.name}] -> [{clean_leaf}]")
                renamed += 1
            except OSError as exc:
                logger.warning("ARCHIVE_AUDIT", f"RENAME_FAILED archive=[{archive.name}] error=[{type(exc).__name__}: {exc}]")
                skipped += 1
            continue
        # Archive lives inside a game folder: its stem should match the folder name exactly
        # (e.g. Denizen - 2026-10-09.7z inside Denizen - 2026-10-09/). Launch dates are kept.
        if archive.stem == parent.name:
            continue
        target = archive.with_name(parent.name + archive.suffix)
        if target.exists():
            logger.info("ARCHIVE_AUDIT", f"SKIP target_exists archive=[{archive.name}] target=[{parent.name + archive.suffix}]")
            skipped += 1
            continue
        try:
            archive.rename(target)
            logger.info("ARCHIVE_AUDIT", f"RENAMED archive=[{archive.name}] -> [{parent.name + archive.suffix}]")
            renamed += 1
        except OSError as exc:
            logger.warning("ARCHIVE_AUDIT", f"RENAME_FAILED archive=[{archive.name}] error=[{type(exc).__name__}: {exc}]")
            skipped += 1
    if renamed or skipped:
        logger.info("ARCHIVE_AUDIT", f"DONE renamed={renamed} skipped={skipped}")


def main():
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--mock", action="store_true", help="Run deterministic mock data; no real library changes")
    parser.add_argument("--diagnostics", action="store_true")
    parser.add_argument("--health", action="store_true")
    parser.add_argument("--version", action="store_true")
    parser.add_argument(
        "--uri", nargs="?", const="", default=None,
        help="Handle a steamgameorganizer:// link. Empty means launch the GUI, so one desktop "
             "entry can serve both the menu and the protocol handler")
    parser.add_argument("--extract", help="Extract an archive to the extract folder, then exit")
    parser.add_argument("--setup", action="store_true", help="Open the setup wizard: set the game library, app folder and extract folder for this PC, then exit")
    parser.add_argument("--dest", help="Destination folder for --extract (default: the extract folder)")
    parser.add_argument("--zip-password", default="", help="Password for an encrypted .zip or .rar")
    args = parser.parse_args()
    if args.version:
        print(APP_NAME)
        return 0
    # Resolve the project root so logs, config and cache always land in the same
    # place whether running from source or the frozen exe. Always search upward
    # from the entry point's directory for steam_game_organizer.py itself: that
    # directory is the project root, and every path the app writes (config/,
    # cache/, logs/, debug/) goes beneath it. On a borrowed HD the drive letter
    # changes but the directory layout does not.
    exe_dir = Path(__file__).resolve().parent
    root_path = exe_dir
    for candidate in [exe_dir] + list(exe_dir.parents):
        if (candidate / "steam_game_organizer.py").is_file():
            root_path = candidate
            break
    else:
        # steam_game_organizer.py was not found anywhere up the tree — fall back
        # to the entry point's own directory rather than silently writing state
        # to an unrelated drive root.
        root_path = exe_dir
    headless = args.version or args.diagnostics or args.health or args.uri is not None or args.extract
    # For headless invocations (URI handlers, diagnostics, etc.), reuse the most recent log file
    # instead of creating a new timestamped one, so all logs from a session go to the same file.
    log_file = None
    if headless:
        log_dir = root_path / "logs"
        if log_dir.is_dir():
            recent = sorted(log_dir.glob("organizer-*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
            if recent:
                log_file = recent[0]
    config = AppConfig(root_path, log_file=log_file)
    config.mock_mode = args.mock
    config.ensure_directories()
    logger_kwargs = {"console": True} if headless else {}
    logger = AppLogger(config.log_file, **logger_kwargs)
    logger.install_excepthook()
    if args.diagnostics:
        print(Diagnostics(config, StateStore(), logger).report())
        return 0
    if args.health:
        print(Diagnostics(config, StateStore(), logger).health_text())
        return 0
    # The URI handler opens a result dialog for single extracts and the batch window for batch
    # extracts, so it needs Tk. It is kept before the main GUI launch so a protocol-handler click
    # from the catalog shows feedback without first drawing the full application window.
    if args.uri is not None and args.uri:
        # Imported here rather than at module scope: core.handle_uri imports core.handle_batch_uri,
        # which imports steam_game_organizer, which imports this module at the bottom. A module-level
        # import closed that loop, so `import core.handle_uri` on its own raised "cannot import name
        # '_handle_uri' from partially initialized module". The import is one per process either way.
        from core.handle_uri import _handle_uri

        return _handle_uri(args.uri, config, logger)
    if args.extract:
        return _extract_to_disk(args, config, logger)
    # The setup wizard is the one path that opens a window without a main window, and it is
    # the first-run path on a PC where the protocol handler is not registered yet - which is
    # exactly when the catalog's own setup button cannot be clicked.
    if args.setup:
        return _open_setup(config, logger)
    # A copied folder has never been configured: settings.json does not exist, and the default
    # library root is a path that is not there. Opening the GUI on that would put the reader in
    # the Scan screen looking at an empty folder with no indication of what to do, so the
    # wizard opens first. It is a Toplevel-free window of its own and exits when closed; the
    # reader then relaunches and the app opens normally.
    # wizard opens first. When the save succeeds the app hands off to the main
    # window without an extra launch; if the reader dismissed it without saving,
    # the wizard's 0 return keeps the app in setup mode until a save succeeds.
    needed_setup = _needs_setup(config)
    setup_result = _open_setup(config, logger) if needed_setup else None
    if setup_result is not None:
        return setup_result
    if needed_setup:
        try:
            from services.catalog_service import CatalogService

            CatalogService(logger, extract_folders=config.extract_folders).generate(config.library_root)
        except Exception as exc:
            logger.warning("SETUP", f"CATALOG_REGEN_FAILED error={type(exc).__name__}: {exc}")
    try:
        from PySide6.QtWidgets import QApplication
        from app.application import Application
    except ModuleNotFoundError as exc:
        if exc.name == "PySide6":
            parser.error("PySide6 is required for the GUI. Run 'pip install PySide6'.")
        raise
    app = QApplication.instance() or QApplication([])
    _ensure_handler_registered(config, logger)
    _audit_archive_names(config.library_root, logger)
    return Application(app, args.mock, config=config).run()


def _ensure_handler_registered(config, logger):
    """Register the steamgameorganizer:// handler on startup if it is not registered.

    Settings can be saved (and the wizard can report "all paths configured") while the
    registration itself silently failed, which left every Extract/Open/Play button in the
    catalog as a dead link. Self-healing here means a fresh PC gets working protocol links
    on the first launch without the user having to run the setup wizard or the installer by hand.

    A registration that exists but points at a path that no longer exists (the app was moved
    to a different folder, or the registry was written from another checkout) is treated the
    same as no registration: the handler is re-registered against this checkout's entry point
    so every Extract/Open/Play button in the catalog works again.
    """
    import sys

    setup = SetupService(logger)
    registered = setup._registered()
    if registered:
        # _registered() only answers "is there a command value?" — not whether the path it
        # names still exists. Parse the executable from the first quoted segment and refuse
        # a stale registration whose executable has disappeared.
        exe_path = _exe_from_command(registered)
        if exe_path and Path(exe_path).is_file():
            return
    entry = config.project_root / ENTRY_POINT
    if not entry.is_file():
        entry = config.project_root / ENTRY_POINT.replace(".py", ".exe")
    try:
        setup._register(sys.executable, entry)
    except OSError as exc:
        # Best effort: registration failing must not keep the app from opening.
        logger.warning("HANDLER", f"AUTO_REGISTER_FAILED error={type(exc).__name__}")


def _exe_from_command(command: str) -> str:
    """Extract the executable path from a protocol-handler command value.

    Windows stores the command as `"C:\\path\\to\\python.exe" "C:\\path\\to\\entry.py" --uri "%1"`.
    The first quoted segment is the interpreter/executable. Return it stripped of quotes,
    or "" when nothing can be parsed.
    """
    command = command.strip()
    if not command or command[0] != '"':
        return ""
    end = command.find('"', 1)
    if end < 0:
        return ""
    return command[1:end]
