"""Shared pytest selection and environment for verification and backup checks."""

from __future__ import annotations

import os
from pathlib import Path

# The backup hook must not bypass the quality gate's Windows GUI-test exclusions.
IGNORED_TEST_MODULES = (
    "test_frozen_build.py",
    "test_lifecycle.py",
    "test_artwork_render.py",
    "test_displayed_data.py",
    "test_category_evidence_panel_tests.py",
    "test_review_context_panels.py",
    "test_render_integrity.py",
    "test_real_workflow.py",
    "test_artwork_arriving_as_assets_is_still_artwork.py",
    "test_ui_geometry.py",
    "test_worker_updates_reach_the_ui_thread.py",
    "test_workflow_smoke.py",
    "test_empty_tags_row_is_suppressed.py",
)


def pytest_command(runtime_python: Path) -> list[str]:
    """Return the supported pytest suite command used by quality and backup checks."""
    return [
        str(runtime_python),
        "-m",
        "pytest",
        "tests/",
        "-q",
        "-p",
        "no:xdist",
        *(f"--ignore=tests/{module}" for module in IGNORED_TEST_MODULES),
        "--cov=core",
        "--cov=services",
        "--cov=ui",
        "--cov=app",
        "--cov=utils",
        "--cov-report=term-missing",
    ]


def pytest_environment(root: Path) -> dict[str, str]:
    """Set the bundled Tcl/Tk locations required by GUI-adjacent tests."""
    env = os.environ.copy()
    env["TCL_LIBRARY"] = str(root / "runtime" / "tcl" / "tcl8.6")
    env["TK_LIBRARY"] = str(root / "runtime" / "tcl" / "tk8.6")
    return env
