"""Design mode: keyboard-driven single-selection layout editing for the UI.

Press F12 (or click DESIGN) to enter design mode. Then:
- Tab: cycle through registered widgets (each gets a green border)
- Arrow keys: move the selected widget (10px steps)
- Ctrl+Arrow keys: resize the selected widget
- Shift+Arrow: fine-tune move (1px steps)
- F12 again: save positions and exit

Only one widget is selected at a time. Switching to place() geometry happens
when you first move a widget, so clicking/highlighting alone never disturbs
the layout.

Positions are saved to config/settings.json under "ui_layout" when you exit
design mode, and reapplied only when you re-enter. Never on normal launch,
so a bad saved layout cannot break the app.

Usage:
    from ui.design_mode import design_mode
    design_mode.register(widget, "setup_btn", screen="main")
    design_mode.enter_design_mode(root, config)
    # ... user tabs through widgets, moves them with arrow keys ...
    design_mode.exit_design_mode()   # saves layout to config
"""

from __future__ import annotations

import logging
import tkinter as tk

from core.config import AppConfig

log = logging.getLogger(__name__)

# Step sizes for arrow-key moves.
_MOVE_STEP = 10
_MOVE_STEP_FINE = 1

# Step sizes for Ctrl+arrow resizes.
_RESIZE_STEP = 10

# Border colour used while in design mode.
_DESIGN_BORDER = "#00ff00"

# Widget classes registerable for design mode (all CTk classes incl. frames).
_DRAGGABLE_CLASSES = (
    "CTkButton", "CTkLabel", "CTkEntry", "CTkCheckBox", "CTkComboBox",
    "CTkFrame", "CTkTextbox", "CTkScrollbar", "CTkProgressBar",
    "CTkRadioButton", "CTkSegmentedButton", "CTkOptionMenu",
    "CTkSwitch", "CTkSlider",
)

# Movement step sizes keyed by modifier.
_MOVE_STEP_SIZES = {
    "": _MOVE_STEP,       # plain arrow
    "Shift": _MOVE_STEP_FINE,   # fine-tune
    "Control": _MOVE_STEP,      # Ctrl+arrow = resize (handled separately)
}


