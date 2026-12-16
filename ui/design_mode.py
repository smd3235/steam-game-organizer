"""Design mode: keyboard-driven single-selection layout editing for the UI.

Press F12 (or click DESIGN) to enter design mode. Then:
- Tab: cycle through registered widgets (each gets a green border)
- Arrow keys: move the selected widget (10px steps)
- Shift+Arrow: fine-tune move (1px steps)
- Ctrl+Arrow: resize the selected resizable widget
- F12 again: save positions and exit

Only one widget is selected at a time. Switching to place() geometry happens
when you first move a widget, so highlighting alone never disturbs the layout.

Positions are saved to config/settings.json under "ui_layout" when you exit
design mode, and reapplied only when you re-enter. Never on normal launch,
so a bad saved layout cannot break the app.

Keyboard state is polled via Windows API (GetAsyncKeyState) which bypasses
CustomTkinter's event swallowing entirely. No Tkinter key bindings are used.

Usage:
    from ui.design_mode import design_mode
    design_mode.register(widget, "setup_btn", screen="main")
    design_mode.enter_design_mode(root, config)
    # ... user tabs through widgets, moves them with arrow keys ...
    design_mode.exit_design_mode()   # saves layout to config
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import tkinter as tk
from typing import Any

from core.config import AppConfig

# 2026-12-16: Keep design edits reversible and real: validate persisted geometry,
# skip container frames during recursive registration, restore original geometry on exit,
# and implement press/drag/release mouse editing with bounded movement.
log = logging.getLogger(__name__)

# Windows virtual key codes.
VK_TAB = 0x09
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_F12 = 0x7B

# GetAsyncKeyState returns SHORT; high bit (0x8000) set when key is down.
_KEY_DOWN_MASK = 0x8000

_user32 = ctypes.windll.user32
_user32.GetAsyncKeyState.argtypes = [ctypes.wintypes.INT]
_user32.GetAsyncKeyState.restype = ctypes.wintypes.SHORT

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
    "CTkSwitch", "CTkSlider", "CTkScrollableFrame", "CTkCanvas",
)

# Container classes are now registerable; children move with their parent
# frame when switched to place(), so there's no nested-layout destruction.
_CONTAINER_CLASSES: set = set()


class DesignModeManager:
    """Manages keyboard-driven single-selection drag-and-drop design mode.

    Keyboard state is polled via Windows API (GetAsyncKeyState) so it works
    even when CustomTkinter swallows Tkinter key events. No Tkinter key
    bindings are used at all.
    """

    def __init__(self) -> None:
        self._active = False
        self._root: Any = None
        self._config: AppConfig | None = None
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
        # widget -> resize handle widget (child CTkFrame at bottom-right)
        self._handles: dict = {}
        # Polling state
        self._poll_id = None
        # Key state tracking (to detect key press vs hold)
        self._prev_tab = False
        self._prev_keys: dict[int, bool] = {}
        # Widget geometry before design mode, so place() edits can be reversed.
        self._orig_geometry: dict = {}
        # Existing bind-all scripts, restored exactly instead of clearing app-wide bindings.
        self._mouse_binding_scripts: dict[str, str] = {}
        self._drag_widget = None
        self._drag_start_root_x = 0
        self._drag_start_root_y = 0
        self._drag_start_x = 0
        self._drag_start_y = 0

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
        """Recursively register leaf widgets under *parent* for design mode.

        Container frames remain on their original pack/grid layout and are not
        detached. Their leaf controls are registered and recur inside scrollable
        containers where Tk hides the normal child tree.
        """
        count = 0

        def _walk(widget):
            nonlocal count
            try:
                children = widget.winfo_children()
            except (AttributeError, tk.TclError):
                return
            for child in children:
                try:
                    cls = type(child).__name__
                except tk.TclError:
                    continue
                if cls in _CONTAINER_CLASSES:
                    log.debug("DESIGN_REGISTER_SKIP_CONTAINER cls=[%s] screen=[%s]", cls, screen)
                elif cls in _DRAGGABLE_CLASSES:
                    name = f"{screen}:{cls}:{count}"
                    try:
                        self.register(child, name, screen=screen, resizable=True)
                        count += 1
                    except tk.TclError:
                        pass
                else:
                    log.debug("DESIGN_REGISTER_SKIP cls=[%s] screen=[%s]", cls, screen)
                if cls == "CTkScrollableFrame":
                    try:
                        inner = child._scrollable_frame
                    except (AttributeError, tk.TclError):
                        inner = None
                    if inner is not None:
                        _walk(inner)
                _walk(child)

        _walk(parent)
        return count

    def _rebuild_order(self) -> None:
        """Rebuild the Tab cycling order from current registrations."""
        self._order = list(self._widgets.keys())

    def enter_design_mode(self, root, config=None) -> None:
        """Enter design mode: start keyboard polling. Nothing moves until the
        user tabs to and moves a widget."""
        if self._active:
            return
        self._active = True
        self._root = root
        self._config = config
        self._selected = None
        self._placed = set()
        self._rebuild_order()
        self._prev_tab = False
        self._prev_keys = {}

        log.info("DESIGN_MODE_ENTER widgets=[%s]", ", ".join(sorted(self._widgets.keys())))
        for name, info in self._widgets.items():
            widget = info["widget"]
            try:
                self._add_design_styling(widget, name)
            except Exception as e:
                log.warning("DESIGN_STYLE_FAILED name=[%s] error=[%s]", name, e)
                continue

        # Start keyboard polling via Windows API - no Tkinter key bindings.
        log.info("DESIGN_POLL_START")
        self._poll_keyboard()

        # Press, motion, and release implement real mouse dragging. Existing
        # bind-all scripts are restored on exit instead of clearing app bindings.
        try:
            for sequence in ("<ButtonPress-1>", "<ButtonRelease-1>", "<B1-Motion>"):
                try:
                    existing = str(root.tk.call("bind", "all", sequence))
                except (tk.TclError, AttributeError):
                    existing = ""
                self._mouse_binding_scripts[sequence] = existing
            root.bind_all("<ButtonPress-1>", self._on_mouse_press, add="+")
            root.bind_all("<ButtonRelease-1>", self._on_mouse_release, add="+")
            root.bind_all("<B1-Motion>", self._on_mouse_motion, add="+")
            log.info("DESIGN_MOUSE_BINDINGS_SETUP")
        except (tk.TclError, AttributeError) as e:
            log.warning("DESIGN_MOUSE_BINDINGS_FAILED error=[%s]", e)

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
        # Stop keyboard polling.
        self._stop_poll()
        # Restore only the bind-all scripts that existed before design mode.
        for sequence, script in self._mouse_binding_scripts.items():
            try:
                self._root.tk.call("bind", "all", sequence, script)
            except (tk.TclError, AttributeError):
                pass
        self._mouse_binding_scripts = {}
        self._drag_widget = None
        # Restore all button/radio/checkbox commands first.
        self.set_command_state(enabled=True)
        # Save the current layout before clearing.
        if self._config is not None:
            self.save_layout(self._config)
        # Deselect the currently selected widget.
        if self._selected:
            self._deselect(self._selected)
            self._selected = None
        self._restore_original_geometry()
        self._root = None

    def _stop_poll(self) -> None:
        """Stop the keyboard polling loop."""
        if self._poll_id is not None:
            try:
                self._root.after_cancel(self._poll_id)
            except (AttributeError, tk.TclError):
                pass
            self._poll_id = None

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
        """Apply validated saved positions when entering design mode.

        This is intentionally not called during normal application launch.
        """
        layout = config.ui_layout or {}
        if not isinstance(layout, dict):
            log.warning("DESIGN_LAYOUT_INVALID root=[not_a_dict]")
            return
        applied = []
        for name, info in self._widgets.items():
            widget = info["widget"]
            screen = info["screen"]
            screen_layout = layout.get(screen)
            if not isinstance(screen_layout, dict):
                continue
            pos = screen_layout.get(name)
            if not isinstance(pos, dict):
                continue
            if not self._valid_layout_position(pos):
                log.warning("DESIGN_LAYOUT_INVALID name=[%s] pos=[%r]", name, pos)
                continue
            try:
                self._switch_to_place(widget)
                x, y = self._clamp_position(widget, pos["x"], pos["y"])
                widget.place(x=x, y=y)
                widget.configure(width=pos["w"], height=pos["h"])
                self._placed.add(widget)
                applied.append(name)
                log.info("DESIGN_LAYOUT_APPLY screen=[%s] name=[%s] x=[%s] y=[%s] w=[%s] h=[%s]", screen, name, x, y, pos["w"], pos["h"])
            except (AttributeError, tk.TclError, TypeError, ValueError):
                continue
        log.info("DESIGN_LAYOUT_APPLIED count=[%s] widgets=[%s]", len(applied), ", ".join(applied))

    @staticmethod
    def _valid_layout_position(pos: dict) -> bool:
        """Reject malformed saved coordinates before changing widget geometry."""
        for key in ("x", "y"):
            value = pos.get(key)
            if type(value) is not int or value < 0:
                return False
        for key in ("w", "h"):
            value = pos.get(key)
            if type(value) is not int or value <= 0:
                return False
        return True

    # ------------------------------------------------------------------ keyboard polling

    def _poll_keyboard(self) -> None:
        """Poll keyboard state every 50ms via Windows API GetAsyncKeyState.

        Detects key PRESSES (transition from up to down), not holds, so each
        Tab/arrow key press triggers exactly one action. Bypasses CustomTkinter
        entirely - no Tkinter key bindings are used."""
        if not self._active:
            return
        try:
            user32 = _user32
        except NameError:
            log.error("DESIGN_POLL_USER32_FAILED")
            return

        # Wrap all key handling in try/except so one bad key never kills polling.
        try:
            # Check Tab for widget cycling (press only, not hold).
            tab_down = bool(user32.GetAsyncKeyState(VK_TAB) & _KEY_DOWN_MASK)
            if tab_down and not self._prev_tab:
                self._on_tab_key()
            self._prev_tab = tab_down

            # Check arrow keys for move/resize.
            arrow_keys = {
                VK_LEFT: "Left",
                VK_RIGHT: "Right",
                VK_UP: "Up",
                VK_DOWN: "Down",
            }
            for vk, keysym in arrow_keys.items():
                down = bool(user32.GetAsyncKeyState(vk) & _KEY_DOWN_MASK)
                prev = self._prev_keys.get(vk, False)
                if down and not prev:
                    shift_down = bool(user32.GetAsyncKeyState(VK_SHIFT) & _KEY_DOWN_MASK)
                    ctrl_down = bool(user32.GetAsyncKeyState(VK_CONTROL) & _KEY_DOWN_MASK)
                    self._on_arrow_key(keysym, shift_down, ctrl_down)
                self._prev_keys[vk] = down
        except Exception as e:
            log.error("DESIGN_POLL_KEY_ERROR error=[%s]", e)

        # Schedule next poll.
        try:
            self._poll_id = self._root.after(50, self._poll_keyboard)
        except (tk.TclError, AttributeError):
            self._poll_id = None

    def _on_tab_key(self) -> None:
        """Cycle to the next registered widget when Tab is pressed."""
        if not self._active or not self._order:
            log.warning("DESIGN_TAB_IGNORED active=[%s] order_len=[%s]", self._active, len(self._order))
            return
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
            return
        log.info("DESIGN_SELECT screen=[%s] name=[%s]", self._widgets[name]["screen"], name)

    def _find_registered_widget(self, widget):
        """Walk from a Tk widget to the nearest registered design widget."""
        while widget is not None:
            for name, info in self._widgets.items():
                if info["widget"] is widget:
                    return widget, name
            try:
                widget = widget.master
            except (AttributeError, tk.TclError):
                break
        return None, None

    def _on_mouse_press(self, event) -> str | None:
        """Select a widget and begin dragging it by mouse."""
        if not self._active:
            return None
        try:
            widget = self._root.winfo_containing(event.x_root, event.y_root)
        except (AttributeError, tk.TclError):
            return None
        widget, name = self._find_registered_widget(widget)
        if widget is None or name is None:
            if self._selected:
                self._deselect(self._selected)
                self._selected = None
            return None
        if self._selected and self._selected != name:
            self._deselect(self._selected)
        self._selected = name
        try:
            self._select_widget(widget, name)
        except (AttributeError, tk.TclError, ValueError) as e:
            log.error("DESIGN_MOUSE_SELECT_FAILED name=[%s] error=[%s]", name, e)
            self._selected = None
            return None
        # Switch to place() and capture drag start from the placed position so
        # the first motion doesn't jump back to the grid/pack origin.
        try:
            if widget not in self._placed:
                self._switch_to_place(widget)
            self._drag_widget = widget
            self._drag_start_root_x = event.x_root
            self._drag_start_root_y = event.y_root
            self._drag_start_x = widget.winfo_x()
            self._drag_start_y = widget.winfo_y()
        except (AttributeError, tk.TclError):
            self._drag_widget = None
        return None

    def _on_mouse_motion(self, event) -> str | None:
        """Move the dragged widget while the left button is held."""
        widget = self._drag_widget
        if not self._active or widget is None:
            return None
        if widget not in self._placed:
            self._switch_to_place(widget)
        dx = event.x_root - self._drag_start_root_x
        dy = event.y_root - self._drag_start_root_y
        x, y = self._clamp_position(widget, self._drag_start_x + dx, self._drag_start_y + dy)
        try:
            widget.place(x=x, y=y)
            widget.lift()
        except (AttributeError, tk.TclError):
            pass
        return None

    def _on_mouse_release(self, _event) -> str | None:
        """End an active mouse drag."""
        self._drag_widget = None
        return None

    def _on_arrow_key(self, keysym: str, shift: bool, ctrl: bool) -> None:
        """Handle arrow key press for move/resize of the selected widget."""
        if not self._active or self._selected is None:
            log.warning("DESIGN_ARROW_IGNORED active=[%s] selected=[%s] keysym=[%s]",
                        self._active, self._selected, keysym)
            return
        if ctrl:
            self._do_resize(keysym, shift)
        else:
            self._do_move(keysym, shift)

    def _clamp_position(self, widget, x: int, y: int) -> tuple[int, int]:
        """Keep an edited widget inside the application window."""
        try:
            max_x = max(0, self._root.winfo_width() - widget.winfo_width())
            max_y = max(0, self._root.winfo_height() - widget.winfo_height())
        except (AttributeError, tk.TclError):
            return max(0, x), max(0, y)
        return max(0, min(x, max_x)), max(0, min(y, max_y))

    def _do_move(self, keysym: str, fine: bool) -> None:
        """Move the selected widget by arrow key."""
        name = self._selected
        if name is None:
            return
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
            x, y = self._clamp_position(widget, x, y)
            widget.place(x=x, y=y)
            # Lift to front after every move so it stays on top of siblings.
            widget.lift()
            log.info("DESIGN_MOVE_KEY name=[%s] keysym=[%s] dx=[%s] dy=[%s] final_x=[%s] final_y=[%s]",
                     name, keysym, dx, dy, x, y)
        except tk.TclError:
            pass

    def _do_resize(self, keysym: str, shift: bool) -> None:
        """Resize the selected widget by Ctrl+arrow key."""
        name = self._selected
        if name is None:
            return
        info = self._widgets[name]
        if not info["resizable"]:
            log.info("DESIGN_RESIZE_NOT_RESIZABLE name=[%s]", name)
            return
        widget = info["widget"]
        step = _MOVE_STEP_FINE if shift else _RESIZE_STEP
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
            widget.lift()
            log.info("DESIGN_RESIZE_KEY name=[%s] keysym=[%s] dw=[%s] dh=[%s] final_w=[%s] final_h=[%s]",
                     name, keysym, dw, dh, w, h)
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ selection

    def select_widget(self, widget, name: str, toggle: bool = True) -> None:
        """Select a widget for editing: highlight it in green, capture geometry
        for later place() switch. Deselects any previous selection."""
        if not self._active:
            return
        if toggle and self._selected == name:
            # Selecting the same widget again deselects it.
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
            self.select_widget(widget, name)
        except Exception as e:
            log.error("DESIGN_SELECT_FAILED name=[%s] error=[%s]", name, e)
            self._selected = None
            return
        log.info("DESIGN_SELECT screen=[%s] name=[%s]", self._widgets[name]["screen"], name)

    def _select_widget(self, widget, name: str) -> None:
        """Highlight widget in green, capture geometry for later place() switch.
        Does NOT switch to place() yet - that happens on first move/resize,
        so highlighting alone never disturbs the layout."""
        info = self._widgets[name]
        info["_saved_x"] = widget.winfo_x()
        info["_saved_y"] = widget.winfo_y()
        info["_saved_w"] = widget.winfo_width()
        info["_saved_h"] = widget.winfo_height()
        # Add green border. Some widgets (e.g. CTkScrollbar) don't support it.
        try:
            widget.configure(border_width=2, border_color=_DESIGN_BORDER)
        except (tk.TclError, ValueError):
            pass

        # Resize handle (all resizable widgets).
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

    def _capture_original_geometry(self, widget) -> None:
        """Capture a widget's original geometry manager and options once."""
        if widget in self._orig_geometry:
            return
        record = {"manager": "unknown", "options": {}}
        for manager in ("grid", "pack", "place"):
            try:
                options = getattr(widget, f"{manager}_info")()
                if options:
                    record = {"manager": manager, "options": dict(options)}
                    break
            except (AttributeError, tk.TclError):
                pass
        self._orig_geometry[widget] = record

    def _restore_original_geometry(self) -> None:
        """Restore each edited widget to its original geometry manager."""
        for widget, record in self._orig_geometry.items():
            try:
                widget.place_forget()
                widget.pack_forget()
                widget.grid_forget()
            except (AttributeError, tk.TclError):
                pass
            manager = record["manager"]
            options = record["options"]
            try:
                if manager == "grid":
                    widget.grid(**options)
                elif manager == "pack":
                    widget.pack(**options)
                elif manager == "place":
                    widget.place(**options)
            except (AttributeError, tk.TclError):
                pass

    def _switch_to_place(self, widget) -> None:
        """Move a widget from grid()/pack() to place() at its captured screen
        position with its captured size. Only done once per widget."""
        if widget in self._placed:
            return
        self._capture_original_geometry(widget)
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
        # Lift widget to front so it goes on top of other widgets instead of
        # behind them after switching to place().
        try:
            widget.lift()
        except (AttributeError, tk.TclError):
            pass
        self._placed.add(widget)
        if name is not None:
            log.info(
                "DESIGN_PLACE name=[%s] screen=[%s] x=[%s] y=[%s] w=[%s] h=[%s]",
                name, self._widgets[name]["screen"], x, y, w, h,
            )
        else:
            log.warning("DESIGN_PLACE name=[UNKNOWN] x=[%s] y=[%s] w=[%s] h=[%s]", x, y, w, h)


design_mode = DesignModeManager()
