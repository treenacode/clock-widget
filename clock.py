"""Clock Overlay App

A transparent, always-on-top desktop overlay built with PySide6: a clock, countdown
timers and alarms, controlled from a system-tray icon.

Settings live in ``clock_overlay_config.json`` next to the executable (or next to this
script when it is run from source).
"""

import sys
import json
import os
import re
import winreg
import ctypes
import logging
import tempfile
from datetime import datetime, timedelta
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QLabel,
    QSystemTrayIcon,
    QMenu,
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QTabWidget,
    QColorDialog,
    QSpinBox,
    QSlider,
    QCheckBox,
    QLineEdit,
    QComboBox,
    QListWidget,
    QTextEdit,
    QGroupBox,
    QFormLayout,
    QFileDialog,
    QMessageBox,
    QTimeEdit,
    QSizeGrip,
    QFontComboBox,
    QStyle,
    QSizePolicy,
)
from PySide6.QtCore import Qt, QTimer, QTime, Signal, QSize, QPoint, QRect
from PySide6.QtGui import (
    QFont,
    QFontMetrics,
    QColor,
    QIcon,
    QPalette,
    QAction,
    QFontDatabase,
    QPainter,
    QPen,
)
import winsound
import threading


def apply_win11_window_style(widget, use_mica=False):
    """Applies native Windows 11 light titlebar, rounded corners, and optional Mica backdrop."""
    if sys.platform != 'win32':
        return
    try:
        hwnd = int(widget.winId())
        dwmapi = ctypes.windll.dwmapi

        # 1. Light Mode Titlebar (DWMWA_USE_IMMERSIVE_DARK_MODE = 20, 0 = Light)
        dark_mode = ctypes.c_int(0)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark_mode), ctypes.sizeof(dark_mode))

        # 2. Rounded Corners (DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2)
        corner_pref = ctypes.c_int(2)
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner_pref), ctypes.sizeof(corner_pref))

        # 3. Mica Backdrop (DWMWA_SYSTEMBACKDROP_TYPE = 38, DWMSBT_MAINWINDOW = 2)
        if use_mica:
            backdrop = ctypes.c_int(2)
            dwmapi.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(backdrop), ctypes.sizeof(backdrop))
    except Exception:
        pass


WIN11_LIGHT_QSS = """
QDialog {
    background-color: #FFFFFF;
    color: #1A1A1A;
    font-family: "Segoe UI Variable", "Segoe UI", sans-serif;
    font-size: 15px;
}
QLabel {
    color: #1A1A1A;
    background: transparent;
}
/* font size only inside dialogs: unscoped, this rule pinned every overlay label to 15px,
   because a stylesheet font-size beats setFont() */
QDialog QLabel {
    font-size: 15px;
}
/* Modern Segmented/Underline Tabs */
QTabWidget::pane {
    border: 1px solid #E5E5E5;
    background-color: #FAFAFA;
    border-radius: 8px;
    top: -1px;
}
QTabBar::tab {
    background: transparent;
    color: #5C5C5C;
    padding: 9px 18px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-size: 15px;
    font-weight: 500;
}
QTabBar::tab:hover {
    background-color: #F2F2F2;
    color: #1A1A1A;
}
QTabBar::tab:selected {
    color: #0067C0;
    background-color: #FAFAFA;
    border-bottom: 2px solid #0067C0;
    font-weight: 600;
}
/* Cards replacing clunky GroupBoxes */
QGroupBox {
    background-color: #FFFFFF;
    border: 1px solid #E5E5E5;
    border-radius: 8px;
    margin-top: 24px;
    padding: 14px;
    font-size: 15px;
    font-weight: 600;
    color: #1A1A1A;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 8px;
    padding: 0 4px;
    color: #444444;
    font-size: 14px;
}
/* Standard & Primary Fluent Buttons */
QPushButton {
    background-color: #FFFFFF;
    color: #1A1A1A;
    border: 1px solid #D1D1D1;
    border-bottom: 1px solid #B8B8B8;
    border-radius: 6px;
    padding: 7px 16px;
    font-size: 15px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #F6F6F6;
}
QPushButton:pressed {
    background-color: #EDEDED;
    color: #5C5C5C;
}
QPushButton:disabled {
    background-color: #F5F5F5;
    color: #A0A0A0;
    border-color: #E5E5E5;
}
QPushButton[accent="true"] {
    background-color: #0067C0;
    color: #FFFFFF;
    border: none;
    font-weight: 600;
}
QPushButton[accent="true"]:hover {
    background-color: #1975C5;
}
QPushButton[accent="true"]:pressed {
    background-color: #005A9E;
}
/* Inputs, SpinBoxes, Combos */
QLineEdit, QSpinBox, QTimeEdit, QComboBox, QFontComboBox, QTextEdit {
    background-color: #FFFFFF;
    color: #1A1A1A;
    border: 1px solid #D1D1D1;
    border-bottom: 1px solid #8A8A8A;
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 15px;
    selection-background-color: #0067C0;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QSpinBox:focus, QTimeEdit:focus, QComboBox:focus, QFontComboBox:focus, QTextEdit:focus {
    background-color: #FFFFFF;
    border: 1px solid #D1D1D1;
    border-bottom: 2px solid #0067C0;
}
QComboBox::drop-down, QFontComboBox::drop-down {
    border: none;
    width: 26px;
}
QComboBox QAbstractItemView, QFontComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #1A1A1A;
    border: 1px solid #D1D1D1;
    border-radius: 6px;
    font-size: 15px;
    selection-background-color: #F0F0F0;
    selection-color: #1A1A1A;
}
/* List Widget */
QListWidget {
    background-color: #FFFFFF;
    border: 1px solid #E5E5E5;
    border-radius: 8px;
    padding: 4px;
    font-size: 15px;
    outline: none;
}
QListWidget::item {
    padding: 9px 12px;
    border-radius: 6px;
    margin: 2px 0px;
    color: #1A1A1A;
}
QListWidget::item:hover {
    background-color: #F3F3F3;
}
QListWidget::item:selected {
    background-color: #EBF3FC;
    color: #0067C0;
    font-weight: 600;
}
/* Checkboxes */
QCheckBox {
    spacing: 8px;
    color: #1A1A1A;
    font-size: 15px;
}
QCheckBox::indicator {
    width: 19px;
    height: 19px;
    border-radius: 4px;
    border: 1px solid #8A8A8A;
    background-color: #FFFFFF;
}
QCheckBox::indicator:hover {
    border-color: #0067C0;
    background-color: #F6F6F6;
}
QCheckBox::indicator:checked {
    background-color: #0067C0;
    border-color: #0067C0;
}
/* Windows 11 Pill Sliders */
QSlider::groove:horizontal {
    height: 4px;
    background: #D1D1D1;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: #0067C0;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: #0067C0;
    border: 4px solid #FFFFFF;
    width: 12px;
    height: 12px;
    margin: -8px 0;
    border-radius: 10px;
}
QSlider::handle:horizontal:hover {
    background: #1975C5;
}
/* Message Boxes */
QMessageBox {
    background-color: #FFFFFF;
    color: #1A1A1A;
    font-size: 15px;
}
"""


# ---------------------------------------------------------------------------------------
# Auto-fit text: the largest font that fits a label's box in BOTH width and height
# ---------------------------------------------------------------------------------------


def _scratch_font(family, weight, px):
    font = QFont(family)
    font.setWeight(weight)
    font.setPixelSize(px)
    return font


def fit_font_px(family, weight, samples, avail_w, avail_h, wrap=False, min_px=6, max_px=8192):
    """Largest pixel size at which every sample text fits inside avail_w x avail_h.

    Width and height are both checked, so the result is capped by whichever edge the text reaches
    first: make a box taller without making it wider and the size stops growing once the text
    touches the left/right edges, and the other way round. With wrap=True the text may break into
    lines (word wrap), so a taller box lets the font grow by wrapping into more lines.

    It measures with QFontMetrics on a scratch font instead of changing a real label's font and
    asking sizeHint() for every candidate size: no widget is touched, so nothing re-lays-out, and
    sizeHint() of a word-wrapped label is only a guess at a pleasant shape anyway - it does not
    answer "does this text fit in the width I actually have?".
    """
    flags = int(Qt.AlignLeft) | (int(Qt.TextWordWrap) if wrap else int(Qt.TextSingleLine))
    unbounded = QRect(0, 0, avail_w, 1 << 20)

    def fits(px):
        fm = QFontMetrics(_scratch_font(family, weight, px))
        if wrap:
            for text in samples:
                box = fm.boundingRect(unbounded, flags, text)
                if box.width() > avail_w or box.height() > avail_h:
                    return False
            return True
        return fm.height() <= avail_h and all(fm.horizontalAdvance(text) <= avail_w for text in samples)

    # a line is at least about as tall as its font size, so no size above the box height can fit;
    # max_px also keeps the search where Qt's font metrics are reliable (they break down far above
    # anything a screen can show)
    lo, hi = min_px, min(max_px, max(min_px, int(avail_h * 1.1)))
    if not fits(lo):
        return lo
    while lo < hi:  # binary search for the largest size that still fits
        mid = (lo + hi + 1) // 2
        if fits(mid):
            lo = mid
        else:
            hi = mid - 1
    return lo


def _samples_from_patterns(family, weight, patterns, keep=2):
    """Turn patterns (0 = any digit) into real texts using the font's widest digit.

    If there are more than `keep` candidates only the widest ones are kept (they decide the fit).
    """
    ruler = QFontMetrics(_scratch_font(family, weight, 64))
    digit = max('0123456789', key=ruler.horizontalAdvance)
    texts = [pattern.replace('0', digit) for pattern in patterns]
    if len(texts) > keep:
        texts = sorted(texts, key=ruler.horizontalAdvance, reverse=True)[:keep]
    return texts


class AutoFitLabel(QLabel):
    """A QLabel whose font is always the largest one that fits inside the label's own box.

    The label refits itself whenever the layout resizes it, using the size it was actually given
    (so there is no stale-geometry problem), and its size policy is Ignored, so the text size never
    feeds back into the layout or into the window's minimum size.
    """

    MIN_PX = 6  # smallest font tried; below this nothing is readable anyway
    SLACK_PX = 2  # keeps glyph overhang (bold/italic) off the edge of the box

    def __init__(self, text='', family=None, weight=QFont.Weight.Normal, parent=None):
        super().__init__(text, parent)
        self._family = family or QFont().family()
        self._weight = weight
        self._samples = None
        self._fit_key = None
        self._applied = None
        self._warned = False
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def configure(self, family, weight, patterns=None):
        """Set the font family/weight and the texts that must fit, then refit.

        patterns: texts the label has to be able to show, with 0 standing for any digit (replaced by
        the font's widest digit). A clock is fitted to '00:00' so its size doesn't change from one
        minute to the next. None means: fit whatever text the label currently shows.
        """
        self._family = family
        self._weight = weight
        self._samples = _samples_from_patterns(family, weight, patterns) if patterns else None
        self._fit_key = None
        self.refit()

    def setText(self, text):
        super().setText(text)
        if self._samples is None:
            self.refit()

    def refit(self):
        box = self.contentsRect()
        avail_w, avail_h = box.width() - self.SLACK_PX, box.height()
        if avail_w <= 0 or avail_h <= 0:
            return
        samples = self._samples or [self.text()]
        wrap = self.wordWrap()
        key = (avail_w, avail_h, self._family, int(self._weight), tuple(samples), wrap)
        if key == self._fit_key:
            return
        self._fit_key = key
        px = fit_font_px(self._family, self._weight, samples, avail_w, avail_h, wrap, self.MIN_PX)
        spec = (self._family, int(self._weight), px)
        if spec != self._applied:
            self._applied = spec
            self.setFont(_scratch_font(self._family, self._weight, px))
            if self.font().pixelSize() != px and not self._warned:
                # a stylesheet font-size beats setFont(); say so instead of failing silently
                self._warned = True
                log.warning('A stylesheet overrides the font of %r: wanted %spx, got %spx',
                            self.text()[:20], px, self.font().pixelSize())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refit()

    def showEvent(self, event):
        super().showEvent(event)
        self.refit()