class DesignModeManager:
    """Manages keyboard-driven single-selection drag-and-drop design mode."""

    def __init__(self) -> None:
        self._active = False
        self._root = None
        self._config = None
        # name -> {"widget": widget, "screen": str, "resizable": bool}
        self._widgets: dict[str, dict] = {}
        # Currently selected widget (name) - only one at a time.
        self._selected: str | None = None
        # Ordered list of widget names for Tab cycling.
        self._order: list[str] = []
        # widget -> original border_width before design mode
        self._orig_borders: dict = {}
        # widget -> original command before design mode (buttons/radios/checkboxes)
        self._orig_commands: dict = {}
        # set of widgets already switched to place() geometry
        self._placed: set = set()

    # ------------------------------------------------------------------ public

    def register(
        self,
        widget,
        name: str,
        screen: str = "main",
        resizable: bool = False,
    ):
        """Register a widget for design-mode dragging (and optionally resizing)."""
        self._widgets[name] = {
            "widget": widget,
            "screen": screen,
            "resizable": resizable,
        }
        log.info("DESIGN_REGISTER name=[%s] screen=[%s] resizable=[%s]", name, screen, resizable)
        return widget

    def register_tree(self, parent, screen: str = "main", resizable: bool = False) -> int:
        """Recursively register all leaf widgets under *parent* for design mode.

        Registers CTk leaf widgets while deliberately skipping CTkFrame containers.
        Moving a container to place() would detach a nested pack/grid layout and
        blank or rearrange the rest of that screen. Returns the number registered.
        """
        count = 0

        def _walk(widget):
            nonlocal count
            try:
                children = widget.winfo_children()
            except tk.TclError:
                return
            for child in children:
                try:
                    cls = type(child).__name__
                except tk.TclError:
                    continue
                if cls in _DRAGGABLE_CLASSES and cls != "CTkFrame":
                    name = f"{screen}:{cls}:{count}"
                    try:
                        self.register(child, name, screen=screen, resizable=False)
                        count += 1
                    except tk.TclError:
                        pass
                _walk(child)

        _walk(parent)
        return count

    def _rebuild_order(self) -> None:
        """Rebuild the Tab cycling order from current registrations."""
        self._order = list(self._widgets.keys())

    def enter_design_mode(self, root, config=None) -> None:
        """Enter design mode: add keyboard bindings to all registered widgets.
        Nothing moves until the user tabs to and moves a widget."""
        if self._active:
            return
        self._active = True
        self._root = root
        self._config = config
        self._selected = None
        self._placed = set()
        self._rebuild_order()

        # Root-level keyboard bindings - reliable, no CustomTkinter issues.
        root.bind_all("<Tab>", self._on_tab, add="+")
        root.bind_all("<Key>", self._on_key, add="+")

        log.info("DESIGN_MODE_ENTER widgets=[%s]", ", ".join(sorted(self._widgets.keys())))
        for name, info in self._widgets.items():
            widget = info["widget"]
            try:
                self._add_design_styling(widget, name)
            except Exception as e:
                log.warning("DESIGN_STYLE_FAILED name=[%s] error=[%s]", name, e)
                continue

    def _add_design_styling(self, widget, name: str) -> None:
        """Record original border width for a widget."""
        try:
            self._orig_borders[widget] = int(widget.cget("border_width") or 0)
        except (tk.TclError, ValueError):
            self._orig_borders[widget] = 0

    def exit_design_mode(self) -> None:
        """Exit design mode: clear selection, remove styling/bindings."""
        if not self._active:
            return
        self._active = False
        log.info("DESIGN_MODE_EXIT registered=[%s] placed=[%s] selected=[%s]",
                 len(self._widgets), len(self._placed), self._selected or "none")
        # Remove keyboard bindings.
        try:
            self._root.unbind_all("<Tab>")
        except tk.TclError:
            pass
        try:
            self._root.unbind_all("<Key>")
        except tk.TclError:
            pass
        # Restore all button/radio/checkbox commands first.
        self.set_command_state(enabled=True)
        # Save the current layout before clearing.
        if self._config is not None:
            self.save_layout(self._config)
        # Deselect the currently selected widget.
        if self._selected:
            self._deselect(self._selected)
            self._selected = None
        self._root = None

    def set_command_state(self, enabled: bool) -> None:
        """Enable or disable commands for all registered command widgets
        (CTkButton, CTkRadioButton, CTkCheckBox).

        While in design mode, widget commands are replaced with a no-op so
        clicking only selects the widget instead of triggering its action.
        On exit, original commands are restored."""
        log.info("DESIGN_COMMANDS enabled=[%s]", enabled)
        count = 0
        for _name, info in self._widgets.items():
            widget = info["widget"]
            try:
                cls = type(widget).__name__
            except tk.TclError:
                continue
            if cls not in ("CTkButton", "CTkRadioButton", "CTkCheckBox"):
                continue
            count += 1
            try:
                if enabled:
                    cmd = self._orig_commands.pop(widget, None)
                    if cmd is not None:
                        try:
                            widget.configure(command=cmd)
                            log.info("DESIGN_COMMAND_RESTORE name=[%s] cls=[%s]", _name, cls)
                        except (tk.TclError, ValueError):
                            pass
                else:
                    try:
                        self._orig_commands[widget] = widget.cget("command")
                    except (tk.TclError, ValueError):
                        self._orig_commands[widget] = None
                    try:
                        widget.configure(command=lambda: None)
                        log.info("DESIGN_COMMAND_SUPPRESS name=[%s] cls=[%s]", _name, cls)
                    except (tk.TclError, ValueError):
                        pass
            except (tk.TclError, ValueError):
                pass
        log.info("DESIGN_COMMANDS widgets=[%s] enabled=[%s]", count, enabled)

    def save_layout(self, config: AppConfig) -> None:
        """Save current widget positions to config.settings["ui_layout"]."""
        layout: dict = {}
        for name, info in self._widgets.items():
            widget = info["widget"]
            screen = info["screen"]
            try:
                x = widget.winfo_x()
                y = widget.winfo_y()
                w = widget.winfo_width()
                h = widget.winfo_height()
                if w > 0 and h > 0:
                    layout.setdefault(screen, {})[name] = {"x": x, "y": y, "w": w, "h": h}
                    log.info(
                        "DESIGN_MOVE screen=[%s] name=[%s] x=[%s] y=[%s] w=[%s] h=[%s]",
                        screen, name, x, y, w, h,
                    )
            except tk.TclError:
                continue
        config.ui_layout = layout
        config.save()
        log.info("DESIGN_LAYOUT_SAVED screens=[%s]", ", ".join(sorted(layout.keys())))

    def load_layout(self, config: AppConfig) -> None:
        """Apply saved positions to registered widgets (place geometry).

        Only called explicitly when selecting a widget - never on normal
        launch, so a bad saved layout cannot break the app."""
        layout = config.ui_layout or {}
        applied = []
        for name, info in self._widgets.items():
            widget = info["widget"]
            screen = info["screen"]
            pos = layout.get(screen, {}).get(name)
            if not pos:
                continue
            try:
                self._switch_to_place(widget)
                widget.place(x=pos["x"], y=pos["y"])
                if "w" in pos and "h" in pos:
                    try:
                        widget.configure(width=pos["w"], height=pos["h"])
                    except tk.TclError:
                        pass
                self._placed.add(widget)
                applied.append(name)
                log.info(
                    "DESIGN_LAYOUT_APPLY screen=[%s] name=[%s] x=[%s] y=[%s] w=[%s] h=[%s]",
                    screen, name, pos["x"], pos["y"], pos["w"], pos["h"],
                )
            except tk.TclError:
                continue
        log.info("DESIGN_LAYOUT_APPLIED count=[%s] widgets=[%s]", len(applied), ", ".join(applied))

    # ------------------------------------------------------------------ keyboard

    def _on_tab(self, event) -> str:
        """Cycle to the next registered widget. Returns 'break' to prevent
        default Tab focus traversal."""
        if not self._active or not self._order:
            return None
        # Deselect current.
        if self._selected:
            self._deselect(self._selected)
        # Find next index.
        try:
            current_idx = self._order.index(self._selected) if self._selected else -1
        except ValueError:
            current_idx = -1
        next_idx = (current_idx + 1) % len(self._order)
        name = self._order[next_idx]
        widget = self._widgets[name]["widget"]
        self._selected = name
        try:
            self._select_widget(widget, name)
        except Exception as e:
            log.error("DESIGN_SELECT_FAILED name=[%s] error=[%s]", name, e)
            self._selected = None
            return None
        log.info("DESIGN_SELECT screen=[%s] name=[%s]", self._widgets[name]["screen"], name)
        return "break"

    def _on_key(self, event) -> str | None:
        """Handle arrow keys for move/resize of the selected widget."""
        if not self._active or self._selected is None:
            return None
        keysym = event.keysym
        if keysym not in ("Up", "Down", "Left", "Right"):
            return None

        state = event.state
        shift = bool(state & 0x0001)   # Shift mask
        control = bool(state & 0x0004)  # Control mask

        # Ctrl+arrow = resize; otherwise move.
        if control:
            self._do_resize(keysym, shift)
        else:
            self._do_move(keysym, shift)
        return "break"

    def _do_move(self, keysym: str, fine: bool) -> None:
        """Move the selected widget by arrow key."""
        name = self._selected
        info = self._widgets[name]
        widget = info["widget"]
        step = _MOVE_STEP_FINE if fine else _MOVE_STEP
        dx = dy = 0
        if keysym == "Left":
            dx = -step
        elif keysym == "Right":
            dx = step
        elif keysym == "Up":
            dy = -step
        elif keysym == "Down":
            dy = step
        # Switch to place() on first move - clicking/highlighting alone
        # never disturbs the layout.
        if widget not in self._placed:
            self._switch_to_place(widget)
            log.info("DESIGN_PLACE_ON_MOVE name=[%s] switched to place()", name)
        try:
            x = widget.winfo_x() + dx
            y = widget.winfo_y() + dy
            widget.place(x=x, y=y)
            log.info("DESIGN_MOVE_KEY name=[%s] keysym=[%s] dx=[%s] dy=[%s] final_x=[%s] final_y=[%s]",
                     name, keysym, dx, dy, x, y)
        except tk.TclError:
            pass

    def _do_resize(self, keysym: str, fine: bool) -> None:
        """Resize the selected widget by Ctrl+arrow key."""
        name = self._selected
        info = self._widgets[name]
        if not info["resizable"]:
            log.info("DESIGN_RESIZE_NOT_RESIZABLE name=[%s]", name)
            return
        widget = widget = info["widget"]
        step = _MOVE_STEP_FINE if fine else _RESIZE_STEP
        dw = dh = 0
        if keysym == "Left":
            dw = -step
        elif keysym == "Right":
            dw = step
        elif keysym == "Up":
            dh = -step
        elif keysym == "Down":
            dh = step
        if widget not in self._placed:
            self._switch_to_place(widget)
            log.info("DESIGN_PLACE_ON_RESIZE name=[%s] switched to place()", name)
        try:
            w = max(40, widget.winfo_width() + dw)
            h = max(30, widget.winfo_height() + dh)
            widget.configure(width=w, height=h)
            log.info("DESIGN_RESIZE_KEY name=[%s] keysym=[%s] dw=[%s] dh=[%s] final_w=[%s] final_h=[%s]",
                     name, keysym, dw, dh, w, h)
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ selection

    def select_widget(self, widget, name: str) -> None:
        """Select a widget for editing: highlight it in green, capture geometry
        for later place() switch. Deselects any previous selection."""
        if not self._active:
            return
        if self._selected == name:
            # Clicking/tabbing the same widget again deselects it.
            self._deselect(name)
            self._selected = None
            log.info("DESIGN_DESELECT name=[%s]", name)
            return
        # Deselect previous.
        if self._selected:
            self._deselect(self._selected)
        # Select the new widget.
        self._selected = name
        try:
            self._select_widget(widget, name)
        except Exception as e:
            log.error("DESIGN_SELECT_FAILED name=[%s] error=[%s]", name, e)
            self._selected = None
            return
        log.info("DESIGN_SELECT screen=[%s] name=[%s]", self._widgets[name]["screen"], name)

    def _select_widget(self, widget, name: str) -> None:
        """Highlight widget in green, capture geometry for later place() switch.
        Does NOT switch to place() yet - that happens on first move/resize,
        so clicking/tabbing alone never disturbs the layout."""
        info = self._widgets[name]
        info["_saved_x"] = widget.winfo_x()
        info["_saved_y"] = widget.winfo_y()
        info["_saved_w"] = widget.winfo_width()
        info["_saved_h"] = widget.winfo_height()
        # Mark as not-yet-placed; _switch_to_place() will switch on first move.
        self._placed.discard(widget)

        # Add green border. Some widgets (e.g. CTkScrollbar) don't support it.
        try:
            widget.configure(border_width=2, border_color=_DESIGN_BORDER)
        except (tk.TclError, ValueError):
            pass

        # Resize handle (frames only).
        if info.get("resizable"):
            from ui.theme import CTkFrame
            handle = CTkFrame(widget, fg_color=_DESIGN_BORDER, width=12, height=12, corner_radius=2)
            handle.place(relx=1.0, rely=1.0, anchor="se")
            self._handles[widget] = handle

    def _deselect(self, name: str) -> None:
        """Remove green border and drag/resize bindings from a widget."""
        info = self._widgets.get(name)
        if not info:
            return
        widget = info["widget"]
        try:
            widget.configure(border_width=self._orig_borders.get(widget, 0), border_color="")
        except (tk.TclError, ValueError):
            pass
        handle = self._handles.pop(widget, None)
        if handle is not None:
            try:
                handle.destroy()
            except tk.TclError:
                pass

    def _switch_to_place(self, widget) -> None:
        """Move a widget from grid()/pack() to place() at its captured screen
        position with its captured size. Only done once per widget."""
        if widget in self._placed:
            return
        # Find the name for this widget to get saved geometry.
        name = None
        for n, info in self._widgets.items():
            if info["widget"] is widget:
                name = n
                break
        x = 0
        y = 0
        w = 0
        h = 0
        if name:
            info = self._widgets[name]
            x = info.get("_saved_x", 0)
            y = info.get("_saved_y", 0)
            w = info.get("_saved_w", 0)
            h = info.get("_saved_h", 0)
        try:
            widget.grid_forget()
        except tk.TclError:
            pass
        try:
            widget.pack_forget()
        except tk.TclError:
            pass
        try:
            widget.place_forget()
        except tk.TclError:
            pass
        # CustomTkinter needs explicit width/height in place() - set them
        # before placing so the widget doesn't collapse to 1x1 and vanish.
        if w > 0 and h > 0:
            try:
                widget.configure(width=w, height=h)
            except tk.TclError:
                pass
        else:
            try:
                cw = widget.winfo_width()
                ch = widget.winfo_height()
                if cw > 0 and ch > 0:
                    widget.configure(width=cw, height=ch)
                else:
                    widget.configure(width=max(40, w), height=max(30, h))
            except tk.TclError:
                pass
        try:
            widget.place(x=x, y=y)
        except tk.TclError as e:
            log.warning("DESIGN_PLACE_FAILED name=[%s] error=[%s]", name, e)
            pass
        self._placed.add(widget)
        log.info(
            "DESIGN_PLACE name=[%s] screen=[%s] x=[%s] y=[%s] w=[%s] h=[%s]",
            name, self._widgets[name]["screen"], x, y, w, h,
        )


design_mode = DesignModeManager()
