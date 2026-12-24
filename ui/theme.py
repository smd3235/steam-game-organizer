"""The shared look of every screen: colors, fonts, Qt widgets, and the widgets built on them.

Theme holds the visual vocabulary in one place so every screen reads the same and a change to one
color propagates everywhere instead of hunting through fifteen views. It also re-exports the formatting
helpers (human_size, human_duration, clock_stamp) so views import one module instead of two.
The ActivityFeed, PhaseTimeline, Sparkline and pill widgets live here because several screens share them,
and placing them beside the styles that paint them keeps the color-and-widget pairing visible together.

2026-12-23: Migrated from CustomTkinter to PySide6. All CTk* widgets replaced with QWidget equivalents;
colors are applied via setStyleSheet() instead of fg_color/text_color; tkinter root.after() replaced
with QTimer.singleShot(); tkinter Text/Canvas replaced with QTextEdit/QGraphicsView.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QTimer, QSize, QFile
from PySide6.QtGui import QColor, QFont, QTextCursor, QPen, QBrush
from PySide6.QtWidgets import (
    QApplication, QWidget, QFrame, QLabel, QPushButton, QLineEdit, QTextEdit,
    QScrollBar, QDialog, QMainWindow, QVBoxLayout, QHBoxLayout, QGraphicsView, QGraphicsScene,
    QComboBox, QCheckBox, QProgressBar, QScrollArea,
)
from PySide6.QtUiTools import QUiLoader

# Re-export Qt classes so views import one module
QWidgetBase = QWidget
QFrameBase = QFrame
QLabelBase = QLabel
QPushButtonBase = QPushButton
QLineEditBase = QLineEdit
QTextEditBase = QTextEdit
QScrollBarBase = QScrollBar
QDialogBase = QDialog
QMainWindowBase = QMainWindow

# Re-exported so views keep importing one module, while the single implementation lives outside the UI layer
# where the controller can use it too.
from utils.formatting import human_size, human_duration, clock_stamp
from .palette import (
    ACCENT, ACCENT_HI, ACCENT_HOVER, BG, BORDER, CHART_COLORS, CYAN, DANGER,
    DANGER_HOVER, DANGER_TEXT, ENTRY_BG, GREEN, MUTED, ORANGE, PANEL, PANEL2,
    PANEL3, PILL_KINDS, PINK, RED, SKY, TEXT)
# PhaseTimeline extracted to ui/phase_timeline.py — see that module for its definition.
# Imported after pill (below) to avoid a circular import: phase_timeline imports pill from theme.

__all__ = [
    "ACCENT",
    "ACCENT_HI",
    "ACCENT_HOVER",
    "ActivityFeed",
    "BG",
    "BORDER",
    "CHART_COLORS",
    "CYAN",
    "DANGER",
    "DANGER_HOVER",
    "DANGER_TEXT",
    "ENTRY_BG",
    "GREEN",
    "MUTED",
    "ORANGE",
    "PANEL",
    "PANEL2",
    "PANEL3",
    "PILL_KINDS",
    "PINK",
    "PhaseTimeline",
    "QWidget",
    "QFrame",
    "QLabel",
    "QPushButton",
    "QLineEdit",
    "QTextEdit",
    "QScrollBar",
    "QDialog",
    "QMainWindow",
    "QComboBox",
    "QCheckBox",
    "QProgressBar",
    "QScrollArea",
    "QGraphicsView",
    "QGraphicsScene",
    "QSize",
    "RED",
    "SKY",
    "Sparkline",
    "StatusBar",
    "TEXT",
    "Theme",
    "bind_wheel",
    "center_window",
    "clock_stamp",
    "human_duration",
    "human_size",
    "panel",
    "panel2",
    "pill",
    "pin_bottom",
    "radio",
    "reveal_staggered",
    "scroll_text",
    "tooltip",
    "wheel_step",
    "load_ui",
]


def _color_hex(name: str) -> str:
    """Return a Qt color name string from a palette hex."""
    return name


def _stylesheet(widget: QWidget, bg: str = "", fg: str = "", border: str = "", border_radius: int = 0,
                padding: str = "") -> None:
    """Apply a stylesheet to a widget from palette hex values."""
    parts = []
    if bg:
        parts.append(f"background-color: {bg};")
    if fg:
        parts.append(f"color: {fg};")
    if border:
        parts.append(f"border: 1px solid {border};")
    if border_radius:
        parts.append(f"border-radius: {border_radius}px;")
    if padding:
        parts.append(f"padding: {padding};")
    if parts:
        widget.setStyleSheet(" ".join(parts))


class Theme:
    """PySide6 theme manager.

    Replaces tkinter ttk.Style configuration. Call Theme(app) once at app startup
    to set the application style. All widget classes inherit their colours from
    stylesheets applied per-widget.
    """

    _instance = None

    def __init__(self, app: QApplication, mode: str = "dark"):
        self.app = app
        self.mode = mode

        # Store reference so widgets can access theme colours
        self.bg = BG
        self.panel = PANEL
        self.panel2 = PANEL2
        self.text = TEXT
        self.muted = MUTED
        self.border = BORDER
        self.accent = ACCENT
        self.accent_hi = ACCENT_HI
        self.green = GREEN
        self.orange = ORANGE
        self.red = RED

        # Apply application-wide stylesheet for base widget styling
        app.setStyleSheet(f"""
            QWidget {{
                background-color: {BG};
                color: {TEXT};
                font-family: "Segoe UI";
                font-size: 11px;
            }}
            QFrame {{
                background-color: {PANEL};
                border: 1px solid {BORDER};
                border-radius: 4px;
            }}
            QLabel {{
                background-color: transparent;
                color: {TEXT};
            }}
            QPushButton {{
                background-color: {PANEL};
                color: {TEXT};
                border: 1px solid {BORDER};
                border-radius: 4px;
                padding: 6px 12px;
            }}
            QPushButton:hover {{
                background-color: {ACCENT_HOVER};
            }}
            QPushButton:pressed {{
                background-color: {ACCENT};
            }}
            QLineEdit {{
                background-color: {ENTRY_BG};
                color: {TEXT};
                border: 1px solid {BORDER};
                border-radius: 4px;
                padding: 4px 8px;
            }}
            QTextEdit {{
                background-color: {ENTRY_BG};
                color: {TEXT};
                border: 1px solid {BORDER};
                border-radius: 4px;
            }}
            QScrollBar:vertical {{
                background-color: {PANEL2};
                width: 12px;
                border-radius: 6px;
            }}
            QScrollBar::handle:vertical {{
                background-color: {BORDER};
                border-radius: 6px;
                min-height: 20px;
            }}
            QScrollBar::handle:vertical:hover {{
                background-color: {MUTED};
            }}
        """)

    @classmethod
    def get_instance(cls) -> Theme:
        return cls._instance

    @classmethod
    def set_instance(cls, instance: Theme) -> None:
        cls._instance = instance


def panel(parent: QWidget, **kw) -> QFrame:
    """QFrame replacement with panel styling."""
    frame = QFrame(parent)
    frame.setStyleSheet(f"background-color: {PANEL}; border-radius: 8px;")
    return frame


def panel2(parent: QWidget, **kw) -> QFrame:
    """Secondary panel with slightly different shade."""
    frame = QFrame(parent)
    frame.setStyleSheet(f"background-color: {PANEL2}; border-radius: 8px;")
    return frame


def radio(parent: QWidget, text: str, value, variable, command=None, padx: int = 8) -> QWidget:
    """Radio button widget with consistent styling."""
    from PySide6.QtWidgets import QRadioButton, QHBoxLayout
    container = QWidget(parent)
    layout = QHBoxLayout(container)
    layout.setContentsMargins(padx, 6, padx, 6)
    rb = QRadioButton(text, container)
    rb.setStyleSheet(f"color: {TEXT};")
    if command:
        rb.toggled.connect(command)
    layout.addWidget(rb)
    return container


def pill(parent: QWidget, text: str, kind="accent") -> QLabel:
    """Pill-shaped label matching the HTML catalog's data-tip callout.

    Padding is applied by the caller via layout margins instead of widget options.
    """
    bg, fg = PILL_KINDS.get(kind, PILL_KINDS["accent"])
    label = QLabel(text, parent)
    label.setStyleSheet(
        f"background-color: {bg}; color: {fg}; border-radius: 12px; "
        f"padding: 4px 10px; font-weight: bold;")
    return label


def wheel_step(event) -> int:
    """Turns a mouse-wheel event into a scroll step."""
    delta = event.angleDelta().y()
    if delta:
        return -max(1, abs(delta) // 120) * (1 if delta > 0 else -1)
    return -1 if event.angleDelta().y() < 0 else 1


def scroll_text(widget: QTextEdit, event) -> None:
    widget.verticalScrollBar().triggerAction(
        widget.verticalScrollBar().SliderSingleStep if wheel_step(event) > 0
        else widget.verticalScrollBar().SliderPageStep
    )


def bind_wheel(widget: QWidget, callback) -> None:
    widget.wheelEvent = lambda event: callback(event) or None


def pin_bottom(widget: QTextEdit) -> None:
    """Keep a scrolling surface parked on its newest content while a run streams into it."""
    try:
        scrollbar = widget.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
    except RuntimeError:
        pass


from ui.phase_timeline import PhaseTimeline


class Sparkline(QGraphicsView):
    """A rolling throughput trace. A single number like '214 MB/s' is easy to read but easy to miss; the shape
    of the last minute shows whether the run is speeding up, stalling on a slow archive, or about to finish.
    Drawn on a QGraphicsView rather than a widget image so it costs nothing to repaint once per tick.
    """

    def __init__(self, parent: QWidget, bg=PANEL2, height=38, fg=CYAN, fill=None, points=60, **kw):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {bg}; border: none;")
        self.setFixedHeight(height)
        self.values = []
        self.max_points = points
        self.fg = fg
        self.fill = fill or fg

    def push(self, value):
        if value is None:
            return
        self.values.append(float(value))
        if len(self.values) > self.max_points:
            self.values = self.values[-self.max_points:]
        self.redraw()

    def clear(self):
        self.values = []
        self.redraw()

    def redraw(self):
        scene = QGraphicsScene()
        self.setScene(scene)
        w = max(1, self.viewport().width())
        h = max(1, self.viewport().height())
        if len(self.values) < 2:
            pen = QPen(QColor(BORDER))
            pen.setDashPattern([3, 4])
            scene.addLine(0, h // 2, w, h // 2, pen)
            return
        peak = max(self.values) or 1.0
        span = len(self.values) - 1
        points = []
        for index, value in enumerate(self.values):
            x = index / span * w
            y = h - 2 - (value / peak) * (h - 4)
            points.append((x, y))
        if self.fill:
            poly_points = [(0, h)] + points + [(w, h)]
            polygon = [scene.addRect(x, y, 1, 1) for x, y in poly_points]  # placeholder, use path instead
            from PySide6.QtGui import QPolygonF
            from PySide6.QtCore import QPointF
            polygon = QPolygonF([QPointF(x, y) for x, y in poly_points])
            scene.addPolygon(polygon, QPen(Qt.NoPen), QBrush(QColor(self.fill)))
        path_points = [QPointF(x, y) for x, y in points]
        pen = QPen(QColor(self.fg))
        pen.setWidth(2)
        # Draw line segments between consecutive points
        for i in range(len(path_points) - 1):
            scene.addLine(path_points[i].x(), path_points[i].y(),
                         path_points[i + 1].x(), path_points[i + 1].y(), pen)
        text = scene.addText(f"peak {human_size(peak)}/s", QFont("Segoe UI", 11))
        text.setDefaultTextColor(QColor(MUTED))
        text.setPos(4, 4)


class ActivityFeed:
    """An append-only live event feed shared by the Scan and Organize screens.
    Every line is timestamped and colour-coded by kind, the newest line stays in view while a run streams
    into it, and the buffer is capped so a long scan cannot grow without bound. One implementation means the
    two screens cannot drift apart in how they present progress.
    """

    KINDS = ("info", "good", "warn", "bad", "muted", "head")

    def __init__(self, widget: QTextEdit, limit=500, follow=True, stamp=True):
        self.widget = widget
        self.limit = limit
        self.follow = follow
        self.stamp = stamp
        self._formats = {}
        for kind in self.KINDS:
            self._formats[kind] = self._color(kind)

    def _color(self, kind):
        return {"info": TEXT, "good": GREEN, "warn": ORANGE, "bad": RED, "muted": MUTED, "head": ACCENT_HI}.get(kind, TEXT)

    def clear(self):
        self.widget.clear()

    def write(self, message: str, kind="info", when=None):
        """Appends one line. Safe to call from a progress callback that fires rapidly."""
        try:
            cursor = self.widget.textCursor()
            cursor.movePosition(QTextCursor.End)
            if self.stamp:
                cursor.insertText(f"{clock_stamp(when)}  ", self._formats[kind])
                cursor.insertText(f"{message}\n", self._formats[kind])
            else:
                cursor.insertText(f"{message}\n", self._formats[kind])
            # Cap the buffer
            block = self.widget.document().firstBlock()
            count = 0
            while block.isValid():
                count += 1
                block = block.next()
            if count > self.limit:
                cursor = self.widget.textCursor()
                cursor.movePosition(QTextCursor.Start)
                for _ in range(count - self.limit):
                    cursor.movePosition(QTextCursor.NextBlock, QTextCursor.KeepAnchor)
                cursor.removeSelectedText()
                cursor.deletePreviousChar()
            if self.follow:
                pin_bottom(self.widget)
        except RuntimeError:
            pass

    def update(self, key, message, kind="info", when=None):
        """Replaces the most recent line in place when it carries the same key."""
        if key == getattr(self, "_last_key", None):
            try:
                cursor = self.widget.textCursor()
                cursor.movePosition(QTextCursor.End)
                cursor.select(QTextCursor.LineUnderCursor)
                if cursor.selectedText():
                    cursor.removeSelectedText()
            except RuntimeError:
                pass
        self._last_key = key
        self.write(message, kind, when)

    def break_run(self):
        """Forgets the live-line key so the next update starts a new line."""
        self._last_key = None


def reveal_staggered(widgets, root, stagger=80, interval=16):
    """Sequentially reveal a list of widgets with a fade-in, matching the HTML catalog's
    IntersectionObserver .in-view animation."""
    states = []
    for w in widgets:
        states.append({"w": w, "step": 0, "orig_opacity": 1.0})
        w.setGraphicsEffect(None)  # placeholder for future opacity animation

    def _tick(idx):
        if idx < len(widgets):
            widgets[idx].show()

    for idx in range(len(widgets)):
        QTimer.singleShot(idx * stagger, lambda i=idx: _tick(i))


class Tooltip:
    """Hover tooltip matching the HTML catalog's data-tip callout.
    Shows a small styled label below the widget on mouse-enter, removes it on
    mouse-leave. Used on buttons and icons where a short hint clarifies intent
    without consuming space in the layout.
    """

    def __init__(self, widget: QWidget, text: str):
        self.widget = widget
        self.text = text
        self.tip: Optional[QDialog] = None
        widget.enterEvent = lambda event: self._show() or None
        widget.leaveEvent = lambda event: self._hide() or None

    def _create_tip(self):
        if self.tip is not None:
            return
        self.tip = QDialog(self.widget.window())
        self.tip.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.tip.setAttribute(Qt.WA_TranslucentBackground)
        self.tip.setStyleSheet(f"background-color: {ACCENT_HI}; border-radius: 4px;")
        layout = QVBoxLayout(self.tip)
        layout.setContentsMargins(8, 4, 8, 4)
        label = QLabel(self.text, self.tip)
        label.setStyleSheet("color: white; font-weight: bold; font-size: 11px;")
        layout.addWidget(label)
        self.tip.adjustSize()

    def _hide(self):
        if self.tip is not None:
            self.tip.hide()
            self.tip = None

    def _show(self):
        try:
            self._create_tip()
            pos = self.widget.mapToGlobal(self.widget.rect().bottomRight())
            self.tip.move(pos.x() - self.tip.width() // 2, pos.y() - 20)
            self.tip.show()
        except RuntimeError:
            pass


class StatusBar(QFrame):
    """A simple status bar at bottom of windows."""

    def __init__(self, parent: QWidget, fg_color=BG, **kw):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {fg_color}; border-top: 1px solid {BORDER};")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        self.label = QLabel("", self)
        self.label.setStyleSheet(f"color: {MUTED};")
        layout.addWidget(self.label)

    def set(self, text: str):
        self.label.setText(text)


def center_window(window: QWidget, width=None, height=None):
    """Center a window on screen."""
    if width is None:
        width = window.width()
    if height is None:
        height = window.height()
    screen = window.screen() or QApplication.primaryScreen()
    if screen:
        rect = screen.availableGeometry()
        x = rect.x() + (rect.width() - width) // 2
        y = rect.y() + (rect.height() - height) // 2
        window.move(x, y)
    return window


def tooltip(widget: QWidget, text: str):
    """Attach a hover tooltip to a widget."""
    return Tooltip(widget, text)


def load_ui(ui_path: str, parent: QWidget | None = None, logger=None) -> QWidget:
    """Load a .ui form file and return its root widget.

    Use this to inject widget .ui files (game_card, metadata_panel, etc.) into
    screen placeholders at runtime, so the visual design done in Qt Designer is
    what actually appears in the app.
    """
    if logger:
        logger.info("UI", f"LOAD_UI {ui_path}")
    loader = QUiLoader()
    file = QFile(ui_path)
    if not file.open(QFile.ReadOnly):
        if logger:
            logger.error("UI", f"LOAD_UI_FAILED cannot open {ui_path}")
        raise FileNotFoundError(f"Cannot open .ui file: {ui_path}")
    widget = loader.load(file, parent)
    file.close()
    if widget is None:
        if logger:
            logger.error("UI", f"LOAD_UI_FAILED QUiLoader returned None for {ui_path}")
        raise RuntimeError(f"QUiLoader failed to load: {ui_path}")
    if logger:
        logger.info("UI", f"LOAD_UI_OK {ui_path} root={type(widget).__name__} objectName={widget.objectName()}")
    return widget


def find_child(screen: QWidget, widget_type, name: str, logger=None, screen_name: str | None = None):
    """Return a widget found by objectName, logging a WARNING if it is absent.

    A None result means the .ui file no longer declares a widget with that
    objectName, so the designed control will never appear on screen.
    """
    widget = screen.findChild(widget_type, name)
    if widget is None and logger:
        tag = screen_name or type(screen).__name__
        logger.warning("UI", f"FIND_CHILD_MISSING screen={tag} type={widget_type.__name__} name={name}")
    return widget