def _largest_px(fits, lo, hi):
    """Largest px in [lo, hi] for which fits(px) is true (lo if none). fits must be monotonic."""
    if hi <= lo or not fits(lo):
        return lo
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if fits(mid):
            lo = mid
        else:
            hi = mid - 1
    return lo


def fit_clock_block(family, date_samples, time_samples, avail_w, avail_h, date_scale,
                    date_weight=QFont.Weight.Normal, time_weight=QFont.Weight.DemiBold,
                    min_px=6, max_px=8192):
    """Font sizes (date_px, time_px) for a date line above a time line, fitted as ONE block.

    The date is always `date_scale` x the size of the time, so it is never left tiny next to a huge
    time. The pair is made as large as the box allows: the date must fit the width, the time must fit
    the width, and both lines together must fit the height. When the date is what runs out of room
    (it is the long line), the time is kept in proportion to it - that is the "margin for the time".
    """
    date_scale = min(1.0, max(0.2, date_scale))

    def width_fit(weight, samples):
        def fits(px):
            fm = QFontMetrics(_scratch_font(family, weight, px))
            return all(fm.horizontalAdvance(text) <= avail_w for text in samples)

        return _largest_px(fits, min_px, min(max_px, max(min_px, avail_w * 4)))

    date_w = width_fit(date_weight, date_samples)
    time_w = width_fit(time_weight, time_samples)

    def date_px(time_px):
        return max(min_px, min(date_w, int(time_px * date_scale)))

    def fits_height(time_px):
        date_h = QFontMetrics(_scratch_font(family, date_weight, date_px(time_px))).height()
        time_h = QFontMetrics(_scratch_font(family, time_weight, time_px)).height()
        return date_h + time_h <= avail_h

    # the date can't be wider than the box and is date_scale x the time, so its width caps the time too
    time_cap = _largest_px(lambda t: int(t * date_scale) <= date_w, min_px, min(max_px, time_w))
    time_px = _largest_px(fits_height, min_px, time_cap)
    return date_px(time_px), time_px


class ClockFace(QWidget):
    """The date and time lines of the clock, fitted as one block and centred in the box.

    The two labels are placed by hand instead of by a layout, so the gap between the lines is
    always the same (none) however big the box is. Turning the size grip off (click-through mode)
    makes the box taller, and with a layout that extra height ended up as a margin between the
    lines; here it just becomes space above and below the block.
    """

    SLACK_PX = 2  # keeps glyph overhang off the side edges

    def __init__(self, parent=None):
        super().__init__(parent)
        self.date_label = QLabel(self)
        self.time_label = QLabel(self)
        for label in (self.date_label, self.time_label):
            label.setAlignment(Qt.AlignCenter)
            label.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self._family = QFont().family()
        self._date_scale = DEFAULT_DATE_SCALE
        self._date_samples = ['0']
        self._time_samples = ['0']
        self._fit_key = None
        self._warned = False

    def configure(self, family, date_patterns, time_patterns, date_scale):
        """Set the font and the texts that must fit (0 = any digit), then refit."""
        self._family = family
        self._date_scale = date_scale
        self._date_samples = _samples_from_patterns(family, QFont.Weight.Normal, date_patterns)
        self._time_samples = _samples_from_patterns(family, QFont.Weight.DemiBold, time_patterns)
        self._fit_key = None
        self.refit()

    def refit(self):
        width, height = self.width(), self.height()
        if width - self.SLACK_PX <= 0 or height <= 0:
            return
        key = (width, height, self._family, self._date_scale, tuple(self._date_samples), tuple(self._time_samples))
        if key == self._fit_key:
            return
        self._fit_key = key
        date_px, time_px = fit_clock_block(
            self._family, self._date_samples, self._time_samples, width - self.SLACK_PX, height, self._date_scale
        )
        date_font = _scratch_font(self._family, QFont.Weight.Normal, date_px)
        time_font = _scratch_font(self._family, QFont.Weight.DemiBold, time_px)
        date_h = QFontMetrics(date_font).height()
        time_h = QFontMetrics(time_font).height()
        top = max(0, (height - date_h - time_h) // 2)
        self.date_label.setFont(date_font)
        self.time_label.setFont(time_font)
        self.date_label.setGeometry(0, top, width, date_h)
        self.time_label.setGeometry(0, top + date_h, width, time_h)
        if not self._warned and (
            self.date_label.font().pixelSize() != date_px or self.time_label.font().pixelSize() != time_px
        ):
            # a stylesheet font-size beats setFont(); say so instead of failing silently
            self._warned = True
            log.warning(
                'A stylesheet overrides the clock fonts: wanted %s/%spx, got %s/%spx',
                date_px, time_px, self.date_label.font().pixelSize(), self.time_label.font().pixelSize(),
            )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refit()

    def showEvent(self, event):
        super().showEvent(event)
        self.refit()


class TriangleSizeGrip(QSizeGrip):
    """Custom size grip with subtle Fluent corner indicator"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(16, 16)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(255, 255, 255, 110), 1.5)
        painter.setPen(pen)
        painter.setBrush(QColor(255, 255, 255, 50))
        points = [QPoint(14, 14), QPoint(14, 5), QPoint(5, 14)]
        painter.drawPolygon(points)
        painter.end()


class TimerCompletionWidget(QWidget):
    """Timer 완료 메시지 위젯"""

    closed = Signal()

    def __init__(self, timer_name, config, parent_timer_widget):
        super().__init__()
        self.timer_name = timer_name
        self.config = config
        self.parent_timer_widget = parent_timer_widget
        self.dragging = False
        self.offset = None
        self.init_ui()

    def init_ui(self):
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        self.container = QWidget()
        self.container.setObjectName('completion_container')
        container_layout = QVBoxLayout()
        container_layout.setContentsMargins(18, 16, 18, 16)
        container_layout.setSpacing(12)
        message = QLabel(f'✅ {self.timer_name} 완료!')
        message.setAlignment(Qt.AlignCenter)
        message.setFont(QFont('Segoe UI Variable', 22, QFont.Bold))
        # 15px is what this label has always been shown at (the old global QLabel rule forced it)
        message.setStyleSheet('color: #1A1A1A; background: transparent; border: none; font-size: 15px;')
        close_btn = QPushButton('닫기 (타이머도 닫힘)')
        close_btn.clicked.connect(self.close_both)
        close_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #0067C0;
                color: #FFFFFF;
                border: none;
                padding: 9px 16px;
                border-radius: 6px;
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 14px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #1975C5;
            }
            QPushButton:pressed {
                background-color: #005A9E;
            }
            """
        )
        container_layout.addWidget(message)
        container_layout.addWidget(close_btn)
        self.container.setLayout(container_layout)
        self.container.setStyleSheet(
            """
            QWidget#completion_container {
                background-color: rgba(255, 255, 255, 248);
                border: 1px solid rgba(0, 0, 0, 0.14);
                border-radius: 12px;
            }
            """
        )
        layout.addWidget(self.container)
        self.setLayout(layout)
        completion_config = self.config.config.get(
            'timer_completion_message', {'position': [400, 300], 'size': [340, 140]}
        )
        position = completion_config.get('position', [400, 300])
        size = completion_config.get('size', [340, 140])
        self.move(position[0], position[1])
        self.resize(size[0], size[1])

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = True
            self.offset = event.position().toPoint()
            return

    def mouseMoveEvent(self, event):
        if self.dragging:
            self.move(self.mapToGlobal(event.position().toPoint() - self.offset))
            return

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = False
            return

    def close_both(self):
        """완료 메시지와 타이머 모두 닫기"""
        pos = self.pos()
        size = self.size()
        self.config.config['timer_completion_message'] = {
            'position': [pos.x(), pos.y()],
            'size': [size.width(), size.height()],
        }
        self.config.save_config()
        if self.parent_timer_widget:
            self.parent_timer_widget.close_widget()
        self.closed.emit()
        self.close()

    def closeEvent(self, event):
        pos = self.pos()
        size = self.size()
        self.config.config['timer_completion_message'] = {
            'position': [pos.x(), pos.y()],
            'size': [size.width(), size.height()],
        }
        self.config.save_config()
        event.accept()


CONFIG_FILENAME = 'clock_overlay_config.json'


def get_app_dir():
    """Folder of the .exe (frozen build) or of this script.

    The settings file is resolved against this folder instead of the current working
    directory: Windows starts auto-start programs with an unrelated working directory
    (usually C:\\Windows\\System32), so a relative path silently lost the settings there.
    """
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------------------
# Logging, taskbar detection and Windows auto-start (registry "Run" key)
# ---------------------------------------------------------------------------------------

LOG_FILENAME = 'clock_overlay.log'
RUN_KEY_PATH = r'Software\Microsoft\Windows\CurrentVersion\Run'
AUTOSTART_VALUE_NAME = 'ClockOverlayApp'
AUTOSTART_ARG = '--autostart'
APP_BUILD = '2026-12-08 autostart-fix + font-fit v4'  # written to clock_overlay.log at startup
DEFAULT_DATE_SCALE = 0.65  # the date is drawn at this fraction of the time size
DATE_FORMATS = {'long': '%B %d, %Y', 'short': '%b %d, %Y', 'numeric': '%Y-%m-%d'}

log = logging.getLogger('clock_overlay')
log.addHandler(logging.NullHandler())


def setup_logging():
    """Write a small log file next to the exe (or in %LOCALAPPDATA% if that folder is read-only).

    A windowed build has no console, so without a log file a failure at login (silent exit,
    missing tray icon) leaves no trace at all.
    """
    log.setLevel(logging.INFO)
    fallback = os.path.join(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir(), 'ClockOverlayApp')
    for folder in (get_app_dir(), fallback):
        path = os.path.join(folder, LOG_FILENAME)
        try:
            os.makedirs(folder, exist_ok=True)
            try:
                if os.path.getsize(path) > 200_000:
                    os.remove(path)
            except OSError:
                pass
            handler = logging.FileHandler(path, encoding='utf-8')
        except OSError:
            continue
        handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
        log.addHandler(handler)
        log.info('---------------- start (log file: %s) ----------------', path)
        return path
    return None


