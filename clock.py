"""Clock Overlay App

A transparent, always-on-top desktop overlay built with PySide6: a clock, countdown
timers and alarms, controlled from a system-tray icon.

Settings live in ``clock_overlay_config.json`` next to the executable (or next to this
script when it is run from source).
"""

import sys
import json
import os
import winreg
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
)
from PySide6.QtCore import Qt, QTimer, QTime, Signal, QSize, QPoint
from PySide6.QtGui import QFont, QColor, QIcon, QPalette, QAction, QFontDatabase, QPainter, QPen
import winsound
import threading


class TriangleSizeGrip(QSizeGrip):
    """Custom size grip with triangle shape"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(16, 16)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(150, 150, 150, 200), 2)
        painter.setPen(pen)
        painter.setBrush(QColor(100, 100, 100, 150))
        points = [QPoint(16, 16), QPoint(16, 4), QPoint(4, 16)]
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
        container_layout = QVBoxLayout()
        container_layout.setContentsMargins(10, 10, 10, 10)
        message = QLabel(f'✅ {self.timer_name} 완료!')
        message.setAlignment(Qt.AlignCenter)
        message.setFont(QFont('Arial', 24, QFont.Bold))
        message.setStyleSheet('color: white;')
        close_btn = QPushButton('닫기 (타이머도 닫힘)')
        close_btn.clicked.connect(self.close_both)
        close_btn.setStyleSheet(
            '\n            QPushButton {\n                background-color: rgba(70, 130, 180, 200);\n                color: white;\n                border: none;\n                padding: 10px;\n                border-radius: 5px;\n                font-size: 14px;\n            }\n            QPushButton:hover {\n                background-color: rgba(90, 150, 200, 200);\n            }\n        '
        )
        container_layout.addWidget(message)
        container_layout.addWidget(close_btn)
        self.container.setLayout(container_layout)
        self.container.setStyleSheet('background-color: rgba(0, 0, 0, 230); border-radius: 10px;')
        layout.addWidget(self.container)
        self.setLayout(layout)
        completion_config = self.config.config.get(
            'timer_completion_message', {'position': [400, 300], 'size': [300, 120]}
        )
        position = completion_config.get('position', [400, 300])
        size = completion_config.get('size', [300, 120])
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


class Config:
    """Configuration management class"""

    def __init__(self):
        self.config_file = os.path.join(get_app_dir(), CONFIG_FILENAME)
        self._save_error_shown = False
        self.default_config = {
            'clock': {
                'font_family': 'Arial',
                'font_size': 36,
                'color': '#FFFFFF',
                'opacity': 0.9,
                'position': [100, 100],
                'size': [250, 120],
                'click_through': False,
                'resizable': True,
                'time_format': '24',
                'auto_start': False,
            },
            'quick_timer': {'position': [200, 200], 'size': [300, 150], 'opacity': 0.9},
            'timer_completion_message': {'position': [400, 300], 'size': [300, 120]},
            'timer_style': {
                'font_family': 'Arial',
                'font_size': 32,
                'color': '#FFFFFF',
                'opacity': 0.9,
                'sound_enabled': True,
                'show_completion_message': True,
            },
            'alarm_style': {
                'font_family': 'Arial',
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
            except:
                return self.default_config.copy()
        return self.default_config.copy()

    def save_config(self):
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, indent=2, ensure_ascii=False)
        except OSError as e:
            # Don't fail silently: a windowed .exe has no console to show the traceback.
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
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(0)
        self.date_label = QLabel()
        self.date_label.setAlignment(Qt.AlignCenter)
        self.time_label = QLabel()
        self.time_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.date_label)
        layout.addWidget(self.time_label)
        container.setLayout(layout)
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(container)
        self.size_grip = TriangleSizeGrip(self)
        size_grip_layout = QHBoxLayout()
        size_grip_layout.setContentsMargins(0, 0, 0, 0)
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
        self.setStyleSheet(f'''
            QWidget {{
                background-color: rgba(0, 0, 0, {opacity});
                border-radius: 10px;
            }}
            QLabel {{
                color: {color};
                background-color: transparent;
                padding: 0px;
            }}
        ''')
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

    def adjust_font_size(self):
        """위젯 크기에 맞춰 폰트 크기 자동 조절"""
        cfg = self.config.config['clock']
        font_family = cfg['font_family']
        available_width = self.width() - 4
        available_height = self.height() - 20
        if available_width <= 0 or available_height <= 0:
            return
        date_height = available_height * 0.35
        time_height = available_height * 0.65
        min_size = 12
        max_size = 100
        best_date_size = min_size
        for font_size in range(max_size, min_size - 1, -1):
            test_font = QFont(font_family, font_size)
            self.date_label.setFont(test_font)
            size_hint = self.date_label.sizeHint()
            if size_hint.width() <= available_width and size_hint.height() <= date_height:
                best_date_size = font_size
                break
        best_time_size = min_size
        for font_size in range(max_size * 2, min_size - 1, -2):
            test_font = QFont(font_family, font_size)
            self.time_label.setFont(test_font)
            size_hint = self.time_label.sizeHint()
            if size_hint.width() <= available_width and size_hint.height() <= time_height:
                best_time_size = font_size
                break
        self.date_label.setFont(QFont(font_family, best_date_size))
        self.time_label.setFont(QFont(font_family, best_time_size))

    def update_time(self):
        now = datetime.now()
        date_str = now.strftime('%B %d, %Y')
        cfg = self.config.config['clock']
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
        size = self.config.config['clock'].get('size', [250, 120])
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
        self.adjust_font_size()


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
        container_layout = QVBoxLayout()
        container_layout.setContentsMargins(10, 10, 10, 10)
        self.time_label = QLabel(self.format_time(self.remaining_seconds))
        self.time_label.setAlignment(Qt.AlignCenter)
        button_layout = QHBoxLayout()
        self.start_btn = QPushButton('Start')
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
        opacity_label = QLabel('Opacity:')
        opacity_label.setStyleSheet('color: white; font-size: 10px;')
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
        size_grip_layout.setContentsMargins(0, 0, 0, 0)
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
        self.resize(300, 150)

    def apply_style(self):
        opacity = int(self.opacity_value * 255)
        container_style = f'''
            QWidget {{
                background-color: rgba(0, 0, 0, {opacity});
                border-radius: 10px;
            }}
        '''
        self.container.setStyleSheet(container_style)
        widget_style = '\n            QLabel {\n                color: #FFFFFF;\n                background-color: transparent;\n            }\n            QPushButton {\n                background-color: rgba(70, 130, 180, 200);\n                color: white;\n                border: none;\n                padding: 5px 10px;\n                border-radius: 3px;\n                font-size: 11px;\n            }\n            QPushButton:hover {\n                background-color: rgba(90, 150, 200, 200);\n            }\n            QPushButton:disabled {\n                background-color: rgba(50, 50, 50, 150);\n                color: gray;\n            }\n            QSlider::groove:horizontal {\n                border: 1px solid #999;\n                height: 6px;\n                background: rgba(50, 50, 50, 150);\n                border-radius: 3px;\n            }\n            QSlider::handle:horizontal {\n                background: rgba(70, 130, 180, 255);\n                border: 1px solid #5c5c5c;\n                width: 14px;\n                margin: -4px 0;\n                border-radius: 7px;\n            }\n        '
        for widget in self.container.findChildren(QWidget):
            if not isinstance(widget, QWidget):
                continue
            widget.setStyleSheet(widget_style)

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

        available_height = size.height() - 70
        auto_font_size = max(20, min(100, int(available_height * 0.5)))

        self.time_label.setFont(QFont('Arial', auto_font_size, QFont.Bold))


class AlarmWidget(QWidget):
    """Alarm widget - Minimalist design"""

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
        container_layout = QVBoxLayout()
        container_layout.setContentsMargins(2, 2, 2, 2)
        self.message_label = QLabel(self.preset['message'])
        self.message_label.setAlignment(Qt.AlignCenter)
        self.message_label.setWordWrap(True)
        self.message_label.setObjectName('message_label')
        container_layout.addWidget(self.message_label)
        self.container.setLayout(container_layout)
        main_layout.addWidget(self.container)
        self.size_grip = TriangleSizeGrip(self)
        size_grip_layout = QHBoxLayout()
        size_grip_layout.setContentsMargins(0, 0, 0, 0)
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
        container_style = f'''
            QWidget {{
                background-color: rgba(0, 0, 0, {opacity});
                border-radius: 10px;
            }}
        '''
        self.container.setStyleSheet(container_style)
        self.message_label.setStyleSheet(f'''
            QLabel {{
                color: {self.text_color};
                background-color: transparent;
                padding: 0px;
            }}
        ''')

    def adjust_font_size(self):
        """위젯 크기에 맞춰 폰트 크기 자동 조절 (최소 20px)"""
        available_width = self.container.width() - 4
        available_height = self.container.height() - 4
        if available_width <= 0 or available_height <= 0:
            return
        text = self.preset['message']
        min_font_size = 20
        max_font_size = 200
        best_font_size = min_font_size
        for font_size in range(max_font_size, min_font_size - 1, -2):
            weight = QFont.Bold if self.font_bold else QFont.Normal
            test_font = QFont(self.font_family, font_size, weight)
            self.message_label.setFont(test_font)
            size_hint = self.message_label.sizeHint()
            if size_hint.width() <= available_width and size_hint.height() <= available_height:
                best_font_size = font_size
                break
        weight = QFont.Bold if self.font_bold else QFont.Normal
        final_font = QFont(self.font_family, best_font_size, weight)
        self.message_label.setFont(final_font)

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
        self.adjust_font_size()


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
        self.setMinimumSize(400, 350)
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
        layout = QVBoxLayout()
        quick_group = QGroupBox('Quick Timer')
        quick_layout = QHBoxLayout()
        quick_label = QLabel('Minutes:')
        self.quick_minutes = QSpinBox()
        self.quick_minutes.setRange(1, 999)
        self.quick_minutes.setValue(5)
        self.quick_minutes.setSuffix(' min')
        quick_start_btn = QPushButton('Start Quick Timer')
        quick_start_btn.clicked.connect(self.start_quick_timer)
        quick_start_btn.setStyleSheet(
            '\n            QPushButton {\n                background-color: rgba(70, 130, 180, 255);\n                color: white;\n                padding: 8px 16px;\n                font-weight: bold;\n                border-radius: 4px;\n            }\n            QPushButton:hover {\n                background-color: rgba(90, 150, 200, 255);\n            }\n        '
        )
        quick_layout.addWidget(quick_label)
        quick_layout.addWidget(self.quick_minutes)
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
        select_btn = QPushButton('Select')
        cancel_btn = QPushButton('Cancel')
        select_btn.clicked.connect(self.select_timer)
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(select_btn)
        button_layout.addWidget(cancel_btn)
        layout.addWidget(quick_group)
        layout.addWidget(timer_group)
        layout.addLayout(button_layout)
        self.setLayout(layout)

    def start_quick_timer(self):
        """Quick Timer 시작"""
        minutes = self.quick_minutes.value()
        quick_config = self.config.config.get(
            'quick_timer', {'position': [200, 200], 'size': [300, 150], 'opacity': 0.9}
        )
        self.selected_timer = {
            'name': f'Quick {minutes}분',
            'duration': minutes * 60,
            'position': quick_config.get('position', [200, 200]),
            'size': quick_config.get('size', [300, 150]),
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
    """Timer edit dialog - simplified without preview"""

    def __init__(self, timer_data, config, parent=None):
        super().__init__(parent)
        self.timer_data = timer_data
        self.config = config
        self.init_ui()

    def init_ui(self):
        self.setWindowTitle('Edit Timer' if self.timer_data else 'Add Timer')
        self.setMinimumSize(400, 250)
        layout = QFormLayout()
        self.name_edit = QLineEdit()
        if self.timer_data:
            self.name_edit.setText(self.timer_data['name'])
        layout.addRow('Name:', self.name_edit)
        time_layout = QHBoxLayout()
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
        layout.addRow('Duration:', time_layout)
        timer_style = self.config.config['timer_style']
        self.sound_check = QCheckBox('Enable Sound')
        if self.timer_data:
            self.sound_check.setChecked(
                self.timer_data.get('sound_enabled', timer_style.get('sound_enabled', True))
            )
        else:
            self.sound_check.setChecked(timer_style.get('sound_enabled', True))
        layout.addRow('', self.sound_check)
        button_layout = QHBoxLayout()
        save_btn = QPushButton('Save')
        cancel_btn = QPushButton('Cancel')
        save_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(save_btn)
        button_layout.addWidget(cancel_btn)
        layout.addRow(button_layout)
        self.setLayout(layout)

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
            data['size'] = [300, 180]
        return data


class AlarmEditDialog(QDialog):
    """Alarm edit dialog - simplified without preview"""

    def __init__(self, alarm_data, config, parent=None):
        super().__init__(parent)
        self.alarm_data = alarm_data
        self.config = config
        self.init_ui()

    def init_ui(self):
        self.setWindowTitle('Edit Alarm' if self.alarm_data else 'Add Alarm')
        self.setMinimumSize(400, 400)
        layout = QFormLayout()
        self.name_edit = QLineEdit()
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
        self.message_edit.setMaximumHeight(100)
        if self.alarm_data:
            self.message_edit.setText(self.alarm_data['message'])
        layout.addRow('Message:', self.message_edit)
        self.sound_check = QCheckBox('Enable Sound')
        if self.alarm_data:
            self.sound_check.setChecked(self.alarm_data.get('sound_enabled', True))
        else:
            self.sound_check.setChecked(True)
        layout.addRow('', self.sound_check)
        self.repeat_check = QCheckBox('Repeat')
        if self.alarm_data:
            self.repeat_check.setChecked(self.alarm_data['repeat'])
        layout.addRow('', self.repeat_check)
        days_group = QGroupBox('Select Days')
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
        layout.addRow(days_group)
        style_group = QGroupBox('Custom Style (Optional - leave unchecked to use default)')
        style_layout = QFormLayout()
        self.use_custom_style = QCheckBox('Use Custom Style')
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
        self.style_bold_check = QCheckBox('Bold')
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
        self.style_color_label.setStyleSheet(f'background-color: {color}; border: 1px solid gray;')
        self.style_color_label.setFixedSize(50, 30)
        style_color_btn = QPushButton('Select Color')
        style_color_btn.clicked.connect(self.select_style_color)
        style_color_layout.addWidget(self.style_color_label)
        style_color_layout.addWidget(style_color_btn)
        style_layout.addRow('Text Color:', style_color_layout)
        self.style_opacity_slider = QSlider(Qt.Horizontal)
        self.style_opacity_slider.setRange(10, 100)
        if self.alarm_data and 'opacity' in self.alarm_data:
            opacity_val = int(self.alarm_data['opacity'] * 100)
        else:
            opacity_val = int(alarm_style['opacity'] * 100)
        self.style_opacity_slider.setValue(opacity_val)
        self.style_opacity_label = QLabel(f'{opacity_val}%')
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
        layout.addRow(style_group)
        button_layout = QHBoxLayout()
        save_btn = QPushButton('Save')
        cancel_btn = QPushButton('Cancel')
        save_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(save_btn)
        button_layout.addWidget(cancel_btn)
        layout.addRow(button_layout)
        self.setLayout(layout)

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
            self.style_color_label.setStyleSheet(f'background-color: {color.name()}; border: 1px solid gray;')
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
            # 'last_triggered' is deliberately not carried over: saving an alarm re-arms it.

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
        self.setMinimumSize(600, 500)
        layout = QVBoxLayout()
        tabs = QTabWidget()
        tabs.addTab(self.create_clock_tab(), 'Clock')
        tabs.addTab(self.create_timer_tab(), 'Timer')
        tabs.addTab(self.create_alarm_tab(), 'Alarm')
        tabs.addTab(self.create_backup_tab(), 'Data')
        button_layout = QHBoxLayout()
        save_btn = QPushButton('Save')
        cancel_btn = QPushButton('Cancel')
        save_btn.clicked.connect(self.save_settings)
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(save_btn)
        button_layout.addWidget(cancel_btn)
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
        layout = QFormLayout()
        cfg = self.config.config['clock']
        self.font_combo = QFontComboBox()
        self.font_combo.setFontFilters(QFontComboBox.AllFonts)
        current_font = cfg.get('font_family', 'Arial')
        self.font_combo.setCurrentFont(QFont(current_font))
        self.font_combo.currentFontChanged.connect(self.update_preview)
        layout.addRow('Font Family:', self.font_combo)
        color_layout = QHBoxLayout()
        self.color_label = QLabel()
        self.color_label.setStyleSheet(f"background-color: {cfg['color']}; border: 1px solid gray;")
        self.color_label.setFixedSize(50, 30)
        color_btn = QPushButton('Select Color')
        color_btn.clicked.connect(self.select_color)
        color_layout.addWidget(self.color_label)
        color_layout.addWidget(color_btn)
        layout.addRow('Font Color:', color_layout)
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(int(cfg['opacity'] * 100))
        self.opacity_label = QLabel(f"{int(cfg['opacity'] * 100)}%")
        self.opacity_slider.valueChanged.connect(lambda v: self.opacity_label.setText(f'{v}%'))
        self.opacity_slider.valueChanged.connect(self.update_preview)
        opacity_layout = QHBoxLayout()
        opacity_layout.addWidget(self.opacity_slider)
        opacity_layout.addWidget(self.opacity_label)
        layout.addRow('Opacity:', opacity_layout)
        self.resizable_check = QCheckBox('Enable Resizing')
        self.resizable_check.setChecked(cfg.get('resizable', True))
        self.resizable_check.stateChanged.connect(self.update_preview)
        layout.addRow('', self.resizable_check)
        self.click_through_check = QCheckBox('Enable Click-Through')
        self.click_through_check.setChecked(cfg['click_through'])
        self.click_through_check.stateChanged.connect(self.update_preview)
        layout.addRow('', self.click_through_check)
        self.time_format_combo = QComboBox()
        self.time_format_combo.addItems(['24-hour', '12-hour'])
        self.time_format_combo.setCurrentIndex(0 if cfg['time_format'] == '24' else 1)
        self.time_format_combo.currentIndexChanged.connect(self.update_preview)
        layout.addRow('Time Format:', self.time_format_combo)
        self.auto_start_check = QCheckBox('Start with Windows')
        self.auto_start_check.setChecked(cfg.get('auto_start', False))
        layout.addRow('', self.auto_start_check)
        widget.setLayout(layout)
        return widget

    def create_timer_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()
        self.timer_list = QListWidget()
        self.update_timer_list()
        self.timer_list.itemDoubleClicked.connect(self.start_timer_from_list)
        button_layout = QHBoxLayout()
        add_btn = QPushButton('Add')
        edit_btn = QPushButton('Edit')
        delete_btn = QPushButton('Delete')
        start_btn = QPushButton('Start Timer')
        add_btn.clicked.connect(self.add_timer)
        edit_btn.clicked.connect(self.edit_timer)
        delete_btn.clicked.connect(self.delete_timer)
        start_btn.clicked.connect(self.start_timer_from_list)
        button_layout.addWidget(add_btn)
        button_layout.addWidget(edit_btn)
        button_layout.addWidget(delete_btn)
        button_layout.addWidget(start_btn)
        layout.addWidget(QLabel('Saved Timer Presets:'))
        layout.addWidget(self.timer_list)
        layout.addLayout(button_layout)
        widget.setLayout(layout)
        return widget

    def create_alarm_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()
        self.alarm_list = QListWidget()
        self.update_alarm_list()
        self.alarm_list.itemDoubleClicked.connect(self.test_alarm_from_list)
        button_layout = QHBoxLayout()
        add_btn = QPushButton('Add')
        edit_btn = QPushButton('Edit')
        delete_btn = QPushButton('Delete')
        test_btn = QPushButton('Test Alarm')
        add_btn.clicked.connect(self.add_alarm)
        edit_btn.clicked.connect(self.edit_alarm)
        delete_btn.clicked.connect(self.delete_alarm)
        test_btn.clicked.connect(self.test_alarm_from_list)
        button_layout.addWidget(add_btn)
        button_layout.addWidget(edit_btn)
        button_layout.addWidget(delete_btn)
        button_layout.addWidget(test_btn)
        layout.addWidget(QLabel('Saved Alarm Presets:'))
        layout.addWidget(self.alarm_list)
        layout.addLayout(button_layout)
        widget.setLayout(layout)
        return widget

    def create_backup_tab(self):
        widget = QWidget()
        layout = QVBoxLayout()
        export_btn = QPushButton('Export Settings')
        import_btn = QPushButton('Import Settings')
        reset_clock_btn = QPushButton('Reset Clock Position & Size')
        clear_presets_btn = QPushButton('Clear All Timers & Alarms')
        export_btn.clicked.connect(self.export_config)
        import_btn.clicked.connect(self.import_config)
        reset_clock_btn.clicked.connect(self.reset_clock_widget)
        clear_presets_btn.clicked.connect(self.clear_all_presets)
        layout.addWidget(QLabel('Backup or restore your settings file.'))
        layout.addWidget(export_btn)
        layout.addWidget(import_btn)
        layout.addStretch()
        layout.addSpacing(20)
        layout.addWidget(QLabel('Resetting and Deleting Data'))
        layout.addWidget(reset_clock_btn)
        layout.addWidget(clear_presets_btn)
        layout.addStretch()
        widget.setLayout(layout)
        return widget

    def select_color(self):
        color = QColorDialog.getColor()
        if color.isValid():
            self.color_label.setStyleSheet(f'background-color: {color.name()}; border: 1px solid gray;')
            self.update_preview()
            return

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
            self.clock_widget.apply_style()
            self.clock_widget.update_time()
            return

    def update_timer_list(self):
        self.timer_list.clear()
        for timer in self.config.config['timers']:
            duration = self.format_duration(timer['duration'])
            self.timer_list.addItem(f"{timer['name']} - {duration}")

    def update_alarm_list(self):
        self.alarm_list.clear()
        for alarm in self.config.config['alarms']:
            days_str = ', '.join(alarm['days']) if alarm['repeat'] else 'One-time'
            sound_str = '🔊' if alarm.get('sound_enabled', True) else '🔇'
            off_str = '' if alarm.get('enabled', True) else ' [Off]'
            self.alarm_list.addItem(f"{sound_str} {alarm['name']} - {alarm['time']} ({days_str}){off_str}")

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
        cfg['auto_start'] = self.auto_start_check.isChecked()
        self.set_auto_start(cfg['auto_start'])
        self.config.save_config()
        if self.clock_widget:
            self.clock_widget.apply_style()
            self.clock_widget.update_time()
        self.close()

    def set_auto_start(self, enable):
        """Set or remove auto-start registry key"""
        app_name = 'ClockOverlayApp'
        app_path = os.path.abspath(sys.argv[0])

        if app_path.endswith('.py'):
            python_exe = sys.executable

            if python_exe.endswith('python.exe'):
                pythonw_exe = python_exe.replace('python.exe', 'pythonw.exe')
            else:
                pythonw_exe = python_exe

            if ' ' in pythonw_exe:
                pythonw_exe = f'"{pythonw_exe}"'
            if ' ' in app_path:
                app_path = f'"{app_path}"'

            app_path = f'{pythonw_exe} {app_path}'

        key_path = 'Software\\Microsoft\\Windows\\CurrentVersion\\Run'

        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)

            if enable:
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, app_path)
                print(f'Auto-start enabled: {app_path}')
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                    print('Auto-start disabled')
                except:
                    pass

            winreg.CloseKey(key)
        except Exception as e:
            print(f'Failed to set auto-start: {e}')
            QMessageBox.warning(
                None,
                'Auto-start Error',
                f'시작 프로그램 설정 실패:\n{e}\n\n관리자 권한이 필요할 수 있습니다.',
            )


class ClockOverlayApp(QApplication):
    """Main application class"""

    def __init__(self, argv):
        self.single_instance_key = 'ClockOverlayApp_SingleInstance'

        from PySide6.QtCore import QSharedMemory

        self.shared_memory = QSharedMemory(self.single_instance_key)

        if not self.shared_memory.create(1):
            print('Clock Overlay App is already running!')
            sys.exit(0)

        super().__init__(argv)
        self.setQuitOnLastWindowClosed(False)
        self.config = Config()
        self.clock_widget = None
        self.timer_widgets = []
        self.alarm_widgets = []
        self.settings_dialog = None

        self.click_timer = QTimer()
        self.click_timer.setSingleShot(True)
        self.click_timer.timeout.connect(self.handle_single_click)

        self.init_tray_icon()
        self.show_clock()

        self.alarm_timer = QTimer()
        self.alarm_timer.timeout.connect(self.check_alarms)
        self.alarm_timer.start(30000)

        self.tooltip_timer = QTimer()
        self.tooltip_timer.timeout.connect(self.update_tray_tooltip)
        self.tooltip_timer.start(1000)

    def init_tray_icon(self):
        self.tray_icon = QSystemTrayIcon(self)
        icon_path = self.get_icon_path()
        if icon_path and os.path.exists(icon_path):
            icon = QIcon(icon_path)
        else:
            from PySide6.QtWidgets import QStyle

            icon = self.style().standardIcon(QStyle.SP_TitleBarMenuButton)
        self.tray_icon.setIcon(icon)
        self.tray_icon.setToolTip('Clock Overlay App')
        menu = QMenu()
        settings_action = QAction('Settings', self)
        settings_action.triggered.connect(self.show_settings)
        menu.addAction(settings_action)
        timer_alarm_action = QAction('Timer', self)
        timer_alarm_action.triggered.connect(self.show_preset_selector)
        menu.addAction(timer_alarm_action)
        menu.addSeparator()
        quit_action = QAction('Exit', self)
        quit_action.triggered.connect(self.quit_app)
        menu.addAction(quit_action)
        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self.tray_icon_activated)
        self.tray_icon.show()

    def get_icon_path(self):
        """아이콘 파일 경로 가져오기"""
        if getattr(sys, 'frozen', False):
            base_path = sys._MEIPASS
        else:
            base_path = os.path.dirname(os.path.abspath(__file__))
        icon_path = os.path.join(base_path, 'clock.ico')
        if not os.path.exists(icon_path):
            print(f'Icon not found at: {icon_path}')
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
                # One-time alarm: switch it off once it has fired (re-arm it by editing and saving it).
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
    try:
        app = ClockOverlayApp(sys.argv)
        sys.exit(app.exec())
    except KeyboardInterrupt:
        print('\nProgram interrupted by user (Ctrl+C)')
        sys.exit(0)
    except Exception as e:
        print(f'Unexpected error: {e}')
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
