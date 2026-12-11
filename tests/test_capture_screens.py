"""Regression tests for the shared maximized-window screenshot path."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from tools.capture_screens import _capture


class _WindowStub:
    def __init__(self):
        # Model the focus and screen geometry required by the maximized capture path.
        self.window_state = "normal"
        self.topmost = False
        self.viewable = False
        self.focused = False

    def state(self, value=None):
        if value is not None:
            self.window_state = value
        return self.window_state

    def attributes(self, name, *values):
        if name != "-topmost":
            raise AssertionError(f"unexpected window attribute: {name}")
        if values:
            self.topmost = values[0]
            return None
        return self.topmost

    def winfo_viewable(self):
        return self.viewable

    def winfo_class(self):
        return "Toplevel"

    def deiconify(self):
        self.viewable = True

    def winfo_rootx(self):
        return 0

    def winfo_rooty(self):
        return 0

    def winfo_width(self):
        return 800

    def winfo_height(self):
        return 560

    def winfo_screenwidth(self):
        return 800

    def winfo_screenheight(self):
        return 560

    def update_idletasks(self):
        pass

    def update(self):
        pass

    def lift(self):
        pass

    def focus_force(self):
        self.focused = True


class TestCaptureScreens(unittest.TestCase):
    def test_capture_maximizes_each_window_before_grabbing_and_restores_topmost(self):
        # A mocked grab keeps this contract test independent of the interactive desktop.
        root = Path(__file__).resolve().parents[1]
        temp_root = root / "temp"
        temp_root.mkdir(exist_ok=True)
        window = _WindowStub()
        pixels = Image.effect_noise((800, 560), 100).convert("RGB")

        with TemporaryDirectory(dir=temp_root) as directory:
            target = Path(directory) / "dialog.png"

            def grab(**_kwargs):
                self.assertTrue(window.viewable)
                self.assertEqual(window.window_state, "zoomed")
                self.assertTrue(window.topmost)
                self.assertTrue(window.focused)
                self.assertEqual(_kwargs["bbox"], (0, 0, 800, 560))
                return pixels

            with patch("tools.capture_screens.ImageGrab.grab", side_effect=grab):
                size = _capture(window, target)

            self.assertTrue(target.is_file())
            self.assertGreater(size, 0)
            self.assertEqual(window.window_state, "zoomed")
            self.assertFalse(window.topmost)
            with Image.open(target) as saved:
                self.assertEqual(saved.size, (800, 560))


if __name__ == "__main__":
    unittest.main()
