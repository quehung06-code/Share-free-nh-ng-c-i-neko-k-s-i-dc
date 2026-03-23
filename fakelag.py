import os
import sys
import threading
import time
import ctypes
import ctypes.wintypes
import winsound
import json
import base64
import hashlib
import pydivert
import keyboard
import win32api
import win32con
from colorama import init
from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QMessageBox, QMainWindow, QSystemTrayIcon, QMenu, QDialog, QLineEdit, QPushButton, QCheckBox
from PyQt6.QtCore import Qt, pyqtSignal, QObject, QTimer, QThread, QEvent
from PyQt6.QtGui import QFont, QIcon, QScreen, QPixmap, QPainter, QColor
from dataclasses import dataclass, field
import requests
import urllib.parse
import traceback

init(autoreset=True)

_setting_hotkey = False
sound_enabled = True
stream_mode = False
main_window_ref = None
overlay_ref = None

class KeyboardHotkeyListener(QThread):
    hotkey_pressed = pyqtSignal(str)
    finished_signal = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.running = True
        self.stopped = False
        self._hook_id = None

    def run(self):
        try:
            def on_key_event(event):
                try:
                    if self.stopped or not self.running:
                        return
                    
                    if event.event_type == 'down':
                        key = event.name.lower()
                        self.hotkey_pressed.emit(key)
                        self.stopped = True
                except Exception as e:
                    pass
            
            keyboard.hook(on_key_event, suppress=False)
            
            while self.running and not self.stopped:
                time.sleep(0.01)
                
        except Exception as e:
            pass
        finally:
            try:
                keyboard.unhook_all()
            except:
                pass
            self.finished_signal.emit()
    
    def stop(self):
        self.running = False
        self.stopped = True

class MouseHotkeyListener(QThread):
    hotkey_pressed = pyqtSignal(str)
    finished_signal = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.running = True
        self.stopped = False

    def run(self):
        try:
            mouse_keys = [
                (win32con.VK_RBUTTON, 'rbutton'),
                (win32con.VK_MBUTTON, 'mbutton'),
                (win32con.VK_XBUTTON1, 'xbutton1'),
                (win32con.VK_XBUTTON2, 'xbutton2'),
            ]
            
            while self.running and not self.stopped:
                for vk, name in mouse_keys:
                    if not self.running or self.stopped:
                        self.finished_signal.emit()
                        return
                        
                    if win32api.GetAsyncKeyState(vk) & 0x8000:
                        self.hotkey_pressed.emit(name)
                        self.stopped = True
                        self.finished_signal.emit()
                        return
                time.sleep(0.01)
        except Exception as e:
            pass
        finally:
            self.finished_signal.emit()
    
    def stop(self):
        self.running = False
        self.stopped = True

def unhook_mouse(t):
    if t is not None and hasattr(t, "stop_flag"):
        t.stop_flag.set()

def get_license_folder():
    if "APPDATA" in os.environ:
        appdata = os.environ["APPDATA"]
        folder = os.path.join(appdata, "F9")
        if not os.path.exists(folder):
            os.makedirs(folder)
        return folder
    return os.getcwd()

LICENSE_FILENAME = "licensefakelag.txt"
LICENSE_FILE = os.path.join(get_license_folder(), LICENSE_FILENAME)
API_BASE_URL = "https://api.fakelag.com"
LICENSE_APP = "FakeLag"
LICENSE_RECHECK_SECONDS = 300
_license_monitor_stop = threading.Event()

class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

def _blob_from_bytes(data):
    buf = ctypes.create_string_buffer(data)
    return DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte))), buf

def _dpapi_protect(text):
    try:
        data = text.encode("utf-8")
        in_blob, _ = _blob_from_bytes(data)
        out_blob = DATA_BLOB()
        if ctypes.windll.crypt32.CryptProtectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
            res = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)
            return base64.b64encode(res).decode("utf-8")
    except Exception:
        pass
    return None

def _dpapi_unprotect(encoded):
    try:
        raw = base64.b64decode(encoded.encode("utf-8"))
        in_blob, _ = _blob_from_bytes(raw)
        out_blob = DATA_BLOB()
        if ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
            res = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)
            return res.decode("utf-8")
    except Exception:
        pass
    return None

def get_windows_user_sid():
    import subprocess
    try:
        result = subprocess.check_output(['whoami', '/user', '/fo', 'csv', '/nh']).decode().strip()
        sid = result.split(',')[1].strip('"')
        return sid
    except Exception:
        return "Unknown"

def get_computer_name():
    import socket
    try:
        return socket.gethostname()
    except Exception:
        return "Unknown"

def get_machine_info():
    machine_name = get_computer_name()
    hwid = get_windows_user_sid()
    return machine_name, hwid

def _machine_fingerprint():
    machine_name, hwid = get_machine_info()
    raw = f"{machine_name}|{hwid}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

