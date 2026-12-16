"""Design mode: single-selection drag-and-drop layout editing for the UI.

Press F12 (or click DESIGN) to enter design mode. Then click any registered
widget - it gets highlighted in green and becomes draggable/resizable. Click
another widget and the highlight moves to it. Only one widget is selected at
a time, so switching it to place() never breaks the rest of the layout.

Button commands are suppressed while in design mode - clicking only selects.

Positions are saved to config/settings.json under "ui_layout" when you exit
design mode, and reapplied only when you re-enter. Never on normal launch,
so a bad saved layout cannot break the app.

Usage:
    from ui.design_mode import design_mode
    design_mode.register(widget, "setup_btn", screen="main")
    design_mode.enter_design_mode(root, config)
    # ... user clicks a widget (green border), drags it ...
    design_mode.exit_design_mode()   # saves layout to config
"""

from __future__ import annotations

import logging
import tkinter as tk
from pathlib import Path

from core.config import AppConfig

log = logging.getLogger(__name__)

# Debug file path - inside the project root's temp/ directory (gitignored).
DEBUG_PATH = Path(__file__).resolve().parent.parent / "temp" / "design_debug.txt"

# Motion threshold (pixels) below which a press is treated as a click, not a drag.
_DRAG_THRESHOLD = 6

# Handle size in pixels.
_HANDLE_SIZE = 12

# Border colour used while in design mode.
_DESIGN_BORDER = "#00ff00"

# Widget classes registerable for design mode (all CTk classes incl. frames).
_DRAGGABLE_CLASSES = (
    "CTkButton", "CTkLabel", "CTkEntry", "CTkCheckBox", "CTkComboBox",
    "CTkFrame", "CTkTextbox", "CTkScrollbar", "CTkProgressBar",
    "CTkRadioButton", "CTkSegmentedButton", "CTkOptionMenu",
    "CTkSwitch", "CTkSlider",
)