def _log_uncaught(exc_type, exc, tb):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    log.critical('Uncaught exception', exc_info=(exc_type, exc, tb))


def taskbar_ready():
    """True once Explorer has created the taskbar.

    Right after login a program that starts too early can add its tray icon before the taskbar
    exists, and the icon is silently lost.
    """
    if sys.platform != 'win32':
        return True
    try:
        find_window = ctypes.windll.user32.FindWindowW
        find_window.restype = ctypes.c_void_p
        return bool(find_window('Shell_TrayWnd', None))
    except Exception:
        return True


def is_temp_location():
    """True when the app runs from a temp folder, e.g. started from inside a downloaded .zip."""
    me = sys.executable if getattr(sys, 'frozen', False) else __file__
    me = os.path.normcase(os.path.abspath(me))
    temp = os.path.normcase(os.path.abspath(tempfile.gettempdir())) + os.sep
    return me.startswith(temp)


def build_startup_command():
    """Command line stored in the Run key: absolute, always quoted, with the --autostart flag.

    The quotes matter: Windows splits an unquoted command at the first space, so a path such as
    "Jane Doe" or "ClockApp (1)" in the folder name means the program never starts.
    """
    if getattr(sys, 'frozen', False):
        return f'"{os.path.abspath(sys.executable)}" {AUTOSTART_ARG}'
    interpreter = sys.executable
    folder, name = os.path.split(interpreter)
    if name.lower() == 'python.exe':
        windowless = os.path.join(folder, 'pythonw.exe')
        if os.path.exists(windowless):
            interpreter = windowless
    return f'"{interpreter}" "{os.path.abspath(__file__)}" {AUTOSTART_ARG}'


