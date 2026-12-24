"""Coverage tests ensuring Qt Designer .ui forms are actually loaded and wired by their views.

These close the gap between "looks right in Qt Designer" and "looks right in the frozen exe":

1. `test_every_ui_form_loads` — each .ui opens through QUiLoader, the same call the views use
   at runtime. A frozen build that left `ui/forms/` out of the bundle fails here.
2. `test_ui_widgets_are_findable` — every widget with an objectName in the .ui is reachable via
   `findChild` after loading, so a missing widget renders a clear failure instead of a blank panel.
   The root widget's own objectName is excluded because `findChild` searches descendants only.
3. `test_ui_and_code_agree` — the widget names a view looks up with `findChild()` all exist in the
   .ui, and every .ui widget the view is expected to use is referenced. A widget added in Designer
   but never wired, or a `findChild()` name removed from the .ui, both fail.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtUiTools import QUiLoader

from ui.theme import load_ui

_UI_DIR = Path(__file__).resolve().parents[1] / "ui" / "forms"

# .ui file name -> widget names the owning Python view must reference via find_child().
# Keep this list in sync with each view's find_child() calls.
VIEW_WIDGETS: dict[str, list[str]] = {
    "scan_view.ui": [
        "libraryLabel", "browseBtn", "libraryStats", "lastScanLabel",
        "modeMenu", "convertVar", "artVar", "previewVar", "scanBtn",
        "artworkScanBtn", "planLabel", "apiEntry", "saveApiBtn",
        "testApiBtn", "apiStatus", "progress", "stageLabel",
        "metricsLabel", "activity", "current", "runControls",
        "cancelBtn", "timeline",
    ],
    "review_view.ui": [
        "progress", "summary", "searchEntry", "gameListPlaceholder",
        "detailScroll", "artworkPanelPlaceholder", "metaPanelPlaceholder",
        "evidencePanelPlaceholder", "subtitle", "statusBadge",
        "titleEntry", "researchBtn", "categoryCombo", "noSelection",
        "acceptDetailBtn", "skipDetailBtn", "wrongMatchDetailBtn",
        "useAllBtn", "approveAllButton", "continueButton",
    ],
    "organize_view.ui": [
        "planLabel", "startBtn", "cancelBtn", "previewVar", "list",
        "work", "fileLabel", "feed", "pressure", "metrics",
    ],
    "artwork_view.ui": [
        "scrollArea", "summary", "doneBtn",
    ],
    "done_view.ui": [
        "summary", "undoVal", "whereVal", "freeVal", "resultList",
        "undoBtn", "openLibBtn", "scanBtn", "scanArtBtn",
    ],
    "setup_window.ui": [
        "libraryEntry", "appEntry", "extractEntry", "report",
        "status", "saveBtn", "browseBtn1", "browseBtn2", "browseBtn3",
    ],
    "batch_extract_window.ui": [
        "headerCount", "headerDest", "cancelBtn", "closeBtn", "bar",
        "remaining", "metrics", "summary", "tableContainer",
    ],
    "extract_result_window.ui": [
        "fileLabel", "bar", "elapsed", "cancelBtn", "nameLabel",
    ],
}

# The eight forms MainWindow.build() loads at startup. If any one fails to load, the exe
# crashes before the window appears.
RUNTIME_FORMS = list(VIEW_WIDGETS)


@pytest.fixture(scope="module")
def qapp():
    """A single QApplication for the module; QUiLoader requires one to be present."""
    app = QApplication.instance() or QApplication([])
    yield app


def _ui_widget_names(ui_path: Path) -> list[str]:
    """Return every widget objectName declared in a .ui file, in document order."""
    tree = ET.parse(ui_path)
    names = []
    for widget in tree.getroot().iter("widget"):
        name = widget.get("name")
        if name:
            names.append(name)
    return names


def _findchild_names(py_path: Path) -> list[str]:
    """Return the objectName string literals passed to findChild(..., "name") in a view file."""
    text = py_path.read_text(encoding="utf-8")
    return re.findall(r'(?:findChild|_find_child|find_child)\s*\([^,]*,\s*[^,]*,\s*"([^"]+)"', text)


@pytest.mark.parametrize("form_name", RUNTIME_FORMS)
def test_every_ui_form_loads(qapp, form_name):
    """Each runtime .ui form opens cleanly through QUiLoader."""
    ui_path = _UI_DIR / form_name
    assert ui_path.is_file(), f"{form_name} is missing from the repo (frozen build would lack it)"
    widget = load_ui(str(ui_path), None)
    assert widget is not None, f"{form_name} loaded to None"


@pytest.mark.parametrize("form_name", RUNTIME_FORMS)
def test_ui_widgets_are_findable(qapp, form_name):
    """Every objectName declared in the .ui is reachable via findChild after loading."""
    ui_path = _UI_DIR / form_name
    widget = load_ui(str(ui_path), None)
    root_name = widget.objectName()
    missing = []
    for name in _ui_widget_names(ui_path):
        if name == root_name:
            continue  # findChild searches descendants, not the root itself
        if widget.findChild(QWidget, name) is None:
            missing.append(name)
    assert not missing, f"{form_name}: these objectNames are not findable after load: {missing}"


@pytest.mark.parametrize("form_name", RUNTIME_FORMS)
def test_ui_and_code_agree(form_name):
    """findChild() names in the view all exist in the .ui, and expected .ui widgets are wired."""
    py_path = _UI_DIR.parent / (form_name.removesuffix(".ui") + ".py")
    assert py_path.is_file(), f"no view module for {form_name}"
    code_names = set(_findchild_names(py_path))
    ui_names = set(_ui_widget_names(_UI_DIR / form_name))
    expected = set(VIEW_WIDGETS[form_name])

    missing_from_ui = expected - ui_names
    assert not missing_from_ui, (
        f"{form_name}: view expects these widgets but the .ui does not define them: {sorted(missing_from_ui)}"
    )

    unreference = expected - code_names
    if unreference:
        pytest.fail(
            f"{form_name}: these .ui widgets are expected but never referenced by findChild(): "
            f"{sorted(unreference)}"
        )

    dangling = code_names - ui_names
    assert not dangling, (
        f"{form_name}: view findChild() names not present in the .ui: {sorted(dangling)}"
    )
