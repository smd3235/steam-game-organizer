"""Design mode: drag-and-drop layout editing for the UI.

When design mode is active, registered widgets show a green border and can be
dragged / resized at runtime. All widgets are switched from their normal
grid()/pack() geometry manager to place() in one batch when design mode enters,
so dragging works smoothly without per-widget reflow jumbling the layout.

Positions are saved to config/settings.json under "ui_layout" and reapplied
only when the user explicitly enters design mode (never on normal launch, so a
bad saved layout can't break the app).

Usage:
    from ui.design_mode import design_mode
    design_mode.register(widget, "setup_btn", screen="main")
    design_mode.enter_design_mode(root)
    # ... user drags widgets ...
    design_mode.exit_design_mode()
    design_mode.save_layout(config)
"""

from __future__ import annotations

import logging
import tkinter as tk

from core.config import AppConfig

log = logging.getLogger(__name__)

# Motion threshold (pixels) below which a press is treated as a click, not a drag.
_DRAG_THRESHOLD = 6

# Handle size in pixels.
_HANDLE_SIZE = 10

# Border colour used while in design mode.
_DESIGN_BORDER = "#00ff00"

# Widget classes that can be registered for design mode.
_DRAGGABLE_CLASSES = (
    "CTkButton", "CTkLabel", "CTkEntry", "CTkCheckBox", "CTkComboBox",
    "CTkFrame", "CTkTextbox", "CTkScrollbar", "CTkProgressBar",
    "CTkRadioButton",
)