def save_license_key(key):
    payload = {
        "v": 1,
        "m": _machine_fingerprint(),
        "t": int(time.time())
    }
    enc = _dpapi_protect(key.strip())
    if enc:
        payload["k"] = enc
        payload["p"] = 1
    else:
        payload["k"] = key.strip()
        payload["p"] = 0
    with open(LICENSE_FILE, 'w', encoding="utf-8") as f:
        json.dump(payload, f)

def load_license_key():
    if os.path.exists(LICENSE_FILE):
        try:
            with open(LICENSE_FILE, 'r', encoding="utf-8") as f:
                content = f.read().strip()
            try:
                data = json.loads(content)
            except Exception:
                return content
            if data.get("m") != _machine_fingerprint():
                return None
            if data.get("p") == 1:
                return _dpapi_unprotect(data.get("k", "")) or None
            return data.get("k", "").strip() or None
        except Exception:
            return None
    return None

def delete_license_key():
    if os.path.exists(LICENSE_FILE):
        os.remove(LICENSE_FILE)

def verify_license_key(key):
    _, hwid = get_machine_info()
    payload = {
        "key": key.strip(),
        "hwid": hwid
    }
    headers = {
        "Content-Type": "application/json",
        "app": LICENSE_APP
    }
    base_urls = [API_BASE_URL, API_BASE_URL.replace("https://", "http://")]
    last_error = None
    for base_url in base_urls:
        try:
            check_response = requests.post(
                f"{base_url}/api/check_key",
                json=payload,
                timeout=10,
                headers=headers
            )
            if check_response.status_code != 200:
                last_error = f"HTTP {check_response.status_code}"
                continue
            try:
                data = check_response.json()
            except:
                return False, "Invalid response format"
            if not data.get("valid", False):
                return False, data.get("message", "Invalid key")
            register_response = requests.post(
                f"{base_url}/api/register_hwid",
                json=payload,
                timeout=10,
                headers=headers
            )
            if register_response.status_code != 200:
                last_error = f"HTTP {register_response.status_code}"
                continue
            try:
                reg_data = register_response.json()
            except:
                return True, data.get("message", "Key hợp lệ")
            if not reg_data.get("success", False):
                return False, reg_data.get("message", "Register failed")
            return True, reg_data.get("message", data.get("message", "Key hợp lệ"))
        except requests.exceptions.Timeout:
            last_error = "Connection timeout"
        except requests.exceptions.RequestException as e:
            last_error = f"Network error: {str(e)}"
        except Exception as e:
            return False, f"Error: {str(e)}"
    return False, last_error or "Connection failed"

def _debugger_present():
    try:
        return ctypes.windll.kernel32.IsDebuggerPresent() != 0
    except Exception:
        return False

def start_license_monitor(key):
    if not key:
        return
    def monitor():
        while not _license_monitor_stop.is_set():
            time.sleep(LICENSE_RECHECK_SECONDS)
            ok, _ = verify_license_key(key)
            if not ok:
                delete_license_key()
                try:
                    QMessageBox.critical(None, "License Error", "License không còn hợp lệ")
                except Exception:
                    pass
                try:
                    stop_all()
                except Exception:
                    os._exit(1)
    threading.Thread(target=monitor, daemon=True).start()

class LoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Fake Lag Login")
        self.setFixedSize(280, 140)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        
        self._dragging = False
        self._drag_position = None
        
        main_widget = QWidget(self)
        main_widget.setStyleSheet("""
            QWidget {
                background-color: #1f1f1f;
                border: 1px solid #3a3a3a;
                border-radius: 10px;
            }
        """)
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(main_widget)
        
        layout = QVBoxLayout(main_widget)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)
        
        self.title_bar = QFrame()
        self.title_bar.setStyleSheet("background: transparent; border: none;")
        title_layout = QHBoxLayout(self.title_bar)
        title_layout.setContentsMargins(0, 0, 0, 0)
        
        title = QLabel("Login")
        title.setFont(QFont("Arial", 10, QFont.Weight.Bold))
        title.setStyleSheet("color: #f2f2f2; border: none;")
        title_layout.addWidget(title)
        title_layout.addStretch()
        
        self.close_btn = QLabel("✕")
        self.close_btn.setStyleSheet("""
            color: #ff6b6b;
            font-size: 12px;
            border: none;
            background: transparent;
            padding: 0px 4px;
        """)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.mousePressEvent = lambda e: self.reject()
        title_layout.addWidget(self.close_btn)
        layout.addWidget(self.title_bar)
        
        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("Nhập license key")
        self.key_input.setStyleSheet("""
            QLineEdit {
                background: #2a2a2a;
                border: 1px solid #3a3a3a;
                border-radius: 6px;
                padding: 6px 8px;
                min-height: 18px;
                color: #f0f0f0;
                font-size: 11px;
                selection-background-color: #2a2a2a;
                selection-color: #f0f0f0;
            }
            QLineEdit:focus {
                border: 1px solid #5a5a5a;
            }
            QLineEdit:disabled {
                background: #232323;
                border: 1px solid #2f2f2f;
                color: #777777;
            }
        """)
        layout.addWidget(self.key_input)
        
        self.login_button = QPushButton("Login")
        self.login_button.setStyleSheet("""
            QPushButton {
                background: #3a3a3a;
                border: 1px solid #444;
                border-radius: 6px;
                padding: 7px 0px;
                color: #ffffff;
                font-size: 13px;
            }
            QPushButton:hover {
                background: #444;
            }
            QPushButton:disabled {
                background: #2a2a2a;
                border: 1px solid #3a3a3a;
                color: #666666;
            }
        """)
        self.login_button.clicked.connect(self.verify_license)
        layout.addWidget(self.login_button)
        
    def verify_license(self):
        key = self.key_input.text().strip()
        if not key:
            self.login_button.setText("Nhập license key")
            return
        
        self.key_input.setEnabled(False)
        self.login_button.setEnabled(False)
        self.login_button.setText("Đang kiểm tra...")
        QApplication.processEvents()
        
        success, message = verify_license_key(key)
        
        if success:
            save_license_key(key)
            self.login_button.setText("Thành công")
            QTimer.singleShot(400, self.accept)
        else:
            if len(message) > 40:
                message = message[:37] + "..."
            self.key_input.setEnabled(True)
            self.login_button.setEnabled(True)
            self.login_button.setText(message)

