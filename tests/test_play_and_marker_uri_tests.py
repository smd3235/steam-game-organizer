"""Extracted from tests/test_uri_actions.py.

    PlayAndMarkerUriTests was moved here during a module split so the original file
    stays under the size threshold. Import it from here instead of defining it
    inline.
"""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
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

    def test_launcher_picker_refuses_an_exe_from_another_extracted_game(self):
        import tkinter.filedialog
        import tkinter.messagebox
        from core.handle_pick_launcher_uri import _handle_pick_launcher_uri

        other = self.extract / "Other Game"
        other.mkdir()
        other_exe = other / "other.exe"
        other_exe.write_bytes(b"MZ")
        root = mock.Mock()
        config = SimpleNamespace(extract_folders=[self.extract])
        uri = f"steamgameorganizer://pick-launcher?path={quote(str(self.marker), safe='')}"

        # A picker result outside this game's root must never become its persisted Play target.
        with (
            mock.patch("tkinter.Tk", return_value=root),
            mock.patch.object(tkinter.filedialog, "askopenfilename", return_value=str(other_exe)),
            mock.patch.object(tkinter.messagebox, "showerror") as show_error,
        ):
            result = _handle_pick_launcher_uri(uri, config, mock.Mock())

        self.assertEqual(result, 2)
        show_error.assert_called_once()
        marker = json.loads(self.marker_file.read_text(encoding="utf-8"))
        self.assertEqual(marker["launch_target"], str(self.exe))

    def test_launcher_picker_persists_an_exe_from_this_game(self):
        import tkinter.filedialog
        from core.handle_pick_launcher_uri import _handle_pick_launcher_uri

        root = mock.Mock()
        config = SimpleNamespace(extract_folders=[self.extract])
        uri = f"steamgameorganizer://pick-launcher?path={quote(str(self.marker), safe='')}"

        # A valid selection is stored in the extraction marker so regeneration exposes Play.
        with (
            mock.patch("tkinter.Tk", return_value=root),
            mock.patch.object(tkinter.filedialog, "askopenfilename", return_value=str(self.exe)),
            mock.patch("core.handle_pick_launcher_uri._regenerate_catalog_and_open") as regenerate,
        ):
            result = _handle_pick_launcher_uri(uri, config, mock.Mock())

        self.assertEqual(result, 0)
        self.assertEqual(json.loads(self.marker_file.read_text(encoding="utf-8"))["launch_target"], str(self.exe))
        regenerate.assert_called_once_with(config, mock.ANY)