def read_auto_start():
    """The command currently stored in the Run key for this app, or None."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            return winreg.QueryValueEx(key, AUTOSTART_VALUE_NAME)[0]
    except OSError:
        return None


def write_auto_start(enable):
    """Create/refresh (enable=True) or remove (enable=False) the Run-key entry.

    Returns (ok, error_text).
    """
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                command = build_startup_command()
                winreg.SetValueEx(key, AUTOSTART_VALUE_NAME, 0, winreg.REG_SZ, command)
                log.info('Auto-start enabled: %s', command)
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_VALUE_NAME)
                    log.info('Auto-start disabled')
                except FileNotFoundError:
                    pass
        return True, ''
    except OSError as e:
        log.error('Failed to update auto-start: %s', e)
        return False, str(e)


def refresh_auto_start(enabled):
    """Re-point the Run-key entry at the exe that is running right now.

    The entry stores an absolute path. If the exe is later moved, or replaced by a new build in
    another folder, the entry keeps pointing at nothing: Task Manager still lists it as
    "Enabled" but Windows silently starts nothing at login.
    """
    if not enabled:
        return
    try:
        if is_temp_location():
            log.warning('Running from a temp folder - auto-start entry left unchanged')
            return
        if read_auto_start() == build_startup_command():
            log.info('Auto-start entry already correct')
            return
        ok, err = write_auto_start(True)
        log.info('Auto-start entry refreshed: ok=%s %s', ok, err)
    except Exception:
        # Housekeeping must never stop the app from starting.
        log.exception('Could not refresh the auto-start entry')


class Config:
    """Configuration management class"""

    def __init__(self):
        self.config_file = os.path.join(get_app_dir(), CONFIG_FILENAME)
        self._save_error_shown = False
        self.default_config = {
            'clock': {
                'font_family': 'Segoe UI Variable',
                'font_size': 36,
                'color': '#FFFFFF',
                'opacity': 0.88,
                'position': [100, 100],
                'size': [260, 125],
                'click_through': False,
                'resizable': True,
                'time_format': '24',
                'date_scale': DEFAULT_DATE_SCALE,
                'date_format': 'long',
                'auto_start': False,
            },
            'quick_timer': {'position': [200, 200], 'size': [320, 165], 'opacity': 0.9},
            'timer_completion_message': {'position': [400, 300], 'size': [340, 140]},
            'timer_style': {
                'font_family': 'Segoe UI Variable',
                'font_size': 32,
                'color': '#FFFFFF',
                'opacity': 0.9,
                'sound_enabled': True,
                'show_completion_message': True,
            },
            'alarm_style': {
                'font_family': 'Segoe UI Variable',
                'font_size': 16,
                'color': '#FFFFFF',
                'opacity': 0.0,
                'bold': False,
                'sound_enabled': False,
            },
            'timers': [],
            'alarms': [],
        }
        self.config = self.load_config()

    def load_config(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                    for key in self.default_config:
                        if key not in loaded:
                            loaded[key] = self.default_config[key]
                    for key in self.default_config['clock']:
                        if key not in loaded['clock']:
                            loaded['clock'][key] = self.default_config['clock'][key]
                    return loaded
            except Exception:
                return self.default_config.copy()
        return self.default_config.copy()

    def save_config(self):
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, indent=2, ensure_ascii=False)
        except OSError as e:
            print(f'Failed to save config ({self.config_file}): {e}')
            if not self._save_error_shown:
                self._save_error_shown = True
                QMessageBox.warning(
                    None,
                    'Config Error',
                    f'설정을 저장하지 못했습니다:\n{self.config_file}\n\n{e}',
                )

    def export_config(self, filepath):
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(self.config, f, indent=2, ensure_ascii=False)

    def import_config(self, filepath):
        with open(filepath, 'r', encoding='utf-8') as f:
            self.config = json.load(f)
        self.save_config()


class ClockWidget(QWidget):
    """Clock/Date display widget"""

    settings_changed = Signal()

    def __init__(self, config):
        super().__init__()
        self.config = config
        self.dragging = False
        self.offset = None
        self.init_ui()
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_time)
        self.timer.start(1000)
        self.update_time()

    def init_ui(self):
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        container = QWidget()
        layout = QVBoxLayout()
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(0)
        # date above time, fitted as one block and centred (see ClockFace)
        self.face = ClockFace()
        self.date_label = self.face.date_label
        self.time_label = self.face.time_label
        layout.addWidget(self.face)
        container.setLayout(layout)
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(container)
        self.size_grip = TriangleSizeGrip(self)
        size_grip_layout = QHBoxLayout()
        size_grip_layout.setContentsMargins(0, 0, 2, 2)
        size_grip_layout.addStretch()
        size_grip_layout.addWidget(self.size_grip)
        main_layout.addLayout(size_grip_layout)
        self.setLayout(main_layout)
        self.setMinimumSize(50, 30)
        self.apply_style()
        self.restore_position()
        self.restore_size()
        self.adjust_font_size()

    def apply_style(self):
        cfg = self.config.config['clock']
        color = cfg['color']
        opacity = int(cfg['opacity'] * 255)
        border_alpha = min(40, int(cfg['opacity'] * 45))
        self.setStyleSheet(f"""
            QWidget {{
                background-color: rgba(32, 32, 32, {opacity});
                border: 1px solid rgba(255, 255, 255, {border_alpha});
                border-radius: 12px;
            }}
            QLabel {{
                color: {color};
                background-color: transparent;
                border: none;
                padding: 0px;
            }}
        """)
        resizable = cfg.get('resizable', True)
        click_through = cfg['click_through']
        if resizable and not click_through:
            self.size_grip.setFixedSize(16, 16)
            self.size_grip.setVisible(True)
        else:
            self.size_grip.setFixedSize(0, 0)
            self.size_grip.setVisible(False)
        if click_through:
            self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        else:
            self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        current_size = self.size()
        if self.isVisible():
            self.hide()
            self.show()
        if self.layout():
            self.layout().invalidate()
        self.resize(current_size)
        self.update()
        self.adjust_font_size()

    def adjust_font_size(self, now=None):
        """Refit the date/time block (also picks up a new font, 12/24h format, date format/size or month)."""
        now = now or datetime.now()
        cfg = self.config.config['clock']
        family = cfg['font_family']
        time_format = cfg['time_format']
        date_format = cfg.get('date_format', 'long')
        scale = cfg.get('date_scale', DEFAULT_DATE_SCALE)
        if time_format == '12':
            suffixes = {datetime(2000, 1, 1, hour).strftime('%p') for hour in (0, 12)}
            time_patterns = [f'00:00 {suffix}' for suffix in suffixes]
        else:
            time_patterns = ['00:00']
        # The date is fitted to this month's name (digits count as the widest digit), so a short month
        # gets a bigger font. It is refitted once when the month changes, not every day.
        if date_format == 'numeric':
            date_patterns = ['0000-00-00']
        else:
            date_patterns = [f"{now.strftime('%b' if date_format == 'short' else '%B')} 00, 0000"]
        self.face.configure(family, date_patterns, time_patterns, scale)
        self._fitted_for = (family, time_format, scale, date_format, now.month)

    def update_time(self):
        now = datetime.now()
        cfg = self.config.config['clock']
        date_format = cfg.get('date_format', 'long')
        date_str = now.strftime(DATE_FORMATS.get(date_format, DATE_FORMATS['long']))
        fit_state = (
            cfg['font_family'], cfg['time_format'], cfg.get('date_scale', DEFAULT_DATE_SCALE), date_format, now.month
        )
        if getattr(self, '_fitted_for', None) != fit_state:
            self.adjust_font_size(now)
        if cfg['time_format'] == '12':
            time_str = now.strftime('%I:%M %p')
        else:
            time_str = now.strftime('%H:%M')
        self.date_label.setText(date_str)
        self.time_label.setText(time_str)

    def restore_position(self):
        pos = self.config.config['clock']['position']
        self.move(pos[0], pos[1])

    def restore_size(self):
        size = self.config.config['clock'].get('size', [260, 125])
        self.resize(size[0], size[1])

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            if not self.config.config['clock']['click_through']:
                self.dragging = True
                self.offset = event.position().toPoint()
                return
            return

    def mouseMoveEvent(self, event):
        if self.dragging:
            self.move(self.mapToGlobal(event.position().toPoint() - self.offset))
            return

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = False
            pos = self.pos()
            self.config.config['clock']['position'] = [pos.x(), pos.y()]
            self.config.save_config()
            return

    def resizeEvent(self, event):
        super().resizeEvent(event)
        size = self.size()
        self.config.config['clock']['size'] = [size.width(), size.height()]
        self.config.save_config()


class TimerWidget(QWidget):
    """Timer widget"""

    closed = Signal()

    def __init__(self, preset, config):
        super().__init__()
        self.preset = preset
        self.config = config
        self.remaining_seconds = preset['duration']
        self.is_running = False
        self.is_paused = False
        self.sound_thread = None
        self.stop_sound = False
        self.dragging = False
        self.offset = None

        self.opacity_value = preset.get('opacity', 0.9)

        timer_style = self.config.config['timer_style']
        self.sound_enabled = preset.get('sound_enabled', timer_style.get('sound_enabled', True))
        self.show_completion_message = preset.get(
            'show_completion_message', timer_style.get('show_completion_message', True)
        )

        self.completion_widget = None

        self.init_ui()

        self.timer = QTimer()
        self.timer.timeout.connect(self.update_timer)

    def init_ui(self):
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        self.container = QWidget()
        self.container.setObjectName('timer_container')
        container_layout = QVBoxLayout()
        container_layout.setContentsMargins(14, 12, 14, 12)
        container_layout.setSpacing(8)
        self.time_label = AutoFitLabel(
            self.format_time(self.remaining_seconds), 'Segoe UI Variable', QFont.Weight.Bold
        )
        self.time_label.setAlignment(Qt.AlignCenter)
        self.time_label.setMinimumHeight(24)
        # fit to the widest text this timer will show (HH:MM:SS above an hour) so the size never jumps
        longest = self.format_time(max(self.preset['duration'], self.remaining_seconds))
        self.time_label.configure('Segoe UI Variable', QFont.Weight.Bold, [re.sub(r'\d', '0', longest)])
        button_layout = QHBoxLayout()
        button_layout.setSpacing(6)
        self.start_btn = QPushButton('Start')
        self.start_btn.setObjectName('start_btn')
        self.pause_btn = QPushButton('Pause')
        self.reset_btn = QPushButton('Reset')
        self.close_btn = QPushButton('Close')
        self.start_btn.clicked.connect(self.start_timer)
        self.pause_btn.clicked.connect(self.pause_timer)
        self.reset_btn.clicked.connect(self.reset_timer)
        self.close_btn.clicked.connect(self.close_widget)
        self.pause_btn.setEnabled(False)
        button_layout.addWidget(self.start_btn)
        button_layout.addWidget(self.pause_btn)
        button_layout.addWidget(self.reset_btn)
        button_layout.addWidget(self.close_btn)
        container_layout.addWidget(self.time_label)
        container_layout.addLayout(button_layout)
        opacity_layout = QHBoxLayout()
        opacity_layout.setSpacing(8)
        opacity_label = QLabel('Opacity')
        opacity_label.setStyleSheet('color: #E0E0E0; font-size: 12px;')
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setMinimum(10)
        self.opacity_slider.setMaximum(100)
        self.opacity_slider.setValue(int(self.opacity_value * 100))
        self.opacity_slider.valueChanged.connect(self.change_opacity)
        opacity_layout.addWidget(opacity_label)
        opacity_layout.addWidget(self.opacity_slider)
        container_layout.addLayout(opacity_layout)
        self.container.setLayout(container_layout)
        main_layout.addWidget(self.container)
        self.size_grip = TriangleSizeGrip(self)
        size_grip_layout = QHBoxLayout()
        size_grip_layout.setContentsMargins(0, 0, 2, 2)
        size_grip_layout.addStretch()
        size_grip_layout.addWidget(self.size_grip)
        main_layout.addLayout(size_grip_layout)
        self.setLayout(main_layout)
        self.apply_style()
        if 'position' in self.preset:
            self.move(self.preset['position'][0], self.preset['position'][1])
        else:
            self.move(200, 200)
        if 'size' in self.preset:
            self.resize(self.preset['size'][0], self.preset['size'][1])
            return
        self.resize(320, 165)

    def apply_style(self):
        opacity = int(self.opacity_value * 255)
        border_alpha = min(40, int(self.opacity_value * 45))
        self.container.setStyleSheet(f"""
            QWidget#timer_container {{
                background-color: rgba(32, 32, 32, {opacity});
                border: 1px solid rgba(255, 255, 255, {border_alpha});
                border-radius: 12px;
            }}
            QLabel {{
                color: #FFFFFF;
                background-color: transparent;
                border: none;
            }}
            QPushButton {{
                background-color: rgba(255, 255, 255, 0.10);
                color: #FFFFFF;
                border: 1px solid rgba(255, 255, 255, 0.12);
                padding: 6px 10px;
                border-radius: 6px;
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 12px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background-color: rgba(255, 255, 255, 0.16);
            }}
            QPushButton:pressed {{
                background-color: rgba(255, 255, 255, 0.06);
            }}
            QPushButton:disabled {{
                background-color: rgba(255, 255, 255, 0.03);
                color: rgba(255, 255, 255, 0.35);
                border-color: rgba(255, 255, 255, 0.04);
            }}
            QPushButton#start_btn {{
                background-color: #60CDFF;
                color: #000000;
                border: none;
                font-weight: 600;
            }}
            QPushButton#start_btn:hover {{
                background-color: #77D5FF;
            }}
            QPushButton#start_btn:disabled {{
                background-color: rgba(96, 205, 255, 0.25);
                color: rgba(0, 0, 0, 0.5);
            }}
            QSlider::groove:horizontal {{
                height: 4px;
                background: rgba(255, 255, 255, 0.2);
                border-radius: 2px;
            }}
            QSlider::sub-page:horizontal {{
                background: #60CDFF;
                border-radius: 2px;
            }}
            QSlider::handle:horizontal {{
                background: #60CDFF;
                border: 3px solid #2B2B2B;
                width: 10px;
                height: 10px;
                margin: -6px 0;
                border-radius: 8px;
            }}
        """)

    def format_time(self, seconds):
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60
        if hours > 0:
            return f'{hours:02d}:{minutes:02d}:{secs:02d}'
        return f'{minutes:02d}:{secs:02d}'

    def change_opacity(self, value):
        """불투명도 변경"""
        self.opacity_value = value / 100.0
        self.preset['opacity'] = self.opacity_value
        self.apply_style()

    def start_timer(self):
        if not self.is_running:
            self.is_running = True
            self.is_paused = False
            self.timer.start(1000)
            self.start_btn.setEnabled(False)
            self.pause_btn.setEnabled(True)
            return

    def pause_timer(self):
        if self.is_running and not self.is_paused:
            self.is_paused = True
            self.timer.stop()
            self.pause_btn.setText('Resume')
        elif self.is_running and self.is_paused:
            self.is_paused = False
            self.timer.start(1000)
            self.pause_btn.setText('Pause')

    def reset_timer(self):
        self.timer.stop()
        self.is_running = False
        self.is_paused = False
        self.remaining_seconds = self.preset['duration']
        self.time_label.setText(self.format_time(self.remaining_seconds))
        self.start_btn.setEnabled(True)
        self.pause_btn.setEnabled(False)
        self.pause_btn.setText('Pause')
        self.stop_alarm()

    def update_timer(self):
        if self.remaining_seconds > 0:
            self.remaining_seconds -= 1
            self.time_label.setText(self.format_time(self.remaining_seconds))
        else:
            self.timer.stop()
            self.is_running = False
            if self.show_completion_message:
                self.show_completion_notification()
            if self.sound_enabled:
                self.play_alarm()

    def show_completion_notification(self):
        """타이머 완료 메시지 표시"""
        self.completion_widget = TimerCompletionWidget(self.preset['name'], self.config, self)
        self.completion_widget.closed.connect(self.on_completion_closed)
        self.completion_widget.show()

    def on_completion_closed(self):
        """완료 메시지가 닫힐 때"""
        self.completion_widget = None

    def close_completion_and_timer(self):
        """완료 메시지와 타이머 모두 닫기 (미사용, 호환성 유지)"""
        if self.completion_widget:
            self.completion_widget.close()
            self.completion_widget = None
        self.close_widget()

    def play_alarm(self):
        self.stop_sound = False

        def play_loop():
            while not self.stop_sound:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
                for _ in range(20):
                    if self.stop_sound:
                        break
                    threading.Event().wait(0.1)

        self.sound_thread = threading.Thread(target=play_loop, daemon=True)
        self.sound_thread.start()

    def stop_alarm(self):
        self.stop_sound = True

    def close_widget(self):
        if self.completion_widget:
            self.completion_widget.close()
            self.completion_widget = None
        self.timer.stop()
        self.is_running = False
        self.is_paused = False
        self.stop_alarm()
        pos = self.pos()
        self.preset['position'] = [pos.x(), pos.y()]
        size = self.size()
        self.preset['size'] = [size.width(), size.height()]
        self.closed.emit()
        self.close()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = True
            self.offset = event.position().toPoint()
            return

    def mouseMoveEvent(self, event):
        if self.dragging:
            self.move(self.mapToGlobal(event.position().toPoint() - self.offset))
            return

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = False
            pos = self.pos()
            self.preset['position'] = [pos.x(), pos.y()]
            return

    def closeEvent(self, event):
        self.timer.stop()
        self.is_running = False
        self.is_paused = False
        self.stop_alarm()
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        size = self.size()
        self.preset['size'] = [size.width(), size.height()]


class AlarmWidget(QWidget):
    """Alarm widget - Minimalist Fluent design"""

    closed = Signal()

    def __init__(self, preset, config):
        super().__init__()
        self.preset = preset
        self.config = config
        self.stop_sound = False
        self.sound_thread = None
        self.dragging = False
        self.offset = None

        alarm_style = self.config.config['alarm_style']
        self.font_family = preset.get('font_family', alarm_style['font_family'])
        self.font_bold = preset.get('bold', alarm_style.get('bold', False))
        self.text_color = preset.get('text_color', alarm_style['color'])
        self.opacity_value = preset.get('opacity', alarm_style['opacity'])
        self.sound_enabled = preset.get('sound_enabled', alarm_style.get('sound_enabled', True))

        self.init_ui()
        self.play_alarm()

    def init_ui(self):
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        self.container = QWidget()
        self.container.setObjectName('alarm_container')
        container_layout = QVBoxLayout()
        container_layout.setContentsMargins(10, 8, 10, 8)
        weight = QFont.Weight.Bold if self.font_bold else QFont.Weight.Normal
        self.message_label = AutoFitLabel(self.preset['message'], self.font_family, weight)
        self.message_label.setAlignment(Qt.AlignCenter)
        self.message_label.setWordWrap(True)
        self.message_label.setObjectName('message_label')
        container_layout.addWidget(self.message_label)
        self.container.setLayout(container_layout)
        main_layout.addWidget(self.container)
        self.size_grip = TriangleSizeGrip(self)
        size_grip_layout = QHBoxLayout()
        size_grip_layout.setContentsMargins(0, 0, 2, 2)
        size_grip_layout.addStretch()
        size_grip_layout.addWidget(self.size_grip)
        main_layout.addLayout(size_grip_layout)
        self.setLayout(main_layout)
        self.setMinimumSize(80, 40)
        self.apply_style()
        if 'position' in self.preset:
            self.move(self.preset['position'][0], self.preset['position'][1])
        else:
            self.move(300, 300)
        if 'size' in self.preset:
            self.resize(self.preset['size'][0], self.preset['size'][1])
        else:
            self.resize(400, 150)
        self.adjust_font_size()

    def apply_style(self):
        opacity = int(self.opacity_value * 255)
        border_alpha = min(40, int(self.opacity_value * 45))
        container_style = f"""
            QWidget#alarm_container {{
                background-color: rgba(32, 32, 32, {opacity});
                border: 1px solid rgba(255, 255, 255, {border_alpha});
                border-radius: 12px;
            }}
        """
        self.container.setStyleSheet(container_style)
        self.message_label.setStyleSheet(f"""
            QLabel {{
                color: {self.text_color};
                background-color: transparent;
                border: none;
                padding: 0px;
            }}
        """)

    def adjust_font_size(self):
        """Refit the message to its box (the label also does this itself whenever it is resized)."""
        self.message_label.refit()

    def play_alarm(self):
        if not self.sound_enabled:
            return

        self.stop_sound = False

        def play_loop():
            while not self.stop_sound:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
                for _ in range(20):
                    if self.stop_sound:
                        break
                    threading.Event().wait(0.1)

        self.sound_thread = threading.Thread(target=play_loop, daemon=True)
        self.sound_thread.start()

    def stop_alarm(self):
        self.stop_sound = True

    def close_widget(self):
        self.stop_alarm()
        pos = self.pos()
        self.preset['position'] = [pos.x(), pos.y()]
        size = self.size()
        self.preset['size'] = [size.width(), size.height()]
        self.closed.emit()
        self.close()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = True
            self.offset = event.position().toPoint()
            return

    def mouseDoubleClickEvent(self, event):
        """더블클릭으로 닫기"""
        if event.button() == Qt.LeftButton:
            self.close_widget()
            return

    def keyPressEvent(self, event):
        """Esc 키로 닫기"""
        if event.key() == Qt.Key_Escape:
            self.close_widget()
        else:
            super().keyPressEvent(event)

    def mouseMoveEvent(self, event):
        if self.dragging:
            self.move(self.mapToGlobal(event.position().toPoint() - self.offset))
            return

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = False
            return

    def closeEvent(self, event):
        self.stop_alarm()
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        size = self.size()
        self.preset['size'] = [size.width(), size.height()]


class PresetSelectorDialog(QDialog):
    """Preset selector dialog"""

    def __init__(self, timers, alarms, config, parent=None):
        super().__init__(parent)
        self.timers = timers
        self.alarms = alarms
        self.config = config
        self.selected_timer = None
        self.init_ui()

    def init_ui(self):
        self.setWindowTitle('Select Timer & Alarm')
        self.setMinimumSize(440, 400)
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
        self.setWindowIcon(QApplication.windowIcon())
        apply_win11_window_style(self, use_mica=False)

        layout = QVBoxLayout()
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)

        quick_group = QGroupBox('Quick Timer')
        quick_layout = QHBoxLayout()
        quick_layout.setSpacing(10)
        quick_label = QLabel('Duration:')
        self.quick_minutes = QSpinBox()
        self.quick_minutes.setRange(1, 999)
        self.quick_minutes.setValue(5)
        self.quick_minutes.setSuffix(' min')
        quick_start_btn = QPushButton('Start Quick Timer')
        quick_start_btn.setProperty('accent', True)
        quick_start_btn.clicked.connect(self.start_quick_timer)
        quick_layout.addWidget(quick_label)
        quick_layout.addWidget(self.quick_minutes, 1)
        quick_layout.addWidget(quick_start_btn)
        quick_group.setLayout(quick_layout)

        timer_group = QGroupBox('Timer Presets')
        timer_layout = QVBoxLayout()
        self.timer_list = QListWidget()
        for timer in self.timers:
            duration_str = self.format_duration(timer['duration'])
            self.timer_list.addItem(f"{timer['name']} ({duration_str})")
        self.timer_list.itemDoubleClicked.connect(self.select_timer)
        timer_layout.addWidget(self.timer_list)
        timer_group.setLayout(timer_layout)

        button_layout = QHBoxLayout()
        button_layout.addStretch()
        cancel_btn = QPushButton('Cancel')
        select_btn = QPushButton('Start Preset')
        select_btn.setProperty('accent', True)
        select_btn.clicked.connect(self.select_timer)
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)
        button_layout.addWidget(select_btn)

        layout.addWidget(quick_group)
        layout.addWidget(timer_group)
        layout.addLayout(button_layout)
        self.setLayout(layout)

    def start_quick_timer(self):
        """Quick Timer 시작"""
        minutes = self.quick_minutes.value()
        quick_config = self.config.config.get(
            'quick_timer', {'position': [200, 200], 'size': [320, 165], 'opacity': 0.9}
        )
        self.selected_timer = {
            'name': f'Quick {minutes}분',
            'duration': minutes * 60,
            'position': quick_config.get('position', [200, 200]),
            'size': quick_config.get('size', [320, 165]),
            'opacity': quick_config.get('opacity', 0.9),
        }
        self.accept()

    def format_duration(self, seconds):
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60
        if hours > 0:
            return f'{hours}h {minutes}m {secs}s'
        if minutes > 0:
            return f'{minutes}m {secs}s'
        return f'{secs}s'

    def select_timer(self):
        current_row = self.timer_list.currentRow()
        if current_row >= 0:
            self.selected_timer = self.timers[current_row]
            self.accept()
            return

    def keyPressEvent(self, event):
        """Esc 키로 창 닫기"""
        if event.key() == Qt.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(event)


class TimerEditDialog(QDialog):
    """Timer edit dialog"""

    def __init__(self, timer_data, config, parent=None):
        super().__init__(parent)
        self.timer_data = timer_data
        self.config = config
        self.init_ui()

    def init_ui(self):
        self.setWindowTitle('Edit Timer' if self.timer_data else 'Add Timer')
        self.setMinimumSize(440, 260)
        self.setWindowIcon(QApplication.windowIcon())
        apply_win11_window_style(self, use_mica=False)

        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(14)

        form_layout = QFormLayout()
        form_layout.setSpacing(12)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText('e.g., Focus Session')
        if self.timer_data:
            self.name_edit.setText(self.timer_data['name'])
        form_layout.addRow('Name:', self.name_edit)

        time_layout = QHBoxLayout()
        time_layout.setSpacing(8)
        self.hours_spin = QSpinBox()
        self.hours_spin.setRange(0, 99)
        self.hours_spin.setSuffix(' h')
        self.minutes_spin = QSpinBox()
        self.minutes_spin.setRange(0, 59)
        self.minutes_spin.setSuffix(' m')
        self.seconds_spin = QSpinBox()
        self.seconds_spin.setRange(0, 59)
        self.seconds_spin.setSuffix(' s')
        if self.timer_data:
            total = self.timer_data['duration']
            self.hours_spin.setValue(total // 3600)
            self.minutes_spin.setValue((total % 3600) // 60)
            self.seconds_spin.setValue(total % 60)
        time_layout.addWidget(self.hours_spin)
        time_layout.addWidget(self.minutes_spin)
        time_layout.addWidget(self.seconds_spin)
        form_layout.addRow('Duration:', time_layout)

        timer_style = self.config.config['timer_style']
        self.sound_check = QCheckBox('Enable Sound')
        if self.timer_data:
            self.sound_check.setChecked(
                self.timer_data.get('sound_enabled', timer_style.get('sound_enabled', True))
            )
        else:
            self.sound_check.setChecked(timer_style.get('sound_enabled', True))
        form_layout.addRow('', self.sound_check)

        button_layout = QHBoxLayout()
        button_layout.addStretch()
        cancel_btn = QPushButton('Cancel')
        save_btn = QPushButton('Save')
        save_btn.setProperty('accent', True)
        save_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)
        button_layout.addWidget(save_btn)

        main_layout.addLayout(form_layout)
        main_layout.addStretch()
        main_layout.addLayout(button_layout)
        self.setLayout(main_layout)

    def keyPressEvent(self, event):
        """Esc 키로 창 닫기"""
        if event.key() == Qt.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(event)

    def get_timer_data(self):
        total_seconds = (
            self.hours_spin.value() * 3600 + self.minutes_spin.value() * 60 + self.seconds_spin.value()
        )
        data = {
            'name': self.name_edit.text(),
            'duration': total_seconds,
            'sound_enabled': self.sound_check.isChecked(),
        }
        if self.timer_data:
            if 'position' in self.timer_data:
                data['position'] = self.timer_data['position']
            if 'size' in self.timer_data:
                data['size'] = self.timer_data['size']
        if 'position' not in data:
            data['position'] = [200, 200]
        if 'size' not in data:
            data['size'] = [320, 165]
        return data


class AlarmEditDialog(QDialog):
    """Alarm edit dialog"""

    def __init__(self, alarm_data, config, parent=None):
        super().__init__(parent)
        self.alarm_data = alarm_data
        self.config = config
        self.init_ui()

    def init_ui(self):
        self.setWindowTitle('Edit Alarm' if self.alarm_data else 'Add Alarm')
        self.setMinimumSize(490, 520)
        self.setWindowIcon(QApplication.windowIcon())
        apply_win11_window_style(self, use_mica=False)

        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(14)

        layout = QFormLayout()
        layout.setSpacing(12)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText('e.g., Morning Standup')
        if self.alarm_data:
            self.name_edit.setText(self.alarm_data['name'])
        layout.addRow('Name:', self.name_edit)

        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat('HH:mm')
        if self.alarm_data:
            time_parts = self.alarm_data['time'].split(':')
            self.time_edit.setTime(QTime(int(time_parts[0]), int(time_parts[1])))
        layout.addRow('Time:', self.time_edit)

        self.message_edit = QTextEdit()
        self.message_edit.setMaximumHeight(90)
        self.message_edit.setPlaceholderText('Enter overlay message...')
        if self.alarm_data:
            self.message_edit.setText(self.alarm_data['message'])
        layout.addRow('Message:', self.message_edit)

        options_row = QHBoxLayout()
        self.sound_check = QCheckBox('Enable Sound')
        if self.alarm_data:
            self.sound_check.setChecked(self.alarm_data.get('sound_enabled', True))
        else:
            self.sound_check.setChecked(True)
        self.repeat_check = QCheckBox('Repeat Weekly')
        if self.alarm_data:
            self.repeat_check.setChecked(self.alarm_data['repeat'])
        options_row.addWidget(self.sound_check)
        options_row.addSpacing(16)
        options_row.addWidget(self.repeat_check)
        options_row.addStretch()
        layout.addRow('', options_row)

        days_group = QGroupBox('Repeat Days')
        days_layout = QHBoxLayout()
        self.day_checks = {}
        day_names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
        for day in day_names:
            check = QCheckBox(day)
            if self.alarm_data and day in self.alarm_data['days']:
                check.setChecked(True)
            self.day_checks[day] = check
            days_layout.addWidget(check)
        days_group.setLayout(days_layout)

        style_group = QGroupBox('Custom Style (Optional)')
        style_layout = QFormLayout()
        style_layout.setSpacing(12)
        self.use_custom_style = QCheckBox('Override Default Alarm Style')
        alarm_style = self.config.config['alarm_style']
        if self.alarm_data:
            has_custom = any(
                key in self.alarm_data for key in ('font_family', 'bold', 'text_color', 'opacity')
            )
            self.use_custom_style.setChecked(has_custom)
        else:
            self.use_custom_style.setChecked(False)
        style_layout.addRow(self.use_custom_style)

        self.style_font_combo = QFontComboBox()
        if self.alarm_data and 'font_family' in self.alarm_data:
            self.style_font_combo.setCurrentFont(QFont(self.alarm_data['font_family']))
        else:
            self.style_font_combo.setCurrentFont(QFont(alarm_style['font_family']))
        style_layout.addRow('Font:', self.style_font_combo)

        self.style_bold_check = QCheckBox('Bold Text')
        if self.alarm_data and 'bold' in self.alarm_data:
            self.style_bold_check.setChecked(self.alarm_data['bold'])
        else:
            self.style_bold_check.setChecked(alarm_style.get('bold', False))
        style_layout.addRow('', self.style_bold_check)

        style_color_layout = QHBoxLayout()
        self.style_color_label = QLabel()
        if self.alarm_data and 'text_color' in self.alarm_data:
            color = self.alarm_data['text_color']
        else:
            color = alarm_style['color']
        self.style_color_label.setStyleSheet(
            f'background-color: {color}; border: 1px solid #BDBDBD; border-radius: 6px;'
        )
        self.style_color_label.setFixedSize(46, 30)
        style_color_btn = QPushButton('Select Color')
        style_color_btn.clicked.connect(self.select_style_color)
        style_color_layout.addWidget(self.style_color_label)
        style_color_layout.addWidget(style_color_btn)
        style_color_layout.addStretch()
        style_layout.addRow('Text Color:', style_color_layout)

        self.style_opacity_slider = QSlider(Qt.Horizontal)
        self.style_opacity_slider.setRange(0, 100)
        if self.alarm_data and 'opacity' in self.alarm_data:
            opacity_val = int(self.alarm_data['opacity'] * 100)
        else:
            opacity_val = int(alarm_style['opacity'] * 100)
        self.style_opacity_slider.setValue(opacity_val)
        self.style_opacity_label = QLabel(f'{opacity_val}%')
        self.style_opacity_label.setFixedWidth(44)
        self.style_opacity_slider.valueChanged.connect(lambda v: self.style_opacity_label.setText(f'{v}%'))
        style_opacity_layout = QHBoxLayout()
        style_opacity_layout.addWidget(self.style_opacity_slider)
        style_opacity_layout.addWidget(self.style_opacity_label)
        style_layout.addRow('Opacity:', style_opacity_layout)

        def toggle_custom_style(checked):
            self.style_font_combo.setEnabled(checked)
            self.style_bold_check.setEnabled(checked)
            style_color_btn.setEnabled(checked)
            self.style_opacity_slider.setEnabled(checked)

        self.use_custom_style.stateChanged.connect(toggle_custom_style)
        toggle_custom_style(self.use_custom_style.isChecked())
        style_group.setLayout(style_layout)

        button_layout = QHBoxLayout()
        button_layout.addStretch()
        cancel_btn = QPushButton('Cancel')
        save_btn = QPushButton('Save')
        save_btn.setProperty('accent', True)
        save_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)
        button_layout.addWidget(save_btn)

        main_layout.addLayout(layout)
        main_layout.addWidget(days_group)
        main_layout.addWidget(style_group)
        main_layout.addLayout(button_layout)
        self.setLayout(main_layout)

    def keyPressEvent(self, event):
        """Esc 키로 창 닫기"""
        if event.key() == Qt.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(event)

    def select_style_color(self):
        """Select alarm text color"""
        color = QColorDialog.getColor()
        if color.isValid():
            self.style_color_label.setStyleSheet(
                f'background-color: {color.name()}; border: 1px solid #BDBDBD; border-radius: 6px;'
            )
            return

    def get_alarm_data(self):
        time = self.time_edit.time()
        time_str = f'{time.hour():02d}:{time.minute():02d}'

        selected_days = [day for day, check in self.day_checks.items() if check.isChecked()]

        data = {
            'name': self.name_edit.text(),
            'time': time_str,
            'message': self.message_edit.toPlainText(),
            'sound_enabled': self.sound_check.isChecked(),
            'repeat': self.repeat_check.isChecked(),
            'days': selected_days,
            'enabled': True,
        }

        if self.use_custom_style.isChecked():
            data['font_family'] = self.style_font_combo.currentFont().family()
            data['bold'] = self.style_bold_check.isChecked()
            data['text_color'] = self.style_color_label.styleSheet().split(':')[1].split(';')[0].strip()
            data['opacity'] = self.style_opacity_slider.value() / 100.0

        if self.alarm_data:
            if 'position' in self.alarm_data:
                data['position'] = self.alarm_data['position']
            if 'size' in self.alarm_data:
                data['size'] = self.alarm_data['size']

        if 'position' not in data:
            data['position'] = [300, 300]
        if 'size' not in data:
            data['size'] = [400, 150]

        return data


class SettingsDialog(QDialog):
    """Settings dialog with live preview"""

    def __init__(self, config, clock_widget, app_parent=None):
        super().__init__(None)
        self.config = config
        self.clock_widget = clock_widget
        self.app_parent = app_parent
        self.init_ui()

    def init_ui(self):
        self.setWindowTitle('Settings')
        self.setMinimumSize(650, 560)
        self.setWindowIcon(QApplication.windowIcon())
        apply_win11_window_style(self, use_mica=False)

        layout = QVBoxLayout()
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)

        tabs = QTabWidget()
        tabs.addTab(self.create_clock_tab(), 'Clock')
        tabs.addTab(self.create_timer_tab(), 'Timer')
        tabs.addTab(self.create_alarm_tab(), 'Alarm')
        tabs.addTab(self.create_backup_tab(), 'Data')

        button_layout = QHBoxLayout()
        button_layout.addStretch()
        cancel_btn = QPushButton('Cancel')
        save_btn = QPushButton('Save')
        save_btn.setProperty('accent', True)
        save_btn.clicked.connect(self.save_settings)
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)
        button_layout.addWidget(save_btn)

        layout.addWidget(tabs)
        layout.addLayout(button_layout)
        self.setLayout(layout)

    def keyPressEvent(self, event):
        """Esc 키로 창 닫기"""
        if event.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def create_clock_tab(self):
        widget = QWidget()
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(18, 18, 18, 18)
        main_layout.setSpacing(16)

        appearance_group = QGroupBox('Appearance')
        layout = QFormLayout()
        layout.setSpacing(14)
        cfg = self.config.config['clock']

        self.font_combo = QFontComboBox()
        self.font_combo.setFontFilters(QFontComboBox.AllFonts)
        current_font = cfg.get('font_family', 'Segoe UI Variable')
        self.font_combo.setCurrentFont(QFont(current_font))
        self.font_combo.currentFontChanged.connect(self.update_preview)
        layout.addRow('Font Family:', self.font_combo)

        color_layout = QHBoxLayout()
        self.color_label = QLabel()
        self.color_label.setStyleSheet(
            f"background-color: {cfg['color']}; border: 1px solid #BDBDBD; border-radius: 6px;"
        )
        self.color_label.setFixedSize(46, 30)
        color_btn = QPushButton('Select Color')
        color_btn.clicked.connect(self.select_color)
        color_layout.addWidget(self.color_label)
        color_layout.addWidget(color_btn)
        color_layout.addStretch()
        layout.addRow('Font Color:', color_layout)

        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(int(cfg['opacity'] * 100))
        self.opacity_label = QLabel(f"{int(cfg['opacity'] * 100)}%")
        self.opacity_label.setFixedWidth(44)
        self.opacity_slider.valueChanged.connect(lambda v: self.opacity_label.setText(f'{v}%'))
        self.opacity_slider.valueChanged.connect(self.update_preview)
        opacity_layout = QHBoxLayout()
        opacity_layout.addWidget(self.opacity_slider)
        opacity_layout.addWidget(self.opacity_label)
        layout.addRow('Background Opacity:', opacity_layout)

        self.time_format_combo = QComboBox()
        self.time_format_combo.addItems(['24-hour', '12-hour'])
        self.time_format_combo.setCurrentIndex(0 if cfg['time_format'] == '24' else 1)
        self.time_format_combo.currentIndexChanged.connect(self.update_preview)
        layout.addRow('Time Format:', self.time_format_combo)

        self.date_format_combo = QComboBox()
        today = datetime.now()
        for key in ('long', 'short', 'numeric'):
            self.date_format_combo.addItem(today.strftime(DATE_FORMATS[key]), key)
        self.date_format_combo.setCurrentIndex(max(0, self.date_format_combo.findData(cfg.get('date_format', 'long'))))
        self.date_format_combo.currentIndexChanged.connect(self.update_preview)
        layout.addRow('Date Format:', self.date_format_combo)

        self.date_scale_slider = QSlider(Qt.Horizontal)
        self.date_scale_slider.setRange(30, 100)
        self.date_scale_slider.setValue(int(round(cfg.get('date_scale', DEFAULT_DATE_SCALE) * 100)))
        self.date_scale_label = QLabel(f'{self.date_scale_slider.value()}%')
        self.date_scale_label.setFixedWidth(44)
        self.date_scale_slider.valueChanged.connect(lambda v: self.date_scale_label.setText(f'{v}%'))
        self.date_scale_slider.valueChanged.connect(self.update_date_scale)
        date_scale_layout = QHBoxLayout()
        date_scale_layout.addWidget(self.date_scale_slider)
        date_scale_layout.addWidget(self.date_scale_label)
        layout.addRow('Date Size (vs. time):', date_scale_layout)
        appearance_group.setLayout(layout)

        behavior_group = QGroupBox('Behavior')
        behavior_layout = QVBoxLayout()
        behavior_layout.setSpacing(12)
        self.resizable_check = QCheckBox('Enable Resizing Handle')
        self.resizable_check.setChecked(cfg.get('resizable', True))
        self.resizable_check.stateChanged.connect(self.update_preview)
        behavior_layout.addWidget(self.resizable_check)

        self.click_through_check = QCheckBox('Enable Click-Through (Ignore Mouse Events)')
        self.click_through_check.setChecked(cfg['click_through'])
        self.click_through_check.stateChanged.connect(self.update_preview)
        behavior_layout.addWidget(self.click_through_check)

        self.auto_start_check = QCheckBox('Start Automatically with Windows')
        self.auto_start_check.setChecked(cfg.get('auto_start', False))
        behavior_layout.addWidget(self.auto_start_check)
        behavior_group.setLayout(behavior_layout)

        main_layout.addWidget(appearance_group)
        main_layout.addWidget(behavior_group)
        main_layout.addStretch()
        widget.setLayout(main_layout)
        return widget

    def create_timer_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        header = QLabel('Saved Timer Presets')
        header.setStyleSheet('font-weight: 600; font-size: 16px;')
        self.timer_list = QListWidget()
        self.update_timer_list()
        self.timer_list.itemDoubleClicked.connect(self.start_timer_from_list)

        button_layout = QHBoxLayout()
        button_layout.setSpacing(8)
        add_btn = QPushButton('Add')
        edit_btn = QPushButton('Edit')
        delete_btn = QPushButton('Delete')
        start_btn = QPushButton('Start Timer')
        start_btn.setProperty('accent', True)
        add_btn.clicked.connect(self.add_timer)
        edit_btn.clicked.connect(self.edit_timer)
        delete_btn.clicked.connect(self.delete_timer)
        start_btn.clicked.connect(self.start_timer_from_list)
        button_layout.addWidget(add_btn)
        button_layout.addWidget(edit_btn)
        button_layout.addWidget(delete_btn)
        button_layout.addStretch()
        button_layout.addWidget(start_btn)

        layout.addWidget(header)
        layout.addWidget(self.timer_list)
        layout.addLayout(button_layout)
        widget.setLayout(layout)
        return widget

    def create_alarm_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        header = QLabel('Saved Alarm Presets')
        header.setStyleSheet('font-weight: 600; font-size: 16px;')
        self.alarm_list = QListWidget()
        self.update_alarm_list()
        self.alarm_list.itemDoubleClicked.connect(self.test_alarm_from_list)

        button_layout = QHBoxLayout()
        button_layout.setSpacing(8)
        add_btn = QPushButton('Add')
        edit_btn = QPushButton('Edit')
        delete_btn = QPushButton('Delete')
        test_btn = QPushButton('Test Alarm')
        test_btn.setProperty('accent', True)
        add_btn.clicked.connect(self.add_alarm)
        edit_btn.clicked.connect(self.edit_alarm)
        delete_btn.clicked.connect(self.delete_alarm)
        test_btn.clicked.connect(self.test_alarm_from_list)
        button_layout.addWidget(add_btn)
        button_layout.addWidget(edit_btn)
        button_layout.addWidget(delete_btn)
        button_layout.addStretch()
        button_layout.addWidget(test_btn)

        layout.addWidget(header)
        layout.addWidget(self.alarm_list)
        layout.addLayout(button_layout)
        widget.setLayout(layout)
        return widget

    def create_backup_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(16)

        backup_group = QGroupBox('Backup & Restore')
        backup_layout = QVBoxLayout()
        backup_layout.setSpacing(10)
        backup_desc = QLabel('Export your configuration to a JSON file or restore from a previous backup.')
        backup_desc.setStyleSheet('color: #5C5C5C;')
        btn_row1 = QHBoxLayout()
        export_btn = QPushButton('Export Settings')
        import_btn = QPushButton('Import Settings')
        export_btn.clicked.connect(self.export_config)
        import_btn.clicked.connect(self.import_config)
        btn_row1.addWidget(export_btn)
        btn_row1.addWidget(import_btn)
        btn_row1.addStretch()
        backup_layout.addWidget(backup_desc)
        backup_layout.addLayout(btn_row1)
        backup_group.setLayout(backup_layout)

        reset_group = QGroupBox('Reset & Maintenance')
        reset_layout = QVBoxLayout()
        reset_layout.setSpacing(10)
        reset_desc = QLabel('Reset overlay window coordinates or clear saved presets.')
        reset_desc.setStyleSheet('color: #5C5C5C;')
        btn_row2 = QHBoxLayout()
        reset_clock_btn = QPushButton('Reset Clock Position & Size')
        clear_presets_btn = QPushButton('Clear All Timers & Alarms')
        clear_presets_btn.setStyleSheet(
            'QPushButton { color: #C42B1C; border-color: #E5B2AD; }'
            'QPushButton:hover { background-color: #FDE7E9; }'
        )
        reset_clock_btn.clicked.connect(self.reset_clock_widget)
        clear_presets_btn.clicked.connect(self.clear_all_presets)
        btn_row2.addWidget(reset_clock_btn)
        btn_row2.addWidget(clear_presets_btn)
        btn_row2.addStretch()
        reset_layout.addWidget(reset_desc)
        reset_layout.addLayout(btn_row2)
        reset_group.setLayout(reset_layout)

        layout.addWidget(backup_group)
        layout.addWidget(reset_group)
        layout.addStretch()
        widget.setLayout(layout)
        return widget

    def select_color(self):
        color = QColorDialog.getColor()
        if color.isValid():
            self.color_label.setStyleSheet(
                f'background-color: {color.name()}; border: 1px solid #BDBDBD; border-radius: 6px;'
            )
            self.update_preview()
            return

    def update_date_scale(self):
        """Live preview of the date size (a light refit, no hide/show flicker like a full style refresh)."""
        if self.clock_widget:
            self.config.config['clock']['date_scale'] = self.date_scale_slider.value() / 100.0
            self.clock_widget.adjust_font_size()

    def update_preview(self):
        """Update clock widget in real-time as settings change"""
        if self.clock_widget:
            cfg = self.config.config['clock']
            cfg['font_family'] = self.font_combo.currentFont().family()
            cfg['color'] = self.color_label.styleSheet().split(':')[1].split(';')[0].strip()
            cfg['opacity'] = self.opacity_slider.value() / 100.0
            cfg['resizable'] = self.resizable_check.isChecked()
            cfg['click_through'] = self.click_through_check.isChecked()
            cfg['time_format'] = '24' if self.time_format_combo.currentIndex() == 0 else '12'
            cfg['date_scale'] = self.date_scale_slider.value() / 100.0
            cfg['date_format'] = self.date_format_combo.currentData()
            self.clock_widget.apply_style()
            self.clock_widget.update_time()
            return

    def update_timer_list(self):
        self.timer_list.clear()
        for timer in self.config.config['timers']:
            duration = self.format_duration(timer['duration'])
            self.timer_list.addItem(f"{timer['name']}  ·  {duration}")

    def update_alarm_list(self):
        self.alarm_list.clear()
        for alarm in self.config.config['alarms']:
            days_str = ', '.join(alarm['days']) if alarm['repeat'] else 'One-time'
            sound_str = '🔊' if alarm.get('sound_enabled', True) else '🔇'
            off_str = '' if alarm.get('enabled', True) else ' [Off]'
            self.alarm_list.addItem(f"{sound_str}  {alarm['name']}  ·  {alarm['time']} ({days_str}){off_str}")

    def format_duration(self, seconds):
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60
        parts = []
        if hours > 0:
            parts.append(f'{hours}h')
        if minutes > 0:
            parts.append(f'{minutes}m')
        if secs > 0 or not parts:
            parts.append(f'{secs}s')
        return ' '.join(parts)

    def add_timer(self):
        dialog = TimerEditDialog(None, self.config, self)
        if dialog.exec():
            self.config.config['timers'].append(dialog.get_timer_data())
            self.update_timer_list()
            return

    def edit_timer(self):
        current_row = self.timer_list.currentRow()
        if current_row >= 0:
            timer = self.config.config['timers'][current_row]
            dialog = TimerEditDialog(timer, self.config, self)
            if dialog.exec():
                self.config.config['timers'][current_row] = dialog.get_timer_data()
                self.update_timer_list()
                return
            return

    def delete_timer(self):
        current_row = self.timer_list.currentRow()
        if current_row >= 0:
            del self.config.config['timers'][current_row]
            self.update_timer_list()
            return

    def start_timer_from_list(self):
        """타이머 목록에서 선택한 타이머 즉시 실행"""
        current_row = self.timer_list.currentRow()
        if current_row >= 0:
            timer_preset = self.config.config['timers'][current_row]
            if self.app_parent:
                if hasattr(self.app_parent, 'start_timer'):
                    self.app_parent.start_timer(timer_preset)
                    return
                return
            return

    def add_alarm(self):
        dialog = AlarmEditDialog(None, self.config, self)
        if dialog.exec():
            self.config.config['alarms'].append(dialog.get_alarm_data())
            self.update_alarm_list()
            return

    def edit_alarm(self):
        current_row = self.alarm_list.currentRow()
        if current_row >= 0:
            alarm = self.config.config['alarms'][current_row]
            dialog = AlarmEditDialog(alarm, self.config, self)
            if dialog.exec():
                self.config.config['alarms'][current_row] = dialog.get_alarm_data()
                self.update_alarm_list()
                return
            return

    def delete_alarm(self):
        current_row = self.alarm_list.currentRow()
        if current_row >= 0:
            del self.config.config['alarms'][current_row]
            self.update_alarm_list()
            return

    def test_alarm_from_list(self):
        """알람 목록에서 선택한 알람 즉시 실행 (테스트)"""
        current_row = self.alarm_list.currentRow()
        if current_row >= 0:
            alarm_preset = self.config.config['alarms'][current_row]
            if self.app_parent:
                if hasattr(self.app_parent, 'show_alarm'):
                    self.app_parent.show_alarm(alarm_preset)
                    return
                return
            return

    def export_config(self):
        filepath, _ = QFileDialog.getSaveFileName(self, 'Export Settings', '', 'JSON Files (*.json)')
        if filepath:
            self.config.export_config(filepath)
            QMessageBox.information(self, 'Success', 'Settings exported successfully.')
            return

    def import_config(self):
        filepath, _ = QFileDialog.getOpenFileName(self, 'Import Settings', '', 'JSON Files (*.json)')
        if filepath:
            self.config.import_config(filepath)
            QMessageBox.information(
                self, 'Success', 'Settings imported successfully.\nPlease restart the application.'
            )
            return

    def reset_clock_widget(self):
        """Reset clock widget position and size to default."""
        reply = QMessageBox.question(
            self,
            'Confirm Reset',
            "Are you sure you want to reset the Clock Widget's position and size to default?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.config.config['clock']['position'] = self.config.default_config['clock']['position']
            self.config.config['clock']['size'] = self.config.default_config['clock']['size']
            self.config.save_config()
            if self.clock_widget:
                self.clock_widget.restore_position()
                self.clock_widget.restore_size()
            QMessageBox.information(self, 'Reset Complete', 'Clock Widget position and size have been reset.')
            return

    def clear_all_presets(self):
        """Delete all timer and alarm presets."""
        reply = QMessageBox.warning(
            self,
            'Confirm Deletion',
            'Are you sure you want to delete ALL Timer and Alarm presets? This cannot be undone.',
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.config.config['timers'] = []
            self.config.config['alarms'] = []
            self.config.save_config()
            self.update_timer_list()
            self.update_alarm_list()
            QMessageBox.information(
                self, 'Deletion Complete', 'All Timer and Alarm presets have been cleared.'
            )
            return

    def save_settings(self):
        cfg = self.config.config['clock']
        cfg['font_family'] = self.font_combo.currentFont().family()
        cfg['color'] = self.color_label.styleSheet().split(':')[1].split(';')[0].strip()
        cfg['opacity'] = self.opacity_slider.value() / 100.0
        cfg['resizable'] = self.resizable_check.isChecked()
        cfg['click_through'] = self.click_through_check.isChecked()
        cfg['time_format'] = '24' if self.time_format_combo.currentIndex() == 0 else '12'
        cfg['date_scale'] = self.date_scale_slider.value() / 100.0
        cfg['date_format'] = self.date_format_combo.currentData()
        cfg['auto_start'] = self.auto_start_check.isChecked()
        self.set_auto_start(cfg['auto_start'])
        self.config.save_config()
        if self.clock_widget:
            self.clock_widget.apply_style()
            self.clock_widget.update_time()
        self.close()

    def set_auto_start(self, enable):
        """Set or remove the auto-start registry entry"""
        ok, err = write_auto_start(enable)
        if not ok:
            QMessageBox.warning(
                None,
                'Auto-start Error',
                f'시작 프로그램 설정 실패:\n{err}\n\n관리자 권한이 필요할 수 있습니다.',
            )
        elif enable and is_temp_location():
            QMessageBox.warning(
                None,
                'Auto-start Warning',
                '임시 폴더(zip 파일 안 등)에서 실행 중이라 다음 로그인 때 시작되지 않을 수 있습니다.\n'
                '프로그램을 고정된 폴더로 옮겨 다시 실행한 뒤, 설정을 다시 저장하세요.',
            )


class ClockOverlayApp(QApplication):
    """Main application class"""

    def __init__(self, argv):
        self.single_instance_key = 'ClockOverlayApp_SingleInstance'

        from PySide6.QtCore import QSharedMemory

        self.shared_memory = QSharedMemory(self.single_instance_key)

        if not self.shared_memory.create(1):
            print('Clock Overlay App is already running!')
            log.info('Another instance is already running - exiting (argv=%s)', argv)
            sys.exit(0)

        super().__init__(argv)
        self.autostarted = AUTOSTART_ARG in argv
        self.setQuitOnLastWindowClosed(False)
        self.setStyle('Fusion')
        self.setStyleSheet(WIN11_LIGHT_QSS)

        # Resolve and apply the application icon globally so tray, taskbar, and all dialogs match
        self.app_icon = self.load_app_icon()
        self.setWindowIcon(self.app_icon)

        self.config = Config()
        refresh_auto_start(self.config.config['clock'].get('auto_start', False))
        self.clock_widget = None
        self.timer_widgets = []
        self.alarm_widgets = []
        self.settings_dialog = None

        self.click_timer = QTimer()
        self.click_timer.setSingleShot(True)
        self.click_timer.timeout.connect(self.handle_single_click)

        self.init_tray_icon()
        self.show_clock()
        self.log_startup_state()

        self.alarm_timer = QTimer()
        self.alarm_timer.timeout.connect(self.check_alarms)
        self.alarm_timer.start(30000)

        self.tooltip_timer = QTimer()
        self.tooltip_timer.timeout.connect(self.update_tray_tooltip)
        self.tooltip_timer.start(1000)

    def load_app_icon(self):
        icon_path = self.get_icon_path()
        if icon_path and os.path.exists(icon_path):
            return QIcon(icon_path)
        return self.style().standardIcon(QStyle.SP_TitleBarMenuButton)

    def init_tray_icon(self):
        self.tray_icon = QSystemTrayIcon(self)
        self.tray_icon.setIcon(self.app_icon)
        self.tray_icon.setToolTip('Clock Overlay App')
        self.tray_menu = QMenu()
        self.tray_menu.setStyleSheet(
            """
            QMenu {
                background-color: #FFFFFF;
                color: #1A1A1A;
                border: 1px solid #E0E0E0;
                border-radius: 8px;
                padding: 4px;
                font-family: "Segoe UI Variable", "Segoe UI", sans-serif;
                font-size: 14px;
            }
            QMenu::item {
                padding: 7px 26px 7px 14px;
                border-radius: 5px;
                margin: 1px 2px;
            }
            QMenu::item:selected {
                background-color: #F2F2F2;
            }
            QMenu::separator {
                height: 1px;
                background: #E8E8E8;
                margin: 4px 8px;
            }
            """
        )
        settings_action = QAction('Settings', self)
        settings_action.triggered.connect(self.show_settings)
        self.tray_menu.addAction(settings_action)
        timer_alarm_action = QAction('Timer', self)
        timer_alarm_action.triggered.connect(self.show_preset_selector)
        self.tray_menu.addAction(timer_alarm_action)
        self.tray_menu.addSeparator()
        quit_action = QAction('Exit', self)
        quit_action.triggered.connect(self.quit_app)
        self.tray_menu.addAction(quit_action)
        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.activated.connect(self.tray_icon_activated)
        self.show_tray_icon()

    def show_tray_icon(self):
        """Show the tray icon; right after login, re-register it a few times.

        An auto-started program can launch while Explorer is still building the taskbar, and a
        tray icon added that early is silently lost: the app runs but has no icon.
        """
        self.tray_icon.show()
        log.info(
            'Tray icon shown (system tray available: %s, taskbar ready: %s, autostarted: %s)',
            QSystemTrayIcon.isSystemTrayAvailable(),
            taskbar_ready(),
            self.autostarted,
        )
        if self.autostarted or not taskbar_ready():
            for delay_ms in (3000, 10000, 30000, 60000):
                QTimer.singleShot(delay_ms, self.reregister_tray_icon)

    def reregister_tray_icon(self):
        if self.tray_menu.isVisible():
            return
        if not taskbar_ready():
            log.info('Tray icon not re-registered: taskbar not ready yet')
            return
        self.tray_icon.hide()
        self.tray_icon.show()
        log.info('Tray icon re-registered')

    def log_startup_state(self):
        """Record how this process was started (the log is the only trace of an auto-start)."""
        log.info('build: %s', APP_BUILD)
        try:
            try:
                cwd = os.getcwd()
            except OSError:
                cwd = '?'
            log.info(
                'frozen=%s exe=%s argv=%s cwd=%s pid=%s',
                getattr(sys, 'frozen', False),
                sys.executable,
                sys.argv,
                cwd,
                os.getpid(),
            )
            log.info(
                'config=%s auto_start=%s',
                self.config.config_file,
                self.config.config['clock'].get('auto_start', False),
            )
            log.info('Run key %s = %r', AUTOSTART_VALUE_NAME, read_auto_start())
        except Exception:
            log.exception('Could not log startup state')

    def get_icon_path(self):
        """아이콘 파일 경로 가져오기"""
        if getattr(sys, 'frozen', False):
            base_path = sys._MEIPASS
        else:
            base_path = os.path.dirname(os.path.abspath(__file__))
        icon_path = os.path.join(base_path, 'clock.ico')
        if not os.path.exists(icon_path):
            print(f'Icon not found at: {icon_path}')
            log.warning('Icon not found at: %s', icon_path)
            print(f'Base path: {base_path}')
            if getattr(sys, 'frozen', False):
                print(f'Files in _MEIPASS: {os.listdir(base_path)}')
        return icon_path

    def tray_icon_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.click_timer.stop()
            self.show_preset_selector()
            return
        if reason == QSystemTrayIcon.Trigger:
            self.click_timer.start(200)
            return

    def handle_single_click(self):
        """싱글클릭 처리 (더블클릭이 아닐 때만)"""
        self.show_settings()

    def show_clock(self):
        if not self.clock_widget:
            self.clock_widget = ClockWidget(self.config)
        self.clock_widget.show()

    def show_settings(self):
        if hasattr(self, 'settings_dialog') and self.settings_dialog is not None:
            self.settings_dialog.raise_()
            self.settings_dialog.activateWindow()
            return
        self.settings_dialog = SettingsDialog(self.config, self.clock_widget, self)
        self.settings_dialog.finished.connect(self.on_settings_closed)
        self.settings_dialog.show()

    def on_settings_closed(self):
        """설정 창이 닫힐 때 호출"""
        self.settings_dialog = None

    def show_preset_selector(self):
        timers = self.config.config['timers']
        alarms = self.config.config['alarms']
        dialog = PresetSelectorDialog(timers, alarms, self.config)
        if dialog.exec():
            if dialog.selected_timer:
                self.start_timer(dialog.selected_timer)
                return
            return

    def start_timer(self, preset):
        timer_widget = TimerWidget(preset, self.config)
        timer_widget.closed.connect(lambda: self.remove_timer_widget(timer_widget))
        self.timer_widgets.append(timer_widget)
        timer_widget.show()

    def remove_timer_widget(self, widget):
        if widget in self.timer_widgets:
            self.timer_widgets.remove(widget)
        if widget.preset['name'].startswith('Quick '):
            self.config.config['quick_timer'] = {
                'position': widget.preset['position'],
                'size': widget.preset['size'],
                'opacity': widget.preset.get('opacity', 0.9),
            }
            self.config.save_config()
            return
        for i, timer in enumerate(self.config.config['timers']):
            if timer['name'] == widget.preset['name']:
                self.config.config['timers'][i]['position'] = widget.preset['position']
                if 'size' in widget.preset:
                    self.config.config['timers'][i]['size'] = widget.preset['size']
                self.config.save_config()
                break

    def check_alarms(self):
        now = datetime.now()
        current_time = now.strftime('%H:%M')
        current_day = now.strftime('%a')
        day_map = {
            'Mon': 'Mon',
            'Tue': 'Tue',
            'Wed': 'Wed',
            'Thu': 'Thu',
            'Fri': 'Fri',
            'Sat': 'Sat',
            'Sun': 'Sun',
        }
        current_day = day_map.get(current_day, current_day)
        for alarm in self.config.config['alarms']:
            if not alarm.get('enabled', True):
                continue
            if not alarm['time'] == current_time:
                continue
            last_triggered = alarm.get('last_triggered', '')
            if last_triggered == now.strftime('%Y-%m-%d'):
                continue
            if alarm['repeat'] and current_day not in alarm['days']:
                continue
            self.show_alarm(alarm)
            alarm['last_triggered'] = now.strftime('%Y-%m-%d')
            if not alarm['repeat']:
                alarm['enabled'] = False
            self.config.save_config()

    def show_alarm(self, preset):
        alarm_widget = AlarmWidget(preset, self.config)
        alarm_widget.closed.connect(lambda: self.remove_alarm_widget(alarm_widget))
        self.alarm_widgets.append(alarm_widget)
        alarm_widget.show()

    def remove_alarm_widget(self, widget):
        if widget in self.alarm_widgets:
            self.alarm_widgets.remove(widget)
        for i, alarm in enumerate(self.config.config['alarms']):
            if alarm['name'] == widget.preset['name']:
                self.config.config['alarms'][i]['position'] = widget.preset['position']
                if 'size' in widget.preset:
                    self.config.config['alarms'][i]['size'] = widget.preset['size']
                self.config.save_config()
                break

    def update_tray_tooltip(self):
        """트레이 아이콘 툴팁 업데이트 (타이머 상태 표시)"""
        base_text = 'Clock Overlay App'
        if self.timer_widgets:
            timer_info = []
            for timer_widget in self.timer_widgets:
                if not timer_widget.is_running:
                    continue
                if timer_widget.is_paused:
                    continue
                name = timer_widget.preset['name']
                time_str = timer_widget.format_time(timer_widget.remaining_seconds)
                timer_info.append(f'{name}: {time_str}')
            if timer_info:
                tooltip = base_text + '\n' + '\n'.join(timer_info)
                self.tray_icon.setToolTip(tooltip)
                return
        self.tray_icon.setToolTip(base_text)

    def quit_app(self):
        if self.clock_widget:
            self.clock_widget.close()
        for widget in self.timer_widgets:
            widget.close()
        for widget in self.alarm_widgets:
            widget.close()
        if self.settings_dialog:
            self.settings_dialog.close()
        if hasattr(self, 'shared_memory'):
            self.shared_memory.detach()
        self.quit()


def main():
    setup_logging()
    sys.excepthook = _log_uncaught
    try:
        app = ClockOverlayApp(sys.argv)
        code = app.exec()
        log.info('Event loop ended (exit code %s)', code)
        sys.exit(code)
    except KeyboardInterrupt:
        print('\nProgram interrupted by user (Ctrl+C)')
        sys.exit(0)
    except Exception as e:
        log.exception('Unexpected error')
        print(f'Unexpected error: {e}')
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
