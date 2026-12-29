"""Extracted from steam_game_organizer.py.

    _handle_uri was moved here during a module split so the original file
    stays under the size threshold. Import it from here instead of defining it
    inline.
"""

import threading

from core.constants import APP_NAME
from core.handle_batch_uri import _handle_batch_uri
from core.handle_multi_uri import _handle_multi_uri
from core.handle_open_folder_uri import _handle_open_folder_uri
from core.handle_pick_launcher_uri import _handle_pick_launcher_uri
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
            # library is re-walked and the HTML page is generated. The HTML
            # file is opened on the main thread once generation finishes.
            from services.catalog_service import CatalogService

            def _refresh_and_open():
                try:
                    svc = CatalogService(logger, extract_folders=config.extract_folders)
                    svc.generate(config.library_root)
                    html = config.library_root / CatalogService.CATALOG_NAME
                    if html.is_file():
                        import os

                        os.startfile(str(html))
                except Exception as exc:
                    logger.warning("REFRESH", f"CATALOG_REFRESH_FAILED error={type(exc).__name__}: {exc}")
                    print(f"{APP_NAME}: {exc}")

            threading.Thread(target=_refresh_and_open, daemon=True).start()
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
    from ui.extract_result_window import show_extract_with_progress
    from services.extract_service import ExtractService

    QApplication.instance() or QApplication([])
    outcome = {"code": 0}

    # Fast check: does 7z exist at all? The slow probe (7z l) moved into the
    # background thread inside the dialog so the UI opens instantly instead of
    # blocking on the GUI thread. build_name_map was removed entirely from the
    # single-extract path - the raw destination from the catalog page is used
    # directly (Steam-name cleanup was cosmetic only).
    tool, tool_reason = ExtractService.find_tool()
    logger.info("EXTRACT", f"TOOL_FOUND={bool(tool)} reason=[{tool_reason}]")
    if not tool:
        logger.warning("EXTRACT", "NO_EXTRACT_TOOL")
        QMessageBox.critical(
            None,
            "No extraction tool",
            "The bundled 7z.exe is missing beside the app, so nothing can be unpacked.\n\nThe app's runtime folder should contain 7z.exe. This copy may be incomplete.")
        return 1

    # Open the single-extract progress dialog instantly with the raw destination
    # from the catalog page. Steam-name destination cleanup happens in the
    # background thread inside the dialog so it never blocks the UI.
    dest = request.destination

    outcome = {"code": 0}

    def on_done(result):
        try:
            outcome["code"] = 0 if result.ok else 1
            logger.info("EXTRACT", f"DONE archive=[{request.archive.name}] ok={result.ok} dest=[{dest}]")
            from services.catalog_status import status_from_run, write_status

            class _Job:
                succeeded = result.ok
                plan = BatchPlan(destination=dest, category=request.archive.stem,
                                 items=[BatchItem(archive=request.archive, destination=dest,
                                                  name=request.archive.stem, size=0)], total_bytes=0)
            write_status(config.library_root, status_from_run(_Job().plan, _Job()), logger)
        except Exception as exc:
            logger.warning("EXTRACT", f"ON_DONE_FAILED archive=[{request.archive.name}] error={type(exc).__name__}: {exc}")

        # After a successful extraction, regenerate the catalog so the HTML page
        # picks up the new .sgo-extract-info marker and shows "Play" instead of
        # "Extract" on the just-unpacked card. Runs on a background thread so it
        # never blocks while the result dialog is still on screen.
        if result.ok:
            def _regen_after_extract():
                try:
                    from services.catalog_service import CatalogService
                    svc = CatalogService(logger, extract_folders=config.extract_folders)
                    svc.generate(config.library_root)
                    logger.info("EXTRACT", f"CATALOG_REGEN_OK archive=[{request.archive.name}]")
                except Exception as exc:
                    logger.warning("EXTRACT", f"CATALOG_REGEN_FAILED archive=[{request.archive.name}] error={type(exc).__name__}: {exc}")

            threading.Thread(target=_regen_after_extract, daemon=True).start()
        # Do NOT call app.quit() here - it would kill the event loop before
        # _finish() in extract_result_window.py can show the result dialog.
        # Let the dialog close naturally via self.accept() after the result
        # view is shown, then window.exec() returns and we return the code.

    # Open the single-extract progress dialog instantly, then the result dialog.
    logger.info("EXTRACT", f"OPENING_DIALOG archive=[{request.archive.name}] dest=[{dest}]")
    window = show_extract_with_progress(
        None, request.archive, dest, logger,
        password=str(config.settings.get("zip_password", "") or ""),
        needs_install=False, on_done=on_done)
    window.exec()
    # Quit the event loop now that the dialogs are closed, so the handler
    # process exits cleanly instead of wedging.
    QApplication.instance().quit()
    return outcome["code"]
