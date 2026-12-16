"""Focused design-mode regression checks for layout loading and container safety.

2026-12-16: Fake roots now cover polling and bind-all hooks used by mouse editing.
"""

from types import SimpleNamespace

from ui.design_mode import DesignModeManager


class _FakeWidget:
    def __init__(self, x=10, y=20, w=100, h=50, children=None):
        self.x = x
        self.y = y
        self.w = w
        self.h = h
        self.children = list(children or [])
        self.placed = []
        self.configured = {}
        self.grid_forgotten = False
        self.pack_forgotten = False

    def winfo_children(self):
        return self.children

    def winfo_x(self):
        return self.x

    def winfo_y(self):
        return self.y

    def winfo_width(self):
        return self.w

    def winfo_height(self):
        return self.h

    def cget(self, _name):
        return 0

    def bind(self, *_args, **_kwargs):
        return None

    def configure(self, **kwargs):
        self.configured.update(kwargs)

    def grid_forget(self):
        self.grid_forgotten = True

    def pack_forget(self):
        self.pack_forgotten = True

    def place_forget(self):
        return None

    def place(self, **kwargs):
        self.placed.append(kwargs)


class CTkFrame(_FakeWidget):
    pass


class CTkButton(_FakeWidget):
    pass


class CTkEntry(_FakeWidget):
    pass


class _FakeRoot:
    def bind(self, *_args, **_kwargs):
        return None

    def bind_all(self, *_args, **_kwargs):
        return None

    def after(self, *_args, **_kwargs):
        return None


def test_enter_design_mode_applies_valid_saved_layout():
    # 2026-12-15: Prove entering design mode restores persisted geometry while
    # the normal-launch path remains unable to call this loader.
    widget = CTkButton()
    manager = DesignModeManager()
    manager.register(widget, "setup_btn", screen="main")
    config = SimpleNamespace(
        ui_layout={"main": {"setup_btn": {"x": 320, "y": 180, "w": 140, "h": 38}}},
        save=lambda: None,
    )

    manager.enter_design_mode(_FakeRoot(), config)

    assert widget.placed[-1] == {"x": 320, "y": 180}
    assert widget.configured["width"] == 140
    assert widget.configured["height"] == 38


def test_enter_design_mode_ignores_malformed_saved_layout():
    # 2026-12-15: Hand-edited or partially migrated settings must not crash
    # design mode or move a widget to a malformed coordinate.
    widget = CTkEntry()
    manager = DesignModeManager()
    manager.register(widget, "entry", screen="main")
    config = SimpleNamespace(
        ui_layout={"main": {"entry": {"x": "left", "y": None, "w": -1, "h": 20}}},
        save=lambda: None,
    )

    manager.enter_design_mode(_FakeRoot(), config)

    assert widget.placed == []


def test_register_tree_skips_frames_and_registers_leaf_widgets():
    # 2026-12-15: Container frames must stay in their pack/grid layout while
    # leaf controls are independently selectable for design editing.
    button = CTkButton()
    frame = CTkFrame(children=[button])
    parent = CTkFrame(children=[frame])
    manager = DesignModeManager()

    count = manager.register_tree(parent, screen="main")

    assert count == 1
    assert "main:CTkButton:0" in manager._widgets
    assert not any(info["widget"] is frame for info in manager._widgets.values())
