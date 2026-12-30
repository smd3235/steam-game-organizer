"""Extracted from steam_game_organizer.py.

    _handle_uri was moved here during a module split so the original file
    stays under the size threshold. Import it from here instead of defining it
    inline.
"""

import threading
from pathlib import Path

from core.constants import APP_NAME
from core.handle_batch_uri import _handle_batch_uri
from core.handle_multi_uri import _handle_multi_uri
from core.handle_open_folder_uri import _handle_open_folder_uri
from core.handle_pick_launcher_uri import _handle_pick_launcher_uri
from steam_game_organizer import _cancel_job
from steam_game_organizer import _handle_mark_installed_uri
from steam_game_organizer import _handle_open_extracted_uri
from steam_game_organizer import _handle_play_uri
from steam_game_organizer import _open_setup


def _handle_uri(uri, config, logger):
    """Entry point for a steamgameorganizer:// link. Returns a process exit code.

    A single extract shows a small result dialog so the reader can see what happened; a batch
    extract shows the progress window. A refusal shows nothing on screen - the message is printed
    to stdout for the brief console the browser opens - because there is nothing to do.
    """
    from core.uri_actions import UriRefused
    from core.parse_uri import parse_uri
    from core.parse_setup_uri import parse_setup_uri
    from urllib.parse import urlsplit
    from PySide6.QtWidgets import QApplication, QMessageBox

    parts = urlsplit(str(uri))
    action = (parts.netloc or parts.path.lstrip("/")).strip().casefold()
    try:
        if action == "open-folder":
            return _handle_open_folder_uri(uri, config, logger)
        if action == "open-extracted":
            return _handle_open_extracted_uri(uri, config, logger)
        if action == "play":
            return _handle_play_uri(uri, config, logger)
        if action == "pick-launcher":
            return _handle_pick_launcher_uri(uri, config, logger)
        if action == "mark-installed":
            return _handle_mark_installed_uri(uri, config, logger)
        if action == "extract-all":
            return _handle_batch_uri(uri, config, logger)
        if action == "extract-remaining":
            return _handle_batch_uri(uri, config, logger)
        if action == "extract-multi":
            return _handle_multi_uri(uri, config, logger)
        if action == "setup":
            # The catalog's "Set up on this PC" button. The link carries the
            # folder paths the page's own boxes hold, so the wizard opens on
            # the folders this reader already typed rather than the ones the
            # page was generated with.
            result = _open_setup(None, config, logger, prefill=parse_setup_uri(uri))
            # Regenerate the catalog so the page's folder boxes reflect the
            # new config values instead of showing stale ones from before setup.
            # Runs on a background thread so the UI never freezes while the
            # library is re-walked and the HTML page is generated.
            if result is None:
                def _regen_setup():
                    try:
                        from services.catalog_service import CatalogService

                        svc = CatalogService(logger, extract_folders=config.extract_folders)
                        svc.generate(config.library_root)
                    except Exception as exc:
                        logger.warning("SETUP", f"CATALOG_REGEN_FAILED error={type(exc).__name__}: {exc}")

                threading.Thread(target=_regen_setup, daemon=True).start()
            return result
        if action == "refresh-catalog":
            # The page is static and cannot re-scan disk itself, so regeneration
            # has to happen in the app. Re-walk the library, re-check what is
            # unpacked against the extract folder, and re-write the page.
            # Runs on a background thread so the UI never freezes while the
            # library is re-walked and the HTML page is generated. The open page
            # detects the new catalog-rev.js timestamp and reloads itself via
            # the auto-refresh poller embedded in the HTML - no os.startfile
            # pop-up window needed.
            from services.catalog_service import CatalogService
            try:
                svc = CatalogService(logger, extract_folders=config.extract_folders)
                svc.generate(config.library_root)
            except Exception as exc:
                logger.warning("REFRESH", f"CATALOG_REFRESH_FAILED error={type(exc).__name__}: {exc}")
                print(f"{APP_NAME}: {exc}")
            return 0
        request = parse_uri(uri, config.library_root, config.extract_folders)
    except UriRefused as refused:
        # Refusals are normal and expected: a stale bookmarked link, or a path that has moved. They are not
        # crashes and must never print a traceback into whatever terminal the handler inherited.
        logger.warning("EXTRACT", f"URI_REFUSED uri=[{uri[:160]}] reason=[{refused}]")
        print(f"{APP_NAME}: {refused}")
        return 2
    logger.info("EXTRACT", f"URI_ACCEPTED src=[{request.archive}] dest=[{request.destination}]")
    from services.batch_extract_service import BatchPlan, BatchItem
    from services.catalog_service import CatalogService
    from services.extract_service import ExtractService
    from ui.batch_extract_window import run_batch_window

    QApplication.instance() or QApplication([])
    outcome = {"code": 0}

    # Fast check: does 7z exist at all? The slow probe (7z l) moved into the
    # background thread inside the dialog so the UI opens instantly instead of
    # blocking on the GUI thread.
    tool, tool_reason = ExtractService.find_tool()
    logger.info("EXTRACT", f"TOOL_FOUND={bool(tool)} reason=[{tool_reason}]")
    if not tool:
        logger.warning("EXTRACT", "NO_EXTRACT_TOOL")
        QMessageBox.critical(
            None,
            "No extraction tool",
            "The bundled 7z.exe is missing beside the app, so nothing can be unpacked.\n\nThe app's runtime folder should contain 7z.exe. This copy may be incomplete.")
        return 1

    dest = request.destination

    outcome = {"code": 0}

    def finished(job):
        try:
            outcome["code"] = 0 if job.succeeded else 1
            logger.info("EXTRACT", f"DONE archive=[{request.archive.name}] ok={job.succeeded} dest=[{dest}]")
            from services.catalog_status import status_from_run, write_status
            write_status(config.library_root, status_from_run(job.plan, job), logger)
        except Exception as exc:
            logger.warning("EXTRACT", f"ON_DONE_FAILED archive=[{request.archive.name}] error={type(exc).__name__}: {exc}")

        # After a successful extraction, regenerate the catalog so the HTML page
        # picks up the new .sgo-extract-info marker and shows "Play" instead of
        # "Extract" on the just-unpacked card. Runs synchronously before the
        # handler process exits so the catalog is actually rewritten.
        if job.succeeded:
            try:
                svc = CatalogService(logger, extract_folders=config.extract_folders)
                svc.generate(config.library_root)
                logger.info("EXTRACT", f"CATALOG_REGEN_OK archive=[{request.archive.name}]")
            except Exception as exc:
                logger.warning("EXTRACT", f"CATALOG_REGEN_FAILED archive=[{request.archive.name}] error={type(exc).__name__}: {exc}")
        # Quit on every outcome so the handler process exits cleanly instead of
        # wedging on a hidden window.
        app.quit()

    # Build a single-item batch plan so the same batch window is used for every
    # extract - one row, one progress bar, same UI as category/library batch runs.
    plan = BatchPlan(destination=Path(dest), category=request.archive.stem)
    try:
        size = request.archive.stat().st_size
    except OSError:
        size = 0
    plan.items.append(BatchItem(archive=request.archive, destination=Path(dest), name=request.archive.stem, size=size))
    plan.total_bytes = sum(item.size for item in plan.items)

    # Open the batch window immediately. Extraction starts when start() is called
    # inside run_batch_window, before the window is shown, so the finished callback
    # is already installed when the job thread reports done.
    app = QApplication.instance() or QApplication([])
    window = run_batch_window(None, logger=logger, password=str(config.settings.get("zip_password", "") or ""), scanning=False, plan=plan, on_finished=finished)
    window.cancel_btn.setEnabled(False)
    window.cancel_btn.setText("CANCEL")
    window.cancel_btn.clicked.disconnect()
    window.cancel_btn.clicked.connect(lambda: _cancel_job(window, {}, app, outcome))
    window.exec()
    return outcome["code"]