class DesignModeManager:
    """Manages drag-and-drop design mode for UI widgets."""

    def __init__(self) -> None:
        self._active = False
        self._root = None
        # name -> {"widget": widget, "screen": str, "resizable": bool}
        self._widgets: dict[str, dict] = {}
        # widget -> drag start data
        self._drag_data: dict = {}
        # widget -> resize start data
        self._resize_data: dict = {}
        # widget -> resize handle widget (separate overlay, not child of widget)
        self._handles: dict = {}
        # widget -> original border_width before design mode
        self._orig_borders: dict = {}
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
        return widget

    def register_tree(self, parent, screen: str = "main", resizable: bool = False) -> int:
        """Recursively register all leaf-ish widgets under *parent* for design mode.

        Registers CTkButton, CTkLabel, CTkEntry, CTkCheckBox, CTkComboBox and
        CTkFrame widgets so they can be dragged / resized. Skips the parent
        itself. Returns the number registered.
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
                if cls in _DRAGGABLE_CLASSES:
                    name = f"{screen}:{cls}:{count}"
                    try:
                        self.register(child, name, screen=screen, resizable=(cls == "CTkFrame"))
                        count += 1
                    except tk.TclError:
                        pass
                _walk(child)

        _walk(parent)
        return count

    def enter_design_mode(self, root) -> None:
        """Enter design mode: batch-switch all registered widgets to place(),
        add green borders + click bindings. One reflow only."""
        if self._active:
            return
        self._active = True
        self._root = root
        self._placed = set()

        # Capture current geometry before switching anything.
        self._capture_geometry()

        log.info("DESIGN_MODE_ENTER widgets=[%s]", ", ".join(sorted(self._widgets.keys())))
        for name, info in self._widgets.items():
            widget = info["widget"]
            self._switch_to_place(widget)
            self._add_design_styling(widget, name)

        # One layout pass so all placed widgets realize their sizes.
        try:
            root.update_idletasks()
        except tk.TclError:
            pass

    def exit_design_mode(self) -> None:
        """Exit design mode: remove styling/bindings. Placed widgets stay where
        they are; save_layout() persists their positions."""
        if not self._active:
            return
        self._active = False
        log.info("DESIGN_MODE_EXIT")
        self._root = None
        for name, info in self._widgets.items():
            widget = info["widget"]
            self._remove_design_styling(widget, name)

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

        Only called explicitly when entering design mode - never on normal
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

    # ------------------------------------------------------------ design mode

    def _capture_geometry(self) -> None:
        """Record current winfo_x/y/w/h for every registered widget before
        any of them are switched to place(). Used to place them at the same
        screen position after the batch switch."""
        try:
            self._root.update_idletasks()
        except tk.TclError:
            pass
        for _name, info in self._widgets.items():
            widget = info["widget"]
            try:
                info["_saved_x"] = widget.winfo_x()
                info["_saved_y"] = widget.winfo_y()
                info["_saved_w"] = widget.winfo_width()
                info["_saved_h"] = widget.winfo_height()
            except tk.TclError:
                info["_saved_x"] = 0
                info["_saved_y"] = 0
                info["_saved_w"] = 0
                info["_saved_h"] = 0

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
        # before placing so the widget doesn't collapse to 1x1.
        if w > 0 and h > 0:
            try:
                widget.configure(width=w, height=h)
            except tk.TclError:
                pass
        try:
            widget.place(x=x, y=y)
        except tk.TclError:
            pass
        self._placed.add(widget)

    def _add_design_styling(self, widget, name: str) -> None:
        """Add green border + click bindings without moving the widget."""
        try:
            self._orig_borders[widget] = int(widget.cget("border_width") or 0)
        except tk.TclError:
            self._orig_borders[widget] = 0
        try:
            widget.configure(border_width=2, border_color=_DESIGN_BORDER)
        except tk.TclError:
            pass

        widget.bind("<Button-1>", lambda e, w=widget, n=name: self._drag_start(e, w, n), add="+")

        # Resize handle (frames only) - placed as a separate overlay window,
        # not a child of the widget, to avoid event conflicts.
        if self._widgets[name].get("resizable"):
            handle = tk.Toplevel(widget)
            handle.overrideredirect(True)
            handle.configure(bg=_DESIGN_BORDER)
            handle.geometry(f"{_HANDLE_SIZE}x{_HANDLE_SIZE}")
            self._handles[widget] = handle
            handle.bind("<Button-1>", lambda e, w=widget, n=name: self._resize_start(e, w, n), add="+")
            handle.bind("<B1-Motion>", lambda e, w=widget: self._resize_motion(e, w), add="+")
            handle.bind("<ButtonRelease-1>", lambda e, w=widget, n=name: self._resize_end(e, w, n), add="+")

    def _remove_design_styling(self, widget, name: str) -> None:
        """Remove design-mode styling and bindings from a widget."""
        try:
            widget.configure(border_width=self._orig_borders.get(widget, 0), border_color="")
        except tk.TclError:
            pass
        handle = self._handles.pop(widget, None)
        if handle is not None:
            try:
                handle.destroy()
            except tk.TclError:
                pass

    def _update_handle_position(self, widget) -> None:
        """Position the resize handle overlay at the widget's bottom-right."""
        handle = self._handles.get(widget)
        if handle is None:
            return
        try:
            x = widget.winfo_rootx() + widget.winfo_width() - _HANDLE_SIZE
            y = widget.winfo_rooty() + widget.winfo_height() - _HANDLE_SIZE
            handle.geometry(f"+{x}+{y}")
            handle.deiconify()
        except tk.TclError:
            pass

    # ------------------------------------------------------------ drag handlers

    def _drag_start(self, event, widget, name: str) -> None:
        if not self._active:
            return
        self._drag_data[widget] = {
            "start_x": event.x_root,
            "start_y": event.y_root,
            "widget_x": widget.winfo_x(),
            "widget_y": widget.winfo_y(),
        }
        # Bring widget's handle to front if it has one.
        self._update_handle_position(widget)

    def _drag_motion(self, event, widget) -> None:
        if not self._active:
            return
        data = self._drag_data.get(widget)
        if not data:
            return
        dx = event.x_root - data["start_x"]
        dy = event.y_root - data["start_y"]
        if abs(dx) < _DRAG_THRESHOLD and abs(dy) < _DRAG_THRESHOLD:
            return
        try:
            widget.place(x=data["widget_x"] + dx, y=data["widget_y"] + dy)
        except tk.TclError:
            pass
        self._update_handle_position(widget)

    def _drag_end(self, event, widget, name: str) -> None:
        self._drag_data.pop(widget, None)
        self._update_handle_position(widget)
        try:
            log.info(
                "DESIGN_DRAG screen=[%s] name=[%s] final_x=[%s] final_y=[%s]",
                self._widgets[name]["screen"], name, widget.winfo_x(), widget.winfo_y(),
            )
        except tk.TclError:
            pass

    # ---------------------------------------------------------- resize handlers

    def _resize_start(self, event, widget, name: str) -> None:
        if not self._active:
            return
        self._resize_data[widget] = {
            "start_x": event.x_root,
            "start_y": event.y_root,
            "widget_w": widget.winfo_width(),
            "widget_h": widget.winfo_height(),
        }

    def _resize_motion(self, event, widget) -> None:
        if not self._active:
            return
        data = self._resize_data.get(widget)
        if not data:
            return
        dx = event.x_root - data["start_x"]
        dy = event.y_root - data["start_y"]
        new_w = max(40, data["widget_w"] + dx)
        new_h = max(30, data["widget_h"] + dy)
        try:
            widget.configure(width=new_w, height=new_h)
        except tk.TclError:
            pass
        self._update_handle_position(widget)

    def _resize_end(self, event, widget, name: str) -> None:
        self._resize_data.pop(widget, None)
        self._update_handle_position(widget)
        try:
            log.info(
                "DESIGN_RESIZE screen=[%s] name=[%s] final_w=[%s] final_h=[%s]",
                self._widgets[name]["screen"], name, widget.winfo_width(), widget.winfo_height(),
            )
        except tk.TclError:
            pass


design_mode = DesignModeManager()