def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except:
        return False

if not is_admin():
    try:
        ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, __file__, None, 1)
        sys.exit()
    except Exception as e:
        sys.exit(1)

HOTKEY_FILE = "hotkeys.json"

@dataclass
class HotkeyConfig:
    key: str = ""
    is_valid: bool = False

@dataclass
class AppConfig:
    tele_hotkey: HotkeyConfig = field(default_factory=HotkeyConfig)
    freeze_hotkey: HotkeyConfig = field(default_factory=HotkeyConfig)
    ghost_hotkey: HotkeyConfig = field(default_factory=HotkeyConfig)

app_config = AppConfig()

def load_config():
    global app_config
    default_data = {"teleport_hotkey": "v", "freeze_hotkey": "x", "ghost_hotkey": "b"}
    if not os.path.exists(HOTKEY_FILE):
        with open(HOTKEY_FILE, "w", encoding="utf-8") as f:
            json.dump(default_data, f, indent=2)
    try:
        with open(HOTKEY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            app_config.tele_hotkey.key = data.get("teleport_hotkey", "v")
            app_config.tele_hotkey.is_valid = True
            app_config.freeze_hotkey.key = data.get("freeze_hotkey", "x")
            app_config.freeze_hotkey.is_valid = True
            app_config.ghost_hotkey.key = data.get("ghost_hotkey", "b")
            app_config.ghost_hotkey.is_valid = True
    except Exception as e:
        app_config = AppConfig(
            tele_hotkey=HotkeyConfig(key="v", is_valid=True),
            freeze_hotkey=HotkeyConfig(key="x", is_valid=True),
            ghost_hotkey=HotkeyConfig(key="b", is_valid=True)
        )
        save_config()

def save_config():
    try:
        data = {
            "teleport_hotkey": app_config.tele_hotkey.key,
            "freeze_hotkey": app_config.freeze_hotkey.key,
            "ghost_hotkey": app_config.ghost_hotkey.key,
        }
        with open(HOTKEY_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        pass

FILTER_O = "udp and udp.DstPort >= 10011 and udp.DstPort <= 10019 and ip.Length >= 44"
FILTER_I = "inbound and udp.SrcPort >= 10000 and udp.SrcPort <= 10099 and ip and ip.Protocol == 17 and ip.Length >= 50 and ip.Length <= 1491"
FILTER_F = "udp and udp.DstPort >= 10000 and udp.DstPort <= 10099 and ip.Length and udp.PayloadLength >= 54 and udp.PayloadLength <= 63"

tele_mode, freeze_mode, ghost_mode = False, False, False
R_O, R_I, R_F = False, False, False
packet_tele, packet_freeze, packet_ghost = [], [], []
lock = threading.Lock()
running = True

class StatusSignals(QObject):
    update_overlay = pyqtSignal(bool, bool, bool)
signals = StatusSignals()

class AudioManager:
    def play_beep(self, frequency=500, duration=300):
        if not sound_enabled:
            return
        def beep_thread():
            try:
                winsound.Beep(frequency, duration)
            except Exception as e:
                pass
        threading.Thread(target=beep_thread, daemon=True).start()

audio_manager = AudioManager()

def set_window_capture_excluded(widget, enabled):
    try:
        hwnd = int(widget.winId())
        if hwnd == 0:
            return
        affinity = 0x11 if enabled else 0x0
        ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, affinity)
    except Exception:
        pass

def apply_stream_mode(enabled):
    if main_window_ref is not None:
        set_window_capture_excluded(main_window_ref, enabled)
    if overlay_ref is not None:
        set_window_capture_excluded(overlay_ref, enabled)

def create_tray_icon():
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    
    gradient_colors = [QColor('#D97757'), QColor('#CC6F4F'), QColor('#BF6747')]
    for i, color in enumerate(gradient_colors):
        offset = i * 2
        painter.setBrush(color)
        painter.setPen(QColor('white'))
        painter.drawEllipse(8 + offset, 8 + offset, 48 - offset * 2, 48 - offset * 2)
    
    painter.setPen(QColor('white'))
    font = QFont("Arial", 18, QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "FL")
    
    painter.end()
    
    return QIcon(pixmap)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Fake Lag")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | 
            Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(230, 250)
        self._dragging = False
        self._drag_position = None
        self._keyboard_thread = None
        self._mouse_thread = None
        
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        frame = QFrame()
        frame.setStyleSheet("QFrame { background-color: #1f1f1f; border: 1px solid #3a3a3a; border-radius: 10px; }")
        main_layout.addWidget(frame)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(6)
        self.title_bar = QFrame()
        self.title_bar.setStyleSheet("background: transparent;")
        title_layout = QHBoxLayout(self.title_bar)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Fake Lag")
        title.setFont(QFont("Arial", 11, QFont.Weight.Bold))
        title.setStyleSheet("color: #f2f2f2;")
        title_layout.addWidget(title)
        title_layout.addStretch()
        self.close_btn = QLabel("✕")
        self.close_btn.setStyleSheet("""
            color: #ff6b6b;
            font-size: 13px;
            border: none;
            background: transparent;
            padding: 0px 4px;
        """)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.mousePressEvent = lambda e: self.close_app()
        title_layout.addWidget(self.close_btn)
        layout.addWidget(self.title_bar)
        features = [("Teleport", "hotkey_tele"), ("Ghost", "hotkey_ghost"), ("Freeze", "hotkey_freeze")]
        for name, attr in features:
            row = QFrame()
            row.setStyleSheet("background: #2a2a2a; border: 1px solid #343434; border-radius: 6px;")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(8, 6, 8, 6)
            label = QLabel(name)
            label.setStyleSheet("color: #d8d8d8; font-size: 12px;")
            row_layout.addWidget(label)
            row_layout.addStretch()
            hotkey = QLabel("...")
            hotkey.setStyleSheet("color: #f0f0f0; font-size: 11px; background: #3b3b3b; padding: 3px 10px; border-radius: 4px;")
            hotkey.setCursor(Qt.CursorShape.PointingHandCursor)
            hotkey.installEventFilter(self)
            setattr(self, attr, hotkey)
            row_layout.addWidget(hotkey)
            layout.addWidget(row)
        self.disable_beep_checkbox = QCheckBox("Disable Sound Beep")
        self.disable_beep_checkbox.setStyleSheet("color: #d8d8d8; font-size: 11px;")
        self.disable_beep_checkbox.setChecked(not sound_enabled)
        self.disable_beep_checkbox.stateChanged.connect(self.on_disable_beep_changed)
        layout.addWidget(self.disable_beep_checkbox)

        self.stream_mode_checkbox = QCheckBox("Stream Mode")
        self.stream_mode_checkbox.setStyleSheet("color: #d8d8d8; font-size: 11px;")
        self.stream_mode_checkbox.setChecked(stream_mode)
        self.stream_mode_checkbox.stateChanged.connect(self.on_stream_mode_changed)
        layout.addWidget(self.stream_mode_checkbox)
        self.setting_hotkey_type = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.finish_hotkey_setting)
        
        self.setup_tray()
        
        self.update_hotkey_labels()
        
        self.center_window()
    
    def setup_tray(self):
        self.tray_icon = QSystemTrayIcon(self)
        self.tray_icon.setIcon(create_tray_icon())
        self.tray_icon.setToolTip("Fake Lag - Click to show/hide")
        
        tray_menu = QMenu()
        
        show_action = tray_menu.addAction("🖼️ Show/Hide Window")
        show_action.triggered.connect(self.toggle_visibility)
        
        tray_menu.addSeparator()
        
        status_action = tray_menu.addAction("📊 Status")
        status_action.setEnabled(False)
        
        self.tray_tele_action = tray_menu.addAction(f"  Teleport: OFF")
        self.tray_tele_action.setEnabled(False)
        
        self.tray_freeze_action = tray_menu.addAction(f"  Freeze: OFF")
        self.tray_freeze_action.setEnabled(False)
        
        self.tray_ghost_action = tray_menu.addAction(f"  Ghost: OFF")
        self.tray_ghost_action.setEnabled(False)
        
        tray_menu.addSeparator()
        
        exit_action = tray_menu.addAction("❌ Exit")
        exit_action.triggered.connect(self.close_app)
        
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self.on_tray_activated)
        self.tray_icon.show()
    
    def update_tray_status(self):
        try:
            self.tray_tele_action.setText(f"  Teleport: {'✅ ON' if tele_mode else '⭕ OFF'}")
            self.tray_freeze_action.setText(f"  Freeze: {'✅ ON' if freeze_mode else '⭕ OFF'}")
            self.tray_ghost_action.setText(f"  Ghost: {'✅ ON' if ghost_mode else '⭕ OFF'}")
        except Exception as e:
            pass

    def on_disable_beep_changed(self, state):
        global sound_enabled
        sound_enabled = state == 0

    def on_stream_mode_changed(self, state):
        global stream_mode
        stream_mode = state != 0
        apply_stream_mode(stream_mode)
    
    def center_window(self):
        try:
            screen = QApplication.primaryScreen().geometry()
            x = (screen.width() - self.width()) // 2
            y = (screen.height() - self.height()) // 2
            self.move(x, y)
        except Exception as e:
            self.move(100, 100)

    def hide_window(self):
        self.hide()
        if self.tray_icon.supportsMessages():
            self.tray_icon.showMessage(
                "Fake Lag",
                "Application minimized to tray. Click the tray icon to show.",
                QSystemTrayIcon.MessageIcon.Information,
                2000
            )

    def eventFilter(self, obj, event):
        global _setting_hotkey
        try:
            if event.type() == QEvent.Type.MouseButtonPress and not _setting_hotkey:
                if obj == self.hotkey_tele:
                    self.set_hotkey('teleport')
                elif obj == self.hotkey_ghost:
                    self.set_hotkey('ghost')
                elif obj == self.hotkey_freeze:
                    self.set_hotkey('freeze')
                return True
        except Exception as e:
            pass
        return super().eventFilter(obj, event)

    def update_hotkey_labels(self):
        try:
            def format_key(key):
                if not key:
                    return "..."
                key_display = {
                    'lbutton': 'L-MOUSE',
                    'rbutton': 'R-MOUSE', 
                    'mbutton': 'M-MOUSE',
                    'xbutton1': 'X1-MOUSE',
                    'xbutton2': 'X2-MOUSE',
                    'space': 'SPACE',
                    'enter': 'ENTER',
                    'tab': 'TAB',
                    'backspace': 'BACKSPACE',
                    'delete': 'DEL',
                    'insert': 'INS',
                    'home': 'HOME',
                    'end': 'END',
                    'pageup': 'PGUP',
                    'pagedown': 'PGDN',
                    'up': '↑',
                    'down': '↓',
                    'left': '←',
                    'right': '→',
                    'capslock': 'CAPS',
                    'numlock': 'NUM',
                    'scrolllock': 'SCRL',
                    'shift': 'SHIFT',
                    'ctrl': 'CTRL',
                    'alt': 'ALT',
                    'esc': 'ESC',
                }
                
                if key.startswith('f') and len(key) <= 3:
                    try:
                        num = int(key[1:])
                        if 1 <= num <= 12:
                            return f'F{num}'
                    except:
                        pass
                
                return key_display.get(key.lower(), key.upper())
            
            self.hotkey_tele.setText(format_key(app_config.tele_hotkey.key))
            self.hotkey_ghost.setText(format_key(app_config.ghost_hotkey.key))
            self.hotkey_freeze.setText(format_key(app_config.freeze_hotkey.key))
        except Exception as e:
            pass
    
    def set_hotkey(self, hotkey_type):
        global _setting_hotkey
        try:
            if _setting_hotkey:
                return
            
            _setting_hotkey = True
            self.cleanup_hotkey_listeners()
            
            self.setting_hotkey_type = hotkey_type
            if hotkey_type == 'teleport':
                self.hotkey_tele.setText("...")
            elif hotkey_type == 'ghost':
                self.hotkey_ghost.setText("...")
            elif hotkey_type == 'freeze':
                self.hotkey_freeze.setText("...")
            
            QApplication.processEvents()
            self.timer.start(5000)
            
            try:
                self._keyboard_thread = KeyboardHotkeyListener(self)
                self._keyboard_thread.hotkey_pressed.connect(self.on_keyboard_hotkey, Qt.ConnectionType.QueuedConnection)
                self._keyboard_thread.finished_signal.connect(self.on_keyboard_thread_finished, Qt.ConnectionType.QueuedConnection)
                self._keyboard_thread.start()
            except Exception as e:
                pass
            
            try:
                self._mouse_thread = MouseHotkeyListener(self)
                self._mouse_thread.hotkey_pressed.connect(self.on_mouse_hotkey, Qt.ConnectionType.QueuedConnection)
                self._mouse_thread.finished_signal.connect(self.on_mouse_thread_finished, Qt.ConnectionType.QueuedConnection)
                self._mouse_thread.start()
            except Exception as e:
                pass
        except Exception as e:
            _setting_hotkey = False

    def on_keyboard_hotkey(self, key):
        try:
            if self.setting_hotkey_type:
                if self._mouse_thread:
                    self._mouse_thread.stop()
                self.save_hotkey_and_finish(key)
        except Exception as e:
            pass

    def on_keyboard_thread_finished(self):
        pass

    def on_mouse_hotkey(self, key):
        try:
            if self.setting_hotkey_type:
                if self._keyboard_thread:
                    self._keyboard_thread.stop()
                self.save_hotkey_and_finish(key)
        except Exception as e:
            pass

    def on_mouse_thread_finished(self):
        pass

    def save_hotkey_and_finish(self, key):
        global _setting_hotkey
        try:
            if not self.setting_hotkey_type:
                _setting_hotkey = False
                return
            
            if self.setting_hotkey_type == 'teleport':
                app_config.tele_hotkey.key = key
                app_config.tele_hotkey.is_valid = True
            elif self.setting_hotkey_type == 'ghost':
                app_config.ghost_hotkey.key = key
                app_config.ghost_hotkey.is_valid = True
            elif self.setting_hotkey_type == 'freeze':
                app_config.freeze_hotkey.key = key
                app_config.freeze_hotkey.is_valid = True
            
            save_config()
            self.update_hotkey_labels()
            self.cleanup_hotkey_listeners()
            
            self.setting_hotkey_type = None
            self.timer.stop()
            _setting_hotkey = False
        except Exception as e:
            _setting_hotkey = False

    def cleanup_hotkey_listeners(self):
        try:
            if self._keyboard_thread:
                try:
                    self._keyboard_thread.stop()
                    if not self._keyboard_thread.wait(1000):
                        self._keyboard_thread.terminate()
                        self._keyboard_thread.wait()
                except Exception as e:
                    pass
                finally:
                    self._keyboard_thread = None
            
            if self._mouse_thread:
                try:
                    self._mouse_thread.stop()
                    if not self._mouse_thread.wait(1000):
                        self._mouse_thread.terminate()
                        self._mouse_thread.wait()
                except Exception as e:
                    pass
                finally:
                    self._mouse_thread = None
        except Exception as e:
            pass

    def finish_hotkey_setting(self):
        global _setting_hotkey
        try:
            if self.setting_hotkey_type:
                self.update_hotkey_labels()
                self.cleanup_hotkey_listeners()
                self.setting_hotkey_type = None
        except Exception as e:
            pass
        finally:
            _setting_hotkey = False

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self.title_bar.geometry().contains(event.pos()):
                self._dragging = True
                self._drag_position = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self._dragging and self._drag_position:
            self.move(event.globalPosition().toPoint() - self._drag_position)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False

    def close_app(self):
        try:
            self.cleanup_hotkey_listeners()
            stop_all()
        except Exception as e:
            pass

    def toggle_visibility(self):
        if self.isVisible():
            self.hide()
        else:
            self.showNormal()
            self.raise_()
            self.activateWindow()

    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_visibility()
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            if not self.isVisible():
                self.showNormal()
                self.raise_()
                self.activateWindow()

    def closeEvent(self, event):
        try:
            self.cleanup_hotkey_listeners()
        except Exception as e:
            pass
        event.accept()


class OverlayWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setGeometry(100, 100, 280, 30)
        self._dragging = False
        self._drag_position = None
        self.setStyleSheet("""
            background: #2b2b2b;
            border: 1px solid #444;
            border-radius: 8px;
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)
        self.tele_label = QLabel("Teleport: OFF")
        self.freeze_label = QLabel("Freeze: OFF")
        self.ghost_label = QLabel("Ghost: OFF")
        default_style = """
            color: #cccccc;
            font-weight: bold;
            font-size: 11px;
            padding: 3px 8px;
            border: 1px solid #4a4a4a;
            border-radius: 4px;
            background-color: #3a3a3a;
        """
        self.tele_label.setStyleSheet(default_style)
        self.freeze_label.setStyleSheet(default_style)
        self.ghost_label.setStyleSheet(default_style)
        layout.addWidget(self.tele_label)
        layout.addWidget(self.freeze_label)
        layout.addWidget(self.ghost_label)
        signals.update_overlay.connect(self.update_status)

    def update_status(self, tele_status, freeze_status, ghost_status):
        try:
            tele_text = f"Teleport: {'ON' if tele_status else 'OFF'}"
            freeze_text = f"Freeze: {'ON' if freeze_status else 'OFF'}"
            ghost_text = f"Ghost: {'ON' if ghost_status else 'OFF'}"
            self.tele_label.setText(tele_text)
            self.freeze_label.setText(freeze_text)
            self.ghost_label.setText(ghost_text)
            default_style = """
                color: #cccccc;
                font-weight: bold;
                font-size: 11px;
                padding: 3px 8px;
                border: 1px solid #4a4a4a;
                border-radius: 4px;
                background-color: #3a3a3a;
            """
            active_style = """
                color: #00ff00;
                font-weight: bold;
                font-size: 11px;
                padding: 3px 8px;
                border: 2px solid #00ff00;
                border-radius: 4px;
                background-color: #3a3a3a;
            """
            self.tele_label.setStyleSheet(active_style if tele_status else default_style)
            self.freeze_label.setStyleSheet(active_style if freeze_status else default_style)
            self.ghost_label.setStyleSheet(active_style if ghost_status else default_style)
        except Exception as e:
            pass

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_position = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self._dragging and self._drag_position:
            self.move(event.globalPosition().toPoint() - self._drag_position)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False

class HotkeyListener(QThread):
    def __init__(self):
        super().__init__()
        self._tele_prev = False
        self._freeze_prev = False
        self._ghost_prev = False

    def run(self):
        global running
        while running:
            try:
                if app_config.tele_hotkey.is_valid and app_config.tele_hotkey.key:
                    current = self.check_key_state(app_config.tele_hotkey.key)
                    if current and not self._tele_prev:
                        toggle_tele()
                    self._tele_prev = current
                
                if app_config.freeze_hotkey.is_valid and app_config.freeze_hotkey.key:
                    current = self.check_key_state(app_config.freeze_hotkey.key)
                    if current and not self._freeze_prev:
                        toggle_freeze()
                    self._freeze_prev = current
                
                if app_config.ghost_hotkey.is_valid and app_config.ghost_hotkey.key:
                    current = self.check_key_state(app_config.ghost_hotkey.key)
                    if current and not self._ghost_prev:
                        toggle_ghost()
                    self._ghost_prev = current
                    
                time.sleep(0.01)
            except Exception as e:
                time.sleep(0.1)
    
    def check_key_state(self, key):
        try:
            key = key.lower()
            
            if key in ['lbutton', 'rbutton', 'mbutton', 'xbutton1', 'xbutton2']:
                vk_map = {
                    'lbutton': win32con.VK_LBUTTON,
                    'rbutton': win32con.VK_RBUTTON,
                    'mbutton': win32con.VK_MBUTTON,
                    'xbutton1': win32con.VK_XBUTTON1,
                    'xbutton2': win32con.VK_XBUTTON2
                }
                return win32api.GetAsyncKeyState(vk_map[key]) & 0x8000 != 0
            
            else:
                return keyboard.is_pressed(key)
                
        except Exception as e:
            return False

def send_packets(lst, f):
    try:
        with pydivert.WinDivert(f, layer=pydivert.Layer.NETWORK) as s:
            for pkt in lst:
                try:
                    s.send(pydivert.Packet(pkt.raw, pkt.interface, pkt.direction))
                except Exception as e:
                    pass
    except Exception as e:
        pass

def toggle_tele():
    global tele_mode, packet_tele, R_O
    try:
        if tele_mode:
            with lock:
                tele_mode = False
                R_O = False
                to_send = list(packet_tele)
                packet_tele.clear()
            audio_manager.play_beep(400, 150)
            if to_send:
                def send_burst():
                    try:
                        with pydivert.WinDivert(FILTER_O, layer=pydivert.Layer.NETWORK) as s:
                            for pkt in to_send[4:]:
                                try:
                                    s.send(pydivert.Packet(pkt.raw, pkt.interface, pkt.direction))
                                    time.sleep(0.00505)
                                except:
                                    pass
                    except Exception as e:
                        pass
                threading.Thread(target=send_burst, daemon=True).start()
        else:
            with lock:
                tele_mode = True
                R_O = True
                packet_tele.clear()
            audio_manager.play_beep(600, 120)
        signals.update_overlay.emit(tele_mode, freeze_mode, ghost_mode)
        
        try:
            app = QApplication.instance()
            if app:
                for widget in app.topLevelWidgets():
                    if isinstance(widget, MainWindow):
                        widget.update_tray_status()
                        break
        except Exception as e:
            pass
    except Exception as e:
        pass

def toggle_freeze():
    global freeze_mode, R_I, packet_freeze
    try:
        if freeze_mode:
            freeze_mode = False
            R_I = False
            with lock:
                packets = list(packet_freeze)
                packet_freeze.clear()
            threading.Thread(target=send_packets, args=(packets, FILTER_I), daemon=True).start()
            audio_manager.play_beep(400, 150)
        else:
            freeze_mode = True
            R_I = True
            audio_manager.play_beep(600, 120)
        signals.update_overlay.emit(tele_mode, freeze_mode, ghost_mode)
        
        try:
            app = QApplication.instance()
            if app:
                for widget in app.topLevelWidgets():
                    if isinstance(widget, MainWindow):
                        widget.update_tray_status()
                        break
        except Exception as e:
            pass
    except Exception as e:
        pass

def toggle_ghost():
    global ghost_mode, R_F, packet_ghost
    try:
        if ghost_mode:
            ghost_mode = False
            R_F = False
            with lock:
                packets = list(packet_ghost)
                packet_ghost.clear()
            threading.Thread(target=send_packets, args=(packets, FILTER_F), daemon=True).start()
            audio_manager.play_beep(400, 150)
        else:
            ghost_mode = True
            R_F = True
            audio_manager.play_beep(600, 120)
        signals.update_overlay.emit(tele_mode, freeze_mode, ghost_mode)
        
        try:
            app = QApplication.instance()
            if app:
                for widget in app.topLevelWidgets():
                    if isinstance(widget, MainWindow):
                        widget.update_tray_status()
                        break
        except Exception as e:
            pass
    except Exception as e:
        pass

def stop_all():
    global R_O, R_I, R_F, running
    try:
        _license_monitor_stop.set()
        running = False
        R_O = R_I = R_F = False
        if tele_mode:
            toggle_tele()
        if freeze_mode:
            toggle_freeze()
        if ghost_mode:
            toggle_ghost()
        try:
            keyboard.unhook_all()
        except Exception as e:
            pass
        
        QApplication.instance().quit()
        time.sleep(0.5)
        os._exit(0)
    except Exception as e:
        os._exit(1)

def divert(filter_str, flag_ref, packet_list, cond_ref):
    h = None
    try:
        while running:
            try:
                if not flag_ref():
                    if h:
                        try:
                            h.close()
                        except:
                            pass
                        h = None
                    time.sleep(0.1)
                    continue
                    
                if h is None:
                    try:
                        h = pydivert.WinDivert(filter_str)
                        h.open()
                    except Exception as e:
                        h = None
                        time.sleep(1)
                        continue
                        
                try:
                    for pkt in h:
                        if not running or not flag_ref():
                            break
                        with lock:
                            if cond_ref():
                                packet_list.append(pydivert.Packet(pkt.raw, pkt.interface, pkt.direction))
                                continue
                        try:
                            h.send(pkt)
                        except Exception as e:
                            pass
                except Exception as e:
                    if h:
                        try:
                            h.close()
                        except:
                            pass
                    h = None
                    time.sleep(0.5)
            except Exception as e:
                time.sleep(0.5)
    except Exception as e:
        pass
    finally:
        if h:
            try:
                h.close()
            except:
                pass

if __name__ == "__main__":
    try:
        app = QApplication(sys.argv)
        if _debugger_present():
            try:
                QMessageBox.critical(None, "Security", "Debugger detected")
            except Exception:
                pass
            sys.exit(1)
        
        def exception_handler(exc_type, exc_value, exc_tb):
            error_msg = ''.join(traceback.format_exception(exc_type, exc_value, exc_tb))
            QMessageBox.critical(None, "Fatal Error", f"Application error:\n{str(exc_value)}")
            try:
                stop_all()
            except:
                os._exit(1)
        
        sys.excepthook = exception_handler
        
        license_key = load_license_key()
        is_valid = False
        
        if license_key:
            is_valid, message = verify_license_key(license_key)
        
        if not is_valid:
            dlg = LoginDialog()
            if not dlg.exec():
                sys.exit(0)
            license_key = load_license_key()
            if license_key:
                is_valid, message = verify_license_key(license_key)
        
        if not is_valid:
            sys.exit(0)
        
        start_license_monitor(license_key)
        
        app.setQuitOnLastWindowClosed(False)
        load_config()
        
        window = MainWindow()
        globals()["main_window_ref"] = window
        window.show()
        window.raise_()
        window.activateWindow()
        
        overlay = OverlayWindow()
        globals()["overlay_ref"] = overlay
        overlay.show()
        apply_stream_mode(stream_mode)
        
        threading.Thread(target=divert, args=(FILTER_O, lambda: R_O, packet_tele, lambda: tele_mode), daemon=True).start()
        threading.Thread(target=divert, args=(FILTER_I, lambda: R_I, packet_freeze, lambda: freeze_mode), daemon=True).start()
        threading.Thread(target=divert, args=(FILTER_F, lambda: R_F, packet_ghost, lambda: ghost_mode), daemon=True).start()
        
        hotkey_thread = HotkeyListener()
        hotkey_thread.start()
        
        exit_code = app.exec()
        sys.exit(exit_code)
        
    except Exception as e:
        error_msg = traceback.format_exc()
        try:
            QMessageBox.critical(None, "Fatal Error", f"Failed to start application:\n{str(e)}")
        except:
            pass
        sys.exit(1)
