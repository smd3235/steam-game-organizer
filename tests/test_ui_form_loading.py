r"""Regression tests for Qt Designer .ui form loading at runtime.

Covers the frozen-exe launch crash fixed in 2026-12-23:

- `RuntimeError: Unable to open/read ui device` — every runtime-loaded .ui form had its
  `<item>` content placed as direct children of the enclosing widget instead of inside its
  `<layout>`, so `QUiLoader` rejected the file.
- `FileNotFoundError: Cannot open .ui file ...\_internal\ui\forms\scan_view.ui` — when frozen,
  `__file__` resolves into PyInstaller's `_internal` archive, so each view's `_UI_DIR`
  (built from `Path(__file__).parent`) pointed at `_internal/ui/forms/` where the forms no
  longer live; they live at bundle root next to the exe.

Every form listed here is one `MainWindow` actually instantiates at startup, so a regression
here means the exe will not open.
"""

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtUiTools import QUiLoader

from ui.theme import load_ui

# The eight forms MainWindow.build() loads at startup. If any one fails to load, the exe
# crashes before the window appears.
RUNTIME_FORMS = [
    "setup_window.ui",
    "scan_view.ui",
    "review_view.ui",
    "organize_view.ui",
    "artwork_view.ui",
    "done_view.ui",
    "batch_extract_window.ui",
    "extract_result_window.ui",
]


@pytest.fixture(scope="module")
def qapp():
    """A single QApplication for the module; QUiLoader requires one to be present."""
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.mark.parametrize("form_name", RUNTIME_FORMS)
def test_runtime_ui_form_loads(qapp, form_name):
    """Each runtime .ui form opens cleanly through QUiLoader."""
    ui_path = Path(__file__).resolve().parents[1] / "ui" / "forms" / form_name
    assert ui_path.is_file(), f"{form_name} is missing from the repo"
    widget = load_ui(str(ui_path), None)
    assert widget is not None, f"{form_name} loaded to None"
