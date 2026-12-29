"""Extracted from tests/test_uri_actions.py.

    PlayAndMarkerUriTests was moved here during a module split so the original file
    stays under the size threshold. Import it from here instead of defining it
    inline.
"""

import tempfile
import unittest
import logging
from pathlib import Path
from urllib.parse import quote
from core.uri_actions import UriRefused


class PlayAndMarkerUriTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.extract = self.root / "extract"
        self.extract.mkdir()
        self.marker = self.extract / "Game"
        self.marker.mkdir()
        self.exe = self.marker / "game.exe"
        self.exe.write_bytes(b"MZ")
        self.marker_file = self.marker / ".sgo-extract-info"
        self.marker_file.write_text('{"launch_target": "%s"}' % str(self.exe).replace("\\", "\\\\"), encoding="utf-8")

    def test_pick_launcher_requires_marker(self):
        from core.parse_pick_launcher_uri import parse_pick_launcher_uri

        uri = f"steamgameorganizer://pick-launcher?path={quote(str(self.marker), safe='')}"
        self.assertEqual(parse_pick_launcher_uri(uri, [self.extract]).resolve(), self.marker.resolve())

    def test_mark_installed_requires_marker(self):
        from core.parse_mark_installed_uri import parse_mark_installed_uri

        uri = f"steamgameorganizer://mark-installed?path={quote(str(self.marker), safe='')}"
        self.assertEqual(parse_mark_installed_uri(uri, [self.extract]).resolve(), self.marker.resolve())

    def test_play_accepts_explicit_exe_under_extract_root(self):
        from core.parse_play_uri import parse_play_uri

        uri = f"steamgameorganizer://play?exe={quote(str(self.exe), safe='')}"
        req = parse_play_uri(uri, [self.extract])
        self.assertEqual(req.exe.resolve(), self.exe.resolve())

    def test_play_accepts_marker_path_with_persisted_launch_target(self):
        from core.parse_play_uri import parse_play_uri

        uri = f"steamgameorganizer://play?path={quote(str(self.marker), safe='')}"
        req = parse_play_uri(uri, [self.extract])
        self.assertEqual(req.exe.resolve(), self.exe.resolve())

    def test_play_refuses_exe_outside_extract_root(self):
        from core.parse_play_uri import parse_play_uri

        outside = self.root / "outside.exe"
        outside.write_bytes(b"MZ")
        uri = f"steamgameorganizer://play?exe={quote(str(outside), safe='')}"
        with self.assertRaises(UriRefused):
            parse_play_uri(uri, [self.extract])

    def test_play_refuses_no_launcher_and_no_exe(self):
        """A marker with no saved launch_target and no explicit exe cannot be played."""
        from core.parse_play_uri import parse_play_uri
        bare = self.extract / "Bare"
        bare.mkdir()
        (bare / ".sgo-extract-info").write_text('{"archive_size": 0, "archive_mtime_ns": 0}', encoding="utf-8")
        uri = f"steamgameorganizer://play?path={quote(str(bare), safe='')}"
        with self.assertRaises(UriRefused):
            parse_play_uri(uri, [self.extract])

    def test_saving_launch_target_persists_across_reads(self):
        """Pick-launcher writes launch_target to the marker; a later play URI reads it back."""
        from services.catalog_status import update_extract_marker, read_extract_marker
        fresh = self.extract / "Fresh"
        fresh.mkdir()
        fresh_exe = fresh / "fresh.exe"
        fresh_exe.write_bytes(b"MZ")
        # A game must be extracted first (marker exists) before pick-launcher saves to it
        from services.catalog_status import extract_marker_path
        import json as _json
        extract_marker_path(fresh).write_text(
            _json.dumps({"archive_size": 0, "archive_mtime_ns": 0, "extracted_root": str(fresh)}),
            encoding="utf-8",
        )
        # Save via the same path the handler uses
        result = update_extract_marker(fresh, launch_target=str(fresh_exe.resolve()))
        self.assertIsNotNone(result)
        # Read back
        data = read_extract_marker(fresh)
        self.assertEqual(data["launch_target"], str(fresh_exe.resolve()))
        # Play URI resolves to it
        from core.parse_play_uri import parse_play_uri
        uri = f"steamgameorganizer://play?path={quote(str(fresh), safe='')}"
        req = parse_play_uri(uri, [self.extract])
        self.assertEqual(req.exe.resolve(), fresh_exe.resolve())

    def test_pick_launcher_refuses_folder_without_marker(self):
        from core.parse_pick_launcher_uri import parse_pick_launcher_uri
        nomarker = self.extract / "NoMarker"
        nomarker.mkdir()
        uri = f"steamgameorganizer://pick-launcher?path={quote(str(nomarker), safe='')}"
        with self.assertRaises(UriRefused):
            parse_pick_launcher_uri(uri, [self.extract])

    def test_play_refuses_exe_not_dot_exe(self):
        from core.parse_play_uri import parse_play_uri
        not_exe = self.marker / "readme.txt"
        not_exe.write_bytes(b"hello")
        uri = f"steamgameorganizer://play?exe={quote(str(not_exe), safe='')}"
        with self.assertRaises(UriRefused):
            parse_play_uri(uri, [self.extract])

    def test_handle_play_uri_actually_popens_the_saved_exe(self):
        """End-to-end: a play URI from the catalog reaches subprocess.Popen with the saved launcher exe."""
        from steam_game_organizer import _handle_play_uri
        from unittest.mock import patch

        class _Config:
            extract_folders = [self.extract]

        logger = logging.Logger("test")
        logger.addHandler(logging.NullHandler())
        uri = f"steamgameorganizer://play?exe={quote(str(self.exe), safe='')}"

        with patch("subprocess.Popen") as mock_popen:
            mock_proc = mock_popen.return_value
            mock_proc.pid = 1234
            code = _handle_play_uri(uri, _Config(), logger)

        self.assertEqual(code, 0)
        mock_popen.assert_called_once()
        args, kwargs = mock_popen.call_args
        self.assertEqual(args[0], [str(self.exe)])
        self.assertEqual(kwargs["cwd"], str(self.exe.parent))

    def test_handle_play_uri_refused_returns_two(self):
        from steam_game_organizer import _handle_play_uri

        class _Config:
            extract_folders = [self.extract]

        logger = logging.Logger("test")
        logger.addHandler(logging.NullHandler())
        uri = "steamgameorganizer://play?exe="  # empty exe -> refused
        code = _handle_play_uri(uri, _Config(), logger)
        self.assertEqual(code, 2)

    def test_handle_play_uri_failed_popen_returns_one(self):
        """Popen raising OSError (exe deleted between click and launch) returns 1, not a traceback."""
        from steam_game_organizer import _handle_play_uri
        from unittest.mock import patch

        class _Config:
            extract_folders = [self.extract]

        logger = logging.Logger("test")
        logger.addHandler(logging.NullHandler())
        uri = f"steamgameorganizer://play?exe={quote(str(self.exe), safe='')}"

        with patch("subprocess.Popen", side_effect=OSError("file not found")):
            code = _handle_play_uri(uri, _Config(), logger)

        self.assertEqual(code, 1)
