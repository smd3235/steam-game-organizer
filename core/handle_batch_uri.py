"""Extracted from steam_game_organizer.py.

    _handle_batch_uri was moved here during a module split so the original file
    stays under the size threshold. Import it from here instead of defining it
    inline.
"""

from steam_game_organizer import _cancel_job
from steam_game_organizer import build_name_map
from core.constants import APP_NAME


def _handle_batch_uri(uri, config, logger):
    """A category's Extract All, or the whole library's.

    The only difference from a single extract is that this one opens a window. A single archive finishes in a
    minute and a window per click would be worse than no feedback, which is why _handle_uri stays headless; a
    category is twenty games and the library is a hundred and seventy-six, which is hours, and silence over hours
    is indistinguishable from a hung run. So the batch gets the window and the single keeps not having one.
    """
    from core.uri_actions import UriRefused
    from core.parse_batch_uri import parse_batch_uri
    from PySide6.QtWidgets import QApplication

    try:
        request = parse_batch_uri(uri, config.library_root, config.extract_folders)
    except UriRefused as refused:
        logger.warning("EXTRACT", f"URI_REFUSED uri=[{uri[:160]}] reason=[{refused}]")
        print(f"{APP_NAME}: {refused}")
        return 2

    from services.plan_batch import plan_batch
    from services.catalog_status import status_from_run, write_status

    from ui.batch_extract_window import run_batch_window

    app = QApplication.instance() or QApplication([])
    outcome = {"code": 0}

    # Build the plan synchronously so extraction can start immediately. plan_batch sniffs each archive for an
    # installer signature before the first game is unpacked - minutes on a real library - but doing it up front
    # keeps the window's rows and the extraction job starting at the same time instead of dangling a missing
    # set_plan() call off a background thread (BatchExtractWindow has no set_plan).
    name_map = build_name_map(logger, config.library_root)
    plan = plan_batch(config.library_root, request.destination, request.category, logger, name_map=name_map)

    def finished(job):
        # Non-zero only when nothing usable came out. A run of 176 with three failures produced 173 working game
        # folders, and reporting the whole run as failed would train people to ignore the exit code.
        outcome["code"] = 0 if job.succeeded else 1
        # Written when the run ends, not while it is going. Nothing on the page is watching for this - the
        # file is only read the next time somebody opens the catalog - so the window is the live readout and
        # this is the durable one. A failure to write it is swallowed inside write_status: the games are
        # already unpacked by now and a browser that cannot be told must not fail the run.
        write_status(config.library_root, status_from_run(job.plan, job), logger)
        # Regenerate the catalog so auto-discovery can find launchers for just-extracted
        # games and the Play button appears instead of just "Open extracted".
        try:
            from services.catalog_service import CatalogService
            svc = CatalogService(logger, extract_folders=config.extract_folders)
            svc.generate(config.library_root)
            logger.info("BATCH", "CATALOG_REGEN_OK after batch run")
        except Exception as exc:
            logger.warning("BATCH", f"CATALOG_REGEN_FAILED error={type(exc).__name__}: {exc}")
        # Quit on every outcome - success, failure and cancel - so the process exits
        # cleanly instead of wedging on a hidden window.
        app.quit()

    # Open the window and start extraction immediately. on_finished is passed in
    # here, before run_batch_window() calls start(), so the finished callback is
    # already installed when the job thread reports done - the window cannot
    # complete and leave the process wedged on a handler with no callback.
    plan_holder = {}
    window = run_batch_window(None, logger=logger, password=str(config.settings.get("zip_password", "") or ""), scanning=False, plan=plan, on_finished=finished)
    window.cancel_btn.setEnabled(False)
    window.cancel_btn.setText("CANCEL")
    window.cancel_btn.clicked.disconnect()
    window.cancel_btn.clicked.connect(lambda: _cancel_job(window, plan_holder, app, outcome))

    window.exec()
    # A closed window mid-run leaves the job cancelling itself; the code reflects what was actually unpacked.
    return outcome["code"]
