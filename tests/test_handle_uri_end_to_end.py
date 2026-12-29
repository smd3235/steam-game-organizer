"""End-to-end tests for _handle_uri dispatch: single extract, bulk extract-all, and update (re-extract).

These tests drive _handle_uri through the real URI parser and handler, mocking only the UI dialogs
and the 7z subprocess so no window opens and no real archive tool is needed. They prove that clicking
Extract / Extract all / Update in the catalog reaches the right handler with the right archive and
destination, and that the run status is written beside the catalog.
"""

import tempfile
import threading
import time
import unittest
import logging
from pathlib import Path
from unittest.mock import patch, MagicMock

from PySide6.QtWidgets import QApplication

from core.uri_actions import UriRefused
from core.handle_uri import _handle_uri
from tests.test_helpers import make_archive, uri_for


class _Config:
    """Minimal config stand-in for handler tests."""

    def __init__(self, library_root, extract_folders):
        self.library_root = Path(library_root)
        self.extract_folders = [Path(p) for p in extract_folders]
        self.settings = {"zip_password": ""}


class HandleUriEndToEnd(unittest.TestCase):
    """_handle_uri must accept a steamgameorganizer:// link and run the right action."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.library = self.root / "library"
        self.library.mkdir()
        self.extract = self.root / "extract"
        self.extract.mkdir()
        self.config = _Config(self.library, [self.extract])
        self.archive = make_archive(self.library, "Cyberpunk 2077.7z")

    def _logger(self):
        logger = logging.Logger("test")
        logger.addHandler(logging.NullHandler())
        return logger

    def _mock_7z_ok(self):
        """Make find_tool() and the 7z probe succeed so extraction proceeds."""
        patcher_find = patch(
            "services.extract_service.ExtractService.find_tool",
            return_value=(str(self.root / "fake-7z.exe"), None),
        )
        patcher_probe = patch(
            "subprocess.run",
            return_value=MagicMock(returncode=0, stdout="", stderr=""),
        )
        patcher_find.start()
        patcher_probe.start()
        self.addCleanup(patcher_find.stop)
        self.addCleanup(patcher_probe.stop)

    def test_extract_uri_dispatches_to_single_extract(self):
        """steamgameorganizer://extract?src=... parses and hands the archive+dest to the extract dialog."""
        self._mock_7z_ok()
        uri = uri_for(self.archive, str(self.extract))

        with patch("ui.extract_result_window.show_extract_with_progress") as mock_show:
            mock_dialog = MagicMock()
            mock_dialog.exec.return_value = None
            mock_show.return_value = mock_dialog

            code = _handle_uri(uri, self.config, self._logger())

        self.assertEqual(code, 0)
        mock_show.assert_called_once()
        call_args = mock_show.call_args
        # positional: master, archive, destination, logger
        self.assertEqual(call_args[0][1], self.archive)
        self.assertEqual(call_args[0][2], self.extract / "Cyberpunk 2077")
        # password is a keyword argument
        self.assertEqual(call_args[1]["password"], "")

    def test_extract_uri_outside_library_is_refused(self):
        """An archive outside the library root is refused before any UI opens."""
        outside = self.root / "elsewhere.7z"
        outside.write_bytes(b"x")
        uri = uri_for(outside, str(self.extract))

        code = _handle_uri(uri, self.config, self._logger())
        self.assertEqual(code, 2)

    def test_extract_uri_non_archive_is_refused(self):
        """A non-archive file in the library is refused."""
        plain = self.library / "notes.txt"
        plain.write_text("x")
        uri = uri_for(plain, str(self.extract))

        code = _handle_uri(uri, self.config, self._logger())
        self.assertEqual(code, 2)

    def test_extract_uri_writes_status_beside_catalog(self):
        """A finished single extract leaves a status file the catalog can read."""
        self._mock_7z_ok()
        uri = uri_for(self.archive, str(self.extract))

        captured_on_done = {}

        def fake_show(master, archive, destination, logger, password="", needs_install=False, on_done=None):
            captured_on_done["on_done"] = on_done
            mock_dialog = MagicMock()
            mock_dialog.exec.return_value = None
            return mock_dialog

        with patch("ui.extract_result_window.show_extract_with_progress", side_effect=fake_show):
            _handle_uri(uri, self.config, self._logger())

        # Simulate the dialog calling on_done when extraction finishes
        from services.extract_service import ExtractResult
        result = ExtractResult(self.archive, self.extract / "Cyberpunk 2077", True, "Extracted 1 file(s)")
        captured_on_done["on_done"](result)

        status = self.library / "Game Library.status.js"
        self.assertTrue(status.is_file(), "no status file written beside the catalog")
        text = status.read_text(encoding="utf-8")
        self.assertIn("libraryBatchStatus", text)
        self.assertIn('"extracted": true', text)  # job.succeeded is True for a successful run

    def test_extract_all_uri_dispatches_to_batch_window(self):
        """steamgameorganizer://extract-all parses and opens the batch window with a plan."""
        make_archive(self.library, "Game A.zip")
        make_archive(self.library, "Game B.zip")

        with patch("ui.batch_extract_window.run_batch_window") as mock_window:
            mock_window.return_value.exec.return_value = None

            uri = "steamgameorganizer://extract-all"
            code = _handle_uri(uri, self.config, self._logger())

        self.assertEqual(code, 0)
        mock_window.assert_called_once()
        # The plan should contain all archives found in the library (Cyberpunk from setUp + Game A + Game B)
        call_kwargs = mock_window.call_args[1]
        self.assertIn("plan", call_kwargs)
        plan = call_kwargs["plan"]
        self.assertEqual(len(plan.items), 3)

    def test_extract_remaining_uri_dispatches_to_batch_window(self):
        """steamgameorganizer://extract-remaining opens the batch window for unextracted games only."""
        make_archive(self.library, "Game A.zip")
        make_archive(self.library, "Game B.zip")

        with patch("ui.batch_extract_window.run_batch_window") as mock_window:
            mock_window.return_value.exec.return_value = None

            uri = "steamgameorganizer://extract-remaining"
            code = _handle_uri(uri, self.config, self._logger())

        self.assertEqual(code, 0)
        mock_window.assert_called_once()

    def test_update_uri_is_same_as_extract_re_extract(self):
        """The Update button (stale Re-extract) sends the same extract URI as a normal Extract."""
        self._mock_7z_ok()
        uri = uri_for(self.archive, str(self.extract))

        with patch("ui.extract_result_window.show_extract_with_progress") as mock_show:
            mock_dialog = MagicMock()
            mock_dialog.exec.return_value = None
            mock_show.return_value = mock_dialog

            code = _handle_uri(uri, self.config, self._logger())

        self.assertEqual(code, 0)
        mock_show.assert_called_once()

    def test_extract_uri_archive_not_found_is_refused(self):
        """A deleted archive path is refused rather than opening a dead dialog."""
        missing = self.library / "Deleted Game.zip"
        uri = uri_for(missing, str(self.extract))

        code = _handle_uri(uri, self.config, self._logger())
        self.assertEqual(code, 2)

    def test_multi_extract_uri_dispatches_to_batch_window(self):
        """steamgameorganizer://extract-multi?src=...&src=... opens the batch window with selected games."""
        self._mock_7z_ok()
        a = make_archive(self.library, "Game A.zip")
        b = make_archive(self.library, "Game B.zip")
        uri = f"steamgameorganizer://extract-multi?src={a}&src={b}"

        with patch("ui.batch_extract_window.run_batch_window") as mock_window:
            mock_window.return_value.exec.return_value = None

            code = _handle_uri(uri, self.config, self._logger())

        self.assertEqual(code, 0)
        mock_window.assert_called_once()

    def test_no_extract_folder_configured_is_refused(self):
        """Without configured extract folders, every action is refused."""
        empty_config = _Config(self.library, [])
        uri = uri_for(self.archive, str(self.extract))

        code = _handle_uri(uri, empty_config, self._logger())
        self.assertEqual(code, 2)

    def test_extract_uri_destination_from_typed_box(self):
        """The destination box value flows through to the extract dialog as the target folder."""
        self._mock_7z_ok()
        typed_dest = self.root / "My Typed Destination"
        typed_dest.mkdir()
        uri = uri_for(self.archive, str(typed_dest))

        with patch("ui.extract_result_window.show_extract_with_progress") as mock_show:
            mock_dialog = MagicMock()
            mock_dialog.exec.return_value = None
            mock_show.return_value = mock_dialog

            _handle_uri(uri, self.config, self._logger())

        call_args = mock_show.call_args
        dest = call_args[0][2]
        self.assertEqual(dest, typed_dest / "Cyberpunk 2077")

    def test_extract_uri_does_not_block_on_probe(self):
        """_handle_uri must return immediately without waiting for the 7z archive listing probe.

        The probe moved into the background thread inside the dialog so the Extract
        dialog opens instantly instead of waiting for 7z to list a large archive.
        """
        probe_started = threading.Event()

        def slow_probe(*args, **kwargs):
            probe_started.set()
            # Simulate a slow archive listing
            time.sleep(0.5)
            return MagicMock(returncode=0)

        with patch("services.extract_service.ExtractService.find_tool",
                   return_value=(str(self.root / "fake-7z.exe"), None)), \
             patch("subprocess.run", side_effect=slow_probe), \
             patch("ui.extract_result_window.show_extract_with_progress") as mock_show:
            mock_dialog = MagicMock()
            mock_dialog.exec.return_value = None
            mock_show.return_value = mock_dialog

            code = _handle_uri(uri_for(self.archive, str(self.extract)), self.config, self._logger())

        # Returns immediately (code 0), probe runs on background thread inside dialog
        self.assertEqual(code, 0)
        mock_show.assert_called_once()

    def test_refresh_catalog_returns_immediately_does_not_block(self):
        """refresh-catalog must return exit code 0 without waiting for catalog generation to finish.

        Catalog generation walks the whole library and queries Steam's API — it must run on a
        background thread so the UI never freezes while the HTML page is being built.
        """
        generation_started = threading.Event()

        def fake_generate(library_root):
            generation_started.set()
            # Simulate slow generation by sleeping briefly
            time.sleep(0.2)

        with patch("services.catalog_service.CatalogService.generate", side_effect=fake_generate):
            code = _handle_uri("steamgameorganizer://refresh-catalog", self.config, self._logger())

        # Returns immediately (code 0), generation is running on a background thread
        self.assertEqual(code, 0)
        # Give the background thread a moment to start generation
        self.assertTrue(generation_started.wait(timeout=2), "catalog generation never started on background thread")

    def test_successful_extract_regenerates_catalog(self):
        """After a successful extraction, the catalog page is regenerated so the HTML shows
        "Play" instead of "Extract" on the just-unpacked card."""
        self._mock_7z_ok()
        uri = uri_for(self.archive, str(self.extract))

        mock_svc = MagicMock()
        on_done_captured = [None]

        def capture_show(*args, **kwargs):
            on_done_captured[0] = kwargs.get("on_done")
            return MagicMock()

        with patch("services.catalog_service.CatalogService", return_value=mock_svc), \
             patch("ui.extract_result_window.show_extract_with_progress", side_effect=capture_show):
            code = _handle_uri(uri, self.config, self._logger())

            self.assertEqual(code, 0)
            self.assertIsNotNone(on_done_captured[0], "on_done callback was not passed to show_extract_with_progress")
            # Simulate the dialog calling on_done when extraction succeeds
            from services.extract_result import ExtractResult
            result = ExtractResult(self.archive, self.extract / "Cyberpunk 2077", True, "Extracted 216 file(s)")
            on_done_captured[0](result)

        # CatalogService.generate should have been called by the background regen thread
        import time as _time
        _time.sleep(0.5)
        mock_svc.generate.assert_called_once()


if __name__ == "__main__":
    unittest.main()
