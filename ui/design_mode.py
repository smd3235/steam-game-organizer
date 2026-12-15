"""Design mode: drag-and-drop layout editing for the UI.

When design mode is active, registered widgets can be dragged and resized at
runtime. A small resize handle appears at the bottom-right of each frame.
Positions are saved to config/settings.json under "ui_layout" and reapplied on
the next launch. Exit design mode to lock the layout.

Usage:
    from ui.design_mode import design_mode
    design_mode.register(widget, "setup_btn", screen="main")
    design_mode.enter_design_mode(root)
    # ... user drags widgets ...
    design_mode.exit_design_mode()
    design_mode.save_layout(config)

To apply a saved layout on launch, call design_mode.load_layout(config) after
all widgets have been created.
"""

from __future__ import annotations

import logging
import tkinter as tk
import customtkinter as ctk

from core.config import AppConfig

log = logging.getLogger(__name__)

# Motion threshold (pixels) below which a press is treated as a click, not a drag.
_DRAG_THRESHOLD = 6

# Handle size in pixels.
_HANDLE_SIZE = 10

# Border colour used while in design mode.
_DESIGN_BORDER = "#00ff00"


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
        # widget -> resize handle widget
        self._handles: dict = {}
        # widget -> original border_width before design mode
        self._orig_borders: dict = {}
        # screen -> {name: {x, y, w, h}}
        self._layout: dict = {}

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

    def enter_design_mode(self, root) -> None:
        """Enter design mode: make registered widgets draggable and resizable."""
        if self._active:
            return
        self._active = True
        self._root = root
        log.info("DESIGN_MODE_ENTER widgets=[%s]", ", ".join(sorted(self._widgets.keys())))
        for name, info in self._widgets.items():
            widget = info["widget"]
            self._apply_design_mode(widget, name)

    def exit_design_mode(self) -> None:
        """Exit design mode: remove drag/resize behaviour, keep final positions."""
        if not self._active:
            return
        self._active = False
        log.info("DESIGN_MODE_EXIT")
        self._root = None
        for name, info in self._widgets.items():
            widget = info["widget"]
            self._remove_design_mode(widget, name)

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
        """Apply saved positions to registered widgets (place geometry)."""
        layout = config.ui_layout or {}
        applied = []
        for name, info in self._widgets.items():
            widget = info["widget"]
            screen = info["screen"]
            pos = layout.get(screen, {}).get(name)
            if not pos:
                continue
            try:
                widget.place(x=pos["x"], y=pos["y"])
                if "w" in pos and "h" in pos:
                    try:
                        widget.configure(width=pos["w"], height=pos["h"])
                    except tk.TclError:
                        pass
                applied.append(name)
                log.info(
                    "DESIGN_LAYOUT_APPLY screen=[%s] name=[%s] x=[%s] y=[%s] w=[%s] h=[%s]",
                    screen, name, pos["x"], pos["y"], pos["w"], pos["h"],
                )
            except tk.TclError:
                continue
        log.info("DESIGN_LAYOUT_APPLIED count=[%s] widgets=[%s]", len(applied), ", ".join(applied))

    # ------------------------------------------------------------ design mode

    def _apply_design_mode(self, widget, name: str) -> None:
        """Switch a widget to place() geometry and add drag/resize bindings."""
        # Lift the widget out of any grid/pack manager so place() can position it.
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

        # Place at current screen position. CustomTkinter widgets do not accept width/height
        # in place() - size is set via configure(). Keep the widget's existing size.
        try:
            x = widget.winfo_x()
            y = widget.winfo_y()
            widget.place(x=x, y=y)
        except tk.TclError:
            pass

        # Remember original border so we can restore it on exit.
        try:
            self._orig_borders[widget] = int(widget.cget("border_width") or 0)
        except tk.TclError:
            self._orig_borders[widget] = 0
        try:
            widget.configure(border_width=2, border_color=_DESIGN_BORDER)
        except tk.TclError:
            pass

        # Drag bindings: left press starts, motion moves, release ends.
        widget.bind("<Button-1>", lambda e, w=widget, n=name: self._drag_start(e, w, n), add="+")
        widget.bind("<B1-Motion>", lambda e, w=widget: self._drag_motion(e, w), add="+")
        widget.bind("<ButtonRelease-1>", lambda e, w=widget, n=name: self._drag_end(e, w, n), add="+")

        # Resize handle (frames only).
        if self._widgets[name].get("resizable"):
            handle = ctk.CTkFrame(widget, fg_color=_DESIGN_BORDER, width=_HANDLE_SIZE, height=_HANDLE_SIZE, corner_radius=2)
            handle.place(relx=1.0, rely=1.0, anchor="se")
            handle.lower(widget)  # keep handle inside the widget's visual bounds
            self._handles[widget] = handle
            handle.bind("<Button-1>", lambda e, w=widget, n=name: self._resize_start(e, w, n), add="+")
            handle.bind("<B1-Motion>", lambda e, w=widget: self._resize_motion(e, w), add="+")
            handle.bind("<ButtonRelease-1>", lambda e, w=widget, n=name: self._resize_end(e, w, n), add="+")

    def _remove_design_mode(self, widget, name: str) -> None:
        """Remove design-mode styling and bindings from a widget."""
        try:
            widget.configure(border_width=self._orig_borders.get(widget, 0), border_color="")
        except tk.TclError:
            pass
        # Keep the widget in place() at its final position; the saved layout
        # will reapply it on next launch.
        handle = self._handles.pop(widget, None)
        if handle is not None:
            try:
                handle.destroy()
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

    def _drag_motion(self, event, widget) -> None:
        if not self._active:
            return
        data = self._drag_data.get(widget)
        if not data:
            return
        dx = event.x_root - data["start_x"]
        dy = event.y_root - data["start_y"]
        # Only treat as a drag once we've moved past the threshold.
        if abs(dx) < _DRAG_THRESHOLD and abs(dy) < _DRAG_THRESHOLD:
            return
        try:
            widget.place(x=data["widget_x"] + dx, y=data["widget_y"] + dy)
        except tk.TclError:
            pass

    def _drag_end(self, event, widget, name: str) -> None:
        self._drag_data.pop(widget, None)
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
            # CustomTkinter: size via configure(), not place().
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
