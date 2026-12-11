"""Pytest configuration for the Steam Game Organizer test suite.

Isolated GUI tests (marked @pytest.mark.isolated) must never run in the same process
as other tests - Tkinter state on Windows corrupts when multiple tk.Tk() roots are
created and destroyed in sequence. These tests are deselected by default; use
`--run-isolated` to include them (and then run each test file alone).
"""

def pytest_addoption(parser):
    parser.addoption(
        "--run-isolated",
        action="store_true",
        default=False,
        help="include @pytest.mark.isolated tests (run each file alone)",
    )


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-isolated"):
        return
    selected = []
    deselected = []
    for item in items:
        if item.get_closest_marker("isolated"):
            deselected.append(item)
        else:
            selected.append(item)
    if deselected:
        # Skip markers count as suite skips; these GUI tests should be excluded from batch runs entirely.
        items[:] = selected
        config.hook.pytest_deselected(items=deselected)
