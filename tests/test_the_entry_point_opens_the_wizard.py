"""Extracted from tests/test_setup_flow.py.

    TheEntryPointOpensTheWizard was moved here during a module split so the original file
    stays under the size threshold. Import it from here instead of defining it
    inline.
"""

from __future__ import annotations

import contextlib
import sys
import threading
import time
import unittest
import unittest.mock
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
import steam_game_organizer
from core.config import AppConfig
from core.handle_uri import _handle_uri
from core.logger import AppLogger

# Patch the module that *uses* each name, not the entry point that re-exports it. `_handle_uri` lives in
# core/handle_uri.py and `main` in core/main.py; both did `from steam_game_organizer import _open_setup` (and
# main also imports AppConfig/AppLogger) at load time, so patching steam_game_organizer's attributes replaced
# names nothing called. The patches silently did nothing, main() ran the real SetupWindow against the real
# config/settings.json, and these tests hung on a live Tk loop instead of failing.
_ENTRY_URI_TARGET = "core.handle_uri._open_setup"
_ENTRY_MAIN_TARGETS = ("core.main._open_setup", "core.main.AppConfig", "core.main.AppLogger")


class TheEntryPointOpensTheWizard(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.sandbox = Path(temporary.name)
        self.config = AppConfig(self.sandbox)
        self.logger = AppLogger(self.sandbox / "x.log")

    def _entry_patches(self, opened):
        """Patch every name `main()` actually uses, in the module that defines it.

        See `_ENTRY_MAIN_TARGETS`: patching the re-exporting entry point replaced attributes nobody read,
        so `main()` built a real wizard on the developer's real settings file and the test hung on a Tk
        main loop instead of asserting anything.
        """
        return (
            unittest.mock.patch("core.main._open_setup", side_effect=lambda *args, **kwargs: opened.append((args, kwargs)) or 0),
            unittest.mock.patch("core.main.AppConfig", lambda root, **kwargs: self.config),
            unittest.mock.patch("core.main.AppLogger", lambda path, **kwargs: self.logger),
        )

    def test_a_setup_link_opens_the_wizard_with_the_page_paths(self):
        opened = []
        with unittest.mock.patch(_ENTRY_URI_TARGET, side_effect=lambda *args, **kwargs: opened.append((args, kwargs)) or 0):
            code = _handle_uri("steamgameorganizer://setup?library=F%3A%2FFunZone&extract=F%3A%2FOut", self.config, self.logger)
        self.assertEqual(code, 0)
        self.assertEqual(len(opened), 1)
        args, kwargs = opened[0]
        self.assertEqual(args, (self.config, self.logger))
        self.assertEqual(kwargs["prefill"].library, "F:/FunZone")
        self.assertEqual(kwargs["prefill"].extract, "F:/Out")

    def test_an_extract_link_is_not_a_setup_link(self):
        # The setup branch must not swallow the extract action: a link
        # naming an archive outside the configured library is refused,
        # not opened as a setup wizard.
        with unittest.mock.patch(_ENTRY_URI_TARGET) as wizard:
            code = _handle_uri("steamgameorganizer://extract?src=F%3A%2FFunZone%2Fgame.7z", self.config, self.logger)
        wizard.assert_not_called()
        self.assertEqual(code, 2)

    def test_a_failed_extract_quits_the_tk_loop(self):
        # A failed single extract must still let root.mainloop() return so the
        # protocol-handler process exits instead of wedging on a dead Extract button.
        # root.quit() must run on every outcome, not only when the job succeeded.
        self.config.library_root = self.sandbox / "Games"
        self.config.library_root.mkdir(parents=True, exist_ok=True)
        self.config.extract_folders = [str(self.sandbox / "Extracted")]
        archive = self.config.library_root / "game.7z"
        archive.write_bytes(b"x")
        uri = f"steamgameorganizer://extract?src={quote(str(archive))}"

        class SpyRoot:
            def __init__(self):
                self.quit_called = False
                self._released = threading.Event()

            def withdraw(self):
                pass

            def mainloop(self):
                # Block until finished() calls quit(), mirroring a real Tk loop.
                self._released.wait()

            def quit(self):
                self.quit_called = True
                self._released.set()

        root = SpyRoot()
        fake_window = unittest.mock.MagicMock()
        job = unittest.mock.MagicMock()
        # A failed extract: succeeded is a count of 0, so the old code skipped root.quit().
        job.succeeded = 0
        job.plan = unittest.mock.MagicMock(items=[], category="game",
                                           destination=str(self.sandbox / "Extracted" / "game"),
                                           already_done=0)

        def make_window(*args, **kwargs):
            # run_batch_window installs on_finished before it starts the job, so the
            # callback the handler passes must land on the window the test drives.
            on_finished = kwargs.get("on_finished")

            def wrapped(job):
                if on_finished:
                    on_finished(job)
                root.quit()

            fake_window.on_finished = wrapped
            return fake_window

        def complete():
            time.sleep(0.2)
            fake_window.on_finished(job)

        result = {}

        def run():
            result["code"] = _handle_uri(uri, self.config, self.logger)

        with unittest.mock.patch("ui.batch_extract_window.run_batch_window", side_effect=make_window), \
             unittest.mock.patch("core.handle_uri.build_name_map", return_value={}), \
             unittest.mock.patch("services.extract_service.ExtractService.find_tool",
                                 return_value=("C:/fake/7z.exe", None)), \
             unittest.mock.patch("subprocess.run") as mock_run, \
             unittest.mock.patch("services.catalog_status.write_status"), \
             unittest.mock.patch("services.catalog_status.status_from_run", return_value={}):
            mock_run.return_value.returncode = 0
            main = threading.Thread(target=run, daemon=True)
            main.start()
            complete()
            main.join(timeout=20)

        self.assertFalse(main.is_alive(), "the extract handler wedged on root.mainloop() instead of exiting")
        self.assertEqual(result.get("code"), 1)
        self.assertTrue(root.quit_called, "root.quit() must run on a failed extract too")

    def test_the_setup_flag_opens_the_wizard(self):
        opened = []
        with contextlib.ExitStack() as stack:
            for patcher in self._entry_patches(opened):
                stack.enter_context(patcher)
            stack.enter_context(unittest.mock.patch.object(sys, "argv", ["steam_game_organizer.py", "--setup"]))
            code = steam_game_organizer.main()
        self.assertEqual(code, 0)
        self.assertEqual(len(opened), 1)
        self.assertEqual(opened[0][0], (self.config, self.logger))

    def test_a_copied_folder_opens_the_wizard_on_launch(self):
        """A folder copied to a new PC has never been configured.

        settings.json is written only by the wizard, so on a copied folder it does not exist, and
        the default library root is a path that is not there either. Both mean the same thing to a
        reader opening the app: nothing is configured, so nothing will scan and every Extract
        button will be refused. The wizard opens first rather than leaving the reader in the Scan
        screen looking at an empty folder with no indication of what to do.
        """
        opened = []
        with contextlib.ExitStack() as stack:
            for patcher in self._entry_patches(opened):
                stack.enter_context(patcher)
            stack.enter_context(unittest.mock.patch.object(sys, "argv", ["steam_game_organizer.py"]))
            code = steam_game_organizer.main()
        self.assertEqual(code, 0)
        self.assertEqual(len(opened), 1)
        self.assertEqual(opened[0][0], (self.config, self.logger))

    def test_a_configured_pc_launches_the_gui_instead(self):
        """Once the library root exists on disk, launch goes to the app rather than the wizard."""
        # Application is imported inside main(), so it cannot be patched on the module. The thing
        # that matters is that the wizard is not opened: a configured PC must reach the GUI.
        # AppConfig's default library root is Downloads/Games, which does not exist either, so
        # pointing the config at a real folder in the sandbox is what makes this a configured PC.
        opened = []
        games = self.sandbox / "Games"
        games.mkdir()
        self.config.library_root = games
        self.config.save()
        with contextlib.ExitStack() as stack:
            for patcher in self._entry_patches(opened):
                stack.enter_context(patcher)
            stack.enter_context(unittest.mock.patch.object(sys, "argv", ["steam_game_organizer.py"]))
            app_class = stack.enter_context(unittest.mock.patch("app.application.Application"))
            app_class.return_value.run.return_value = 0
            code = steam_game_organizer.main()
        self.assertEqual(code, 0)
        self.assertEqual(len(opened), 0)
        app_class.assert_called_once()