class DesignModeManager:
    """Manages single-selection drag-and-drop design mode for UI widgets."""

    def __init__(self) -> None:
        self._active = False
        self._root = None
        self._config = None
        # name -> {"widget": widget, "screen": str, "resizable": bool}
        self._widgets: dict[str, dict] = {}
        # Currently selected widget (name) - only one at a time.
        self._selected: str | None = None
        # widget -> drag start data
        self._drag_data: dict = {}
        # widget -> resize start data
        self._resize_data: dict = {}
        # widget -> resize handle widget (child CTkFrame at bottom-right)
        self._handles: dict = {}
        # widget -> original border_width before design mode
        self._orig_borders: dict = {}
        # widget -> original command before design mode (buttons only)
        self._orig_commands: dict = {}
        # set of widgets already switched to place() geometry
        self._placed: set = set()
        # Hover tracking (polling-based, doesn't rely on event propagation)
        self._hover_widget = None
        self._hover_name = None
        self._poll_id = None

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
        """Recursively register all widgets under *parent* for design mode.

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
                # 2026-12-15: Skip CTkFrame containers while recursively registering
                # leaf widgets; moving a container would destroy its nested layout.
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

    def enter_design_mode(self, root, config=None) -> None:
        """Enter design mode: add click bindings to all registered widgets.
        Saved positions are applied first; no unselected widget moves."""
        # Direct file debug - bypass logging system
        try:
            with open(DEBUG_PATH, "a") as f:
                f.write(f"ENTER_DESIGN_MODE active={self._active} root={root}\n")
        except Exception:
            pass
        if self._active:
            return
        self._active = True
        self._root = root
        self._config = config
        self._selected = None
        self._placed = set()
        self._hover_widget = None
        self._hover_name = None
        self._poll_id = None

        # Root-level click binding via bind_all - may or may not fire on
        # CustomTkinter widgets, but we try it as a fallback.
        for event_name in ("<Button-1>", "<ButtonRelease-1>"):
            try:
                root.bind_all(event_name, self._on_root_click, add="+")
                log.info("DESIGN_BIND_ALL_RESULT event=[%s] ok", event_name)
            except tk.TclError as e:
                log.error("DESIGN_BIND_ALL_RESULT event=[%s] error=[%s]", event_name, e)
        log.info("DESIGN_BINDINGS_SETUP root=[%s]", str(root))
        # Class-level bindings for CTk widget classes - binds to all widgets of
        # a given class at the Tcl level, which may catch events that bind_all
        # misses on CustomTkinter widgets.
        for cls in ("CTkButton", "CTkLabel", "CTkEntry", "CTkCheckBox", "CTkComboBox",
                    "CTkFrame", "CTkTextbox", "CTkScrollbar", "CTkProgressBar",
                    "CTkRadioButton", "CTkSegmentedButton", "CTkOptionMenu",
                    "CTkSwitch", "CTkSlider"):
            try:
                root.bind_class(cls, "<Button-1>", self._on_class_click, add="+")
                root.bind_class(cls, "<ButtonRelease-1>", self._on_class_click, add="+")
            except tk.TclError:
                pass  # Class might not be registered yet
        log.info("DESIGN_CLASS_BINDINGS_SETUP classes=[CTkButton CTkLabel CTkEntry CTkCheckBox CTkComboBox CTkFrame CTkTextbox CTkScrollbar CTkProgressBar CTkRadioButton CTkSegmentedButton CTkOptionMenu CTkSwitch CTkSlider]")
        # Root-level drag/resize motion bindings via bind_all - set up once on enter,
        # removed on exit. We dispatch to the selected widget inside handlers.
        root.bind_all("<B1-Motion>", self._drag_motion, add="+")
        root.bind_all("<ButtonRelease-1>", self._drag_end, add="+")

        log.info("DESIGN_MODE_ENTER widgets=[%s]", ", ".join(sorted(self._widgets.keys())))
        for name, info in self._widgets.items():
            widget = info["widget"]
            try:
                self._add_design_styling(widget, name)
            except Exception as e:
                log.warning("DESIGN_STYLE_FAILED name=[%s] error=[%s]", name, e)
                continue

        # Start mouse polling - doesn't rely on event propagation, works even
        # when CustomTkinter swallows mouse events internally.
        log.info("DESIGN_POLL_START")
        self._poll_mouse()

    def exit_design_mode(self) -> None:
        """Exit design mode: clear selection, remove styling/bindings.
        Save the layout before exiting."""
        if not self._active:
            return
        self._active = False
        log.info("DESIGN_MODE_EXIT registered=[%s] placed=[%s] selected=[%s]", len(self._widgets), len(self._placed), self._selected or "none")
        # Stop mouse polling.
        self._stop_poll()
        # Clear hover styling.
        if self._hover_widget:
            try:
                self._hover_widget.configure(border_width=self._orig_borders.get(self._hover_widget, 0), border_color="")
            except tk.TclError:
                pass
            self._hover_widget = None
            self._hover_name = None
        # Remove root-level click binding.
        try:
            self._root.unbind_all("<Button-1>")
        except tk.TclError:
            pass
        # Remove root-level drag/resize bindings.
        try:
            self._root.unbind_all("<B1-Motion>")
        except tk.TclError:
            pass
        try:
            self._root.unbind_all("<ButtonRelease-1>")
        except tk.TclError:
            pass
        # Restore all button commands first.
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

        Called only when design mode is entered - never during normal launch,
        so a bad saved layout cannot break the app."""
        layout = config.ui_layout or {}
        applied = []
        for name, info in self._widgets.items():
            widget = info["widget"]
            screen = info["screen"]
            pos = layout.get(screen, {}).get(name)
            if not pos:
                continue
            try:
                # 2026-12-15: Ignore hand-edited layout values that are not an
                # integer coordinate or a positive size instead of crashing enter.
                if not isinstance(pos, dict):
                    continue
                x = pos.get("x")
                y = pos.get("y")
                w = pos.get("w")
                h = pos.get("h")
                if not all(isinstance(value, int) and not isinstance(value, bool) for value in (x, y)):
                    continue
                if w is not None and (not isinstance(w, int) or isinstance(w, bool) or w <= 0):
                    continue
                if h is not None and (not isinstance(h, int) or isinstance(h, bool) or h <= 0):
                    continue
                self._switch_to_place(widget)
                widget.place(x=x, y=y)
                if w is not None and h is not None:
                    try:
                        widget.configure(width=w, height=h)
                    except tk.TclError:
                        pass
                self._placed.add(widget)
                applied.append(name)
                log.info(
                    "DESIGN_LAYOUT_APPLY screen=[%s] name=[%s] x=[%s] y=[%s] w=[%s] h=[%s]",
                    screen, name, x, y, w, h,
                )
            except tk.TclError:
                continue
        log.info("DESIGN_LAYOUT_APPLIED count=[%s] widgets=[%s]", len(applied), ", ".join(applied))

    # ------------------------------------------------------------ design mode

    def _add_design_styling(self, widget, name: str) -> None:
        """Record original border width + add per-widget click bindings.
        Border is only added when the widget is selected."""
        # Some widgets (e.g. CTkScrollbar) don't support border_width.
        try:
            self._orig_borders[widget] = int(widget.cget("border_width") or 0)
        except (tk.TclError, ValueError):
            self._orig_borders[widget] = 0

        # Per-widget click bindings - try multiple event types since
        # CustomTkinter widgets swallow some events internally.
        widget.bind("<ButtonPress-1>", lambda e, w=widget, n=name: self._on_widget_click(e, w, n), add="+")
        widget.bind("<ButtonRelease-1>", lambda e, w=widget, n=name: self._on_widget_click(e, w, n), add="+")
        widget.bind("<Button-1>", lambda e, w=widget, n=name: self._on_widget_click(e, w, n), add="+")

    def _on_widget_click(self, event, widget, name: str) -> str | None:
        """Per-widget click handler - fires when bind_all doesn't (e.g. CTkButton
        swallows <Button-1>). Delegates to the same selection logic as root click."""
        try:
            with open(DEBUG_PATH, "a") as f:
                f.write(f"WIDGET_CLICK active={self._active} name={name} x={event.x_root} y={event.y_root}\n")
        except Exception:
            pass
        if not self._active:
            return None
        log.info("DESIGN_CLICK_WIDGET screen=[%s] name=[%s]", self._widgets[name]["screen"], name)
        try:
            widget.focus_set()
        except tk.TclError:
            pass
        try:
            self.select_widget(widget, name)
        except Exception as e:
            log.error("DESIGN_SELECT_FAILED name=[%s] error=[%s]", name, e)
        # Initialize drag data with current mouse position.
        try:
            self._drag_data[widget] = {
                "start_x": event.x_root,
                "start_y": event.y_root,
                "widget_x": widget.winfo_x(),
                "widget_y": widget.winfo_y(),
            }
        except tk.TclError:
            pass
        return None

    def _on_root_click(self, event) -> str | None:
        """Root-level click handler in design mode.

        Uses winfo_containing() to find the actual widget under the cursor,
        then matches it against registered widgets. This is more reliable
        than per-widget bindings on CustomTkinter widgets, which swallow
        their own events."""
        try:
            with open(DEBUG_PATH, "a") as f:
                f.write(f"ROOT_CLICK active={self._active} x={event.x_root} y={event.y_root}\n")
        except Exception:
            pass
        if not self._active:
            return None
        log.info("DESIGN_CLICK_ROOT x=[%s] y=[%s]", event.x_root, event.y_root)
        try:
            widget = self._root.winfo_containing(event.x_root, event.y_root)
        except tk.TclError:
            return None
        if widget is None:
            return None
        # Walk up the widget hierarchy to find a registered widget.
        found = False
        while widget is not None and widget is not self._root:
            cls = type(widget).__name__
            try:
                w = widget.winfo_width()
                h = widget.winfo_height()
                wx = widget.winfo_x()
                wy = widget.winfo_y()
            except tk.TclError:
                cls = "?"
                w = h = wx = wy = 0
            log.info("DESIGN_HIT screen=[unknown] widget=[%s] name=[%s] x=[%s] y=[%s] w=[%s] h=[%s]", cls, str(widget), wx, wy, w, h)
            for name, info in self._widgets.items():
                if info["widget"] is widget:
                    found = True
                    log.info("DESIGN_CLICK screen=[%s] name=[%s]", info["screen"], name)
                    # Select the widget (highlights, switches to place(), enables drag).
                    try:
                        widget.focus_set()
                    except tk.TclError:
                        pass
                    try:
                        self.select_widget(widget, name)
                    except Exception as e:
                        log.error("DESIGN_SELECT_FAILED name=[%s] error=[%s]", name, e)
                    # Initialize drag data with current mouse position.
                    try:
                        self._drag_data[widget] = {
                            "start_x": event.x_root,
                            "start_y": event.y_root,
                            "widget_x": widget.winfo_x(),
                            "widget_y": widget.winfo_y(),
                        }
                    except tk.TclError:
                        pass
                    break
            if found:
                break
            try:
                widget = widget.master
            except tk.TclError:
                break
        if not found:
            log.info("DESIGN_CLICK_NO_REGISTER x=[%s] y=[%s]", event.x_root, event.y_root)
            # Clicked something not registered - deselect any current selection.
            if self._selected:
                self._deselect(self._selected)
                self._selected = None
        return None

    def _stop_poll(self):
        """Stop the mouse polling loop."""
        if self._poll_id is not None:
            try:
                self._root.after_cancel(self._poll_id)
            except tk.TclError:
                pass
            self._poll_id = None

    def _poll_mouse(self):
        """Poll mouse position every 50ms to detect hover over registered widgets."""
        try:
            with open(DEBUG_PATH, "a") as f:
                f.write(f"POLL_MOUSE active={self._active}\n")
        except Exception:
            pass
        if not self._active:
            return
        try:
            x = self._root.winfo_pointerx()
            y = self._root.winfo_pointery()
        except Exception as e:
            log.error("DESIGN_POLL_POINTER_ERROR error=[%s]", e)
            return
        log.info("DESIGN_POLL_COORDS x=[%s] y=[%s]", x, y)
        try:
            widget = self._root.winfo_containing(x, y)
        except Exception as e:
            log.error("DESIGN_POLL_CONTAINING_ERROR error=[%s]", e)
            widget = None
        log.info("DESIGN_POLL_WIDGET widget=[%s]", str(widget))
        # Walk up to find a registered widget.
        hover_widget = None
        hover_name = None
        while widget is not None and widget is not self._root:
            for name, info in self._widgets.items():
                if info["widget"] is widget:
                    hover_widget = widget
                    hover_name = name
                    break
            if hover_widget:
                break
            try:
                widget = widget.master
            except tk.TclError:
                break
        # Update hover state.
        if hover_widget and self._selected:
            selected_info = self._widgets.get(self._selected)
            if selected_info and selected_info["widget"] is hover_widget:
                hover_widget = None
                hover_name = None
        if hover_widget != self._hover_widget:
            # Clear previous hover.
            if self._hover_widget:
                try:
                    self._hover_widget.configure(border_width=self._orig_borders.get(self._hover_widget, 0), border_color="")
                except tk.TclError:
                    pass
                log.info("DESIGN_HOVER_CLEAR name=[%s]", self._hover_name or "unknown")
            # Set new hover.
            if hover_widget:
                try:
                    hover_widget.configure(border_width=2, border_color="#ffff00")  # yellow hover
                except tk.TclError:
                    pass
                log.info("DESIGN_HOVER screen=[%s] name=[%s] x=[%s] y=[%s]", self._widgets[hover_name]["screen"], hover_name, x, y)
            self._hover_widget = hover_widget
            self._hover_name = hover_name
        # Schedule next poll.
        try:
            self._poll_id = self._root.after(50, self._poll_mouse)
        except tk.TclError:
            self._poll_id = None

    def _on_class_click(self, event) -> str | None:
        """Class-level click handler for CTk widget classes.

        bind_class binds to all widgets of a given class at the Tcl level,
        which may catch events that bind_all misses on CustomTkinter widgets.
        Walks up the widget hierarchy to find a registered widget."""
        try:
            with open(DEBUG_PATH, "a") as f:
                f.write(f"CLASS_CLICK active={self._active} x={event.x_root} y={event.y_root}\n")
        except Exception:
            pass
        if not self._active:
            return None
        log.info("DESIGN_CLICK_CLASS x=[%s] y=[%s]", event.x_root, event.y_root)
        try:
            widget = event.widget
        except tk.TclError:
            return None
        if widget is None:
            return None
        # Walk up the widget hierarchy to find a registered widget.
        found = False
        while widget is not None and widget is not self._root:
            cls = type(widget).__name__
            try:
                w = widget.winfo_width()
                h = widget.winfo_height()
                wx = widget.winfo_x()
                wy = widget.winfo_y()
            except tk.TclError:
                cls = "?"
                w = h = wx = wy = 0
            log.info("DESIGN_HIT_CLASS widget=[%s] name=[%s] x=[%s] y=[%s] w=[%s] h=[%s]", cls, str(widget), wx, wy, w, h)
            for name, info in self._widgets.items():
                if info["widget"] is widget:
                    found = True
                    log.info("DESIGN_CLICK screen=[%s] name=[%s]", info["screen"], name)
                    try:
                        widget.focus_set()
                    except tk.TclError:
                        pass
                    try:
                        self.select_widget(widget, name)
                    except Exception as e:
                        log.error("DESIGN_SELECT_FAILED name=[%s] error=[%s]", name, e)
                    try:
                        self._drag_data[widget] = {
                            "start_x": event.x_root,
                            "start_y": event.y_root,
                            "widget_x": widget.winfo_x(),
                            "widget_y": widget.winfo_y(),
                        }
                    except tk.TclError:
                        pass
                    break
            if found:
                break
            try:
                widget = widget.master
            except tk.TclError:
                break
        if not found:
            log.info("DESIGN_CLICK_NO_REGISTER_CLASS x=[%s] y=[%s]", event.x_root, event.y_root)
            if self._selected:
                self._deselect(self._selected)
                self._selected = None
        return None
        """Root-level click handler in design mode.

        Uses winfo_containing() to find the actual widget under the cursor,
        then matches it against registered widgets. This is more reliable
        than per-widget bindings on CustomTkinter widgets, which swallow
        their own events."""
        if not self._active:
            return None
        log.info("DESIGN_CLICK_ROOT x=[%s] y=[%s]", event.x_root, event.y_root)
        try:
            widget = self._root.winfo_containing(event.x_root, event.y_root)
        except tk.TclError:
            return None
        if widget is None:
            return None
        # Walk up the widget hierarchy to find a registered widget.
        found = False
        while widget is not None and widget is not self._root:
            cls = type(widget).__name__
            try:
                w = widget.winfo_width()
                h = widget.winfo_height()
                wx = widget.winfo_x()
                wy = widget.winfo_y()
            except tk.TclError:
                cls = "?"
                w = h = wx = wy = 0
            log.info("DESIGN_HIT screen=[unknown] widget=[%s] name=[%s] x=[%s] y=[%s] w=[%s] h=[%s]", cls, str(widget), wx, wy, w, h)
            for name, info in self._widgets.items():
                if info["widget"] is widget:
                    found = True
                    log.info("DESIGN_CLICK screen=[%s] name=[%s]", info["screen"], name)
                    # Select the widget (highlights, switches to place(), enables drag).
                    try:
                        widget.focus_set()
                    except tk.TclError:
                        pass
                    try:
                        self.select_widget(widget, name)
                    except Exception as e:
                        log.error("DESIGN_SELECT_FAILED name=[%s] error=[%s]", name, e)
                    # Initialize drag data with current mouse position.
                    try:
                        self._drag_data[widget] = {
                            "start_x": event.x_root,
                            "start_y": event.y_root,
                            "widget_x": widget.winfo_x(),
                            "widget_y": widget.winfo_y(),
                        }
                    except tk.TclError:
                        pass
                    break
            if found:
                break
            try:
                widget = widget.master
            except tk.TclError:
                break
        if not found:
            log.info("DESIGN_CLICK_NO_REGISTER x=[%s] y=[%s]", event.x_root, event.y_root)
            # Clicked something not registered - deselect any current selection.
            if self._selected:
                self._deselect(self._selected)
                self._selected = None
        return None

    def select_widget(self, widget, name: str) -> None:
        """Select a widget for editing: highlight it in green, switch it to
        place() geometry, enable drag/resize. Deselects any previous selection."""
        try:
            with open(DEBUG_PATH, "a") as f:
                f.write(f"SELECT_WIDGET active={self._active} selected={self._selected} name={name}\n")
        except Exception:
            pass
        if not self._active:
            return
        if self._selected == name:
            # Clicking the same widget again deselects it.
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
        Does NOT switch to place() yet - that happens on first drag motion,
        so clicking alone never disturbs the layout."""
        try:
            info = self._widgets[name]
            info["_saved_x"] = widget.winfo_x()
            info["_saved_y"] = widget.winfo_y()
            info["_saved_w"] = widget.winfo_width()
            info["_saved_h"] = widget.winfo_height()
        except tk.TclError:
            pass
        # Mark as not-yet-placed; _drag_motion will switch to place() on first drag.
        self._placed.discard(widget)

        # Add green border. Some widgets (e.g. CTkScrollbar) don't support it.
        try:
            widget.configure(border_width=2, border_color=_DESIGN_BORDER)
        except (tk.TclError, ValueError):
            pass

        # Resize handle (frames only).
        if self._widgets[name].get("resizable"):
            from ui.theme import CTkFrame
            handle = CTkFrame(widget, fg_color=_DESIGN_BORDER, width=_HANDLE_SIZE, height=_HANDLE_SIZE, corner_radius=2)
            handle.place(relx=1.0, rely=1.0, anchor="se")
            self._handles[widget] = handle
            handle.bind("<ButtonPress-1>", lambda e, w=widget, n=name: self._resize_start(e, w, n), add="+")
            handle.bind("<B1-Motion>", lambda e, w=widget: self._resize_motion(e, w), add="+")
            handle.bind("<ButtonRelease-1>", lambda e, w=widget, n=name: self._resize_end(e, w, n), add="+")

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
            # Fallback: try current size, then minimums.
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

    # ------------------------------------------------------------ drag handlers

    def _drag_motion(self, event) -> None:
        try:
            with open(DEBUG_PATH, "a") as f:
                f.write(f"DRAG_MOTION active={self._active} selected={self._selected} x={event.x_root} y={event.y_root}\n")
        except Exception:
            pass
        if not self._active or self._selected is None:
            return
        # Look up the selected widget.
        info = self._widgets.get(self._selected)
        if not info:
            return
        widget = info["widget"]
        data = self._drag_data.get(widget)
        if not data:
            log.warning("DESIGN_DRAG_NO_DATA name=[%s]", self._selected)
            return
        dx = event.x_root - data["start_x"]
        dy = event.y_root - data["start_y"]
        if abs(dx) < _DRAG_THRESHOLD and abs(dy) < _DRAG_THRESHOLD:
            return
        # Switch to place() on first drag motion - clicking alone never
        # disturbs the layout, only dragging does.
        if widget not in self._placed:
            self._switch_to_place(widget)
            log.info("DESIGN_PLACE_ON_DRAG name=[%s] switched to place()", self._selected)
        log.info("DESIGN_DRAG_MOTION name=[%s] dx=[%s] dy=[%s]", self._selected, dx, dy)
        try:
            widget.place(x=data["widget_x"] + dx, y=data["widget_y"] + dy)
        except tk.TclError:
            pass

    def _drag_end(self, event) -> None:
        try:
            with open(DEBUG_PATH, "a") as f:
                f.write(f"DRAG_END active={self._active} selected={self._selected} x={event.x_root} y={event.y_root}\n")
        except Exception:
            pass
        # Look up the selected widget.
        info = self._widgets.get(self._selected) if self._selected else None
        if info:
            widget = info["widget"]
            name = self._selected
            if name is not None:
                self._drag_data.pop(widget, None)
                try:
                    log.info(
                        "DESIGN_DRAG screen=[%s] name=[%s] final_x=[%s] final_y=[%s]",
                        self._widgets[name]["screen"], name, widget.winfo_x(), widget.winfo_y(),
                    )
                except tk.TclError:
                    pass
        self._drag_data.clear()

    # ---------------------------------------------------------- resize handlers

    def _resize_start(self, event, widget, name: str) -> None:
        try:
            with open(DEBUG_PATH, "a") as f:
                f.write(f"RESIZE_START active={self._active} selected={self._selected} name={name} x={event.x_root} y={event.y_root}\n")
        except Exception:
            pass
        if not self._active or self._selected != name:
            return
        log.info("DESIGN_RESIZE_START name=[%s]", name)
        self._resize_data[widget] = {
            "start_x": event.x_root,
            "start_y": event.y_root,
            "widget_w": widget.winfo_width(),
            "widget_h": widget.winfo_height(),
        }

    def _resize_motion(self, event, widget) -> None:
        try:
            with open(DEBUG_PATH, "a") as f:
                f.write(f"RESIZE_MOTION active={self._active} selected={self._selected} x={event.x_root} y={event.y_root}\n")
        except Exception:
            pass
        if not self._active or self._selected is None:
            return
        selected_name = None
        for n, info in self._widgets.items():
            if info["widget"] is widget:
                selected_name = n
                break
        if selected_name != self._selected:
            return
        data = self._resize_data.get(widget)
        if not data:
            log.warning("DESIGN_RESIZE_NO_DATA name=[%s]", selected_name)
            return
        dx = event.x_root - data["start_x"]
        dy = event.y_root - data["start_y"]
        new_w = max(40, data["widget_w"] + dx)
        new_h = max(30, data["widget_h"] + dy)
        log.info("DESIGN_RESIZE_MOTION name=[%s] dx=[%s] dy=[%s] w=[%s] h=[%s]", selected_name, dx, dy, new_w, new_h)
        try:
            widget.configure(width=new_w, height=new_h)
        except tk.TclError:
            pass

    def _resize_end(self, event, widget, name: str) -> None:
        self._resize_data.pop(widget, None)
        try:
            log.info(
                "DESIGN_RESIZE screen=[%s] name=[%s] final_w=[%s] final_h=[%s]",
                self._widgets[name]["screen"], name, widget.winfo_width(), widget.winfo_height(),
            )
        except tk.TclError:
            pass


design_mode = DesignModeManager()
