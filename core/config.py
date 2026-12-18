"""Persistent system configuration (userdata/system.json)."""
import json
import socket
import uuid
from pathlib import Path
from PyQt6.QtCore import QObject, pyqtSignal
from .theme import USERDATA

DEFAULTS = {
    "setup_done": False,
    "region": {"name": "United States", "tz": "America/New_York", "locale": "en_US"},
    "keyboard": {"name": "English (US)", "code": "us"},
    "cpu": {"name": "", "confirmed": False},
    "device_id": "",
    "username": "",
    "installed_apps": [],
    "wallpaper": {"mode": "preset", "preset": "Aurora", "image": "", "color": "#012652", "animated": True},
    "accent": "#2F6BFF",
    "auto_update": True,         # look for a new CloudOS on GitHub at startup
    "theme_mode": "light",       # "light" | "dark" | "system"
    "dock_size": 54,
    "clock_24h": False,
    "ringtone": "Aurora",
    "message_tone": "Chime",
    "ringtone_volume": 80,
    "win_apps": [],              # [{"name", "path"}] shown in Windows Apps
    "winapp_gpu": True,          # ask Windows to run those programs on the high-performance GPU
    "winapp_embed": True,        # show them inside CloudOS windows (otherwise they open in their own window)
    "master_volume": 80,         # 0-100, the taskbar volume
    "muted": False,
    "visible_on_network": True,
    "last_boot_seconds": 0.0,
    "custom_ringtones": [],
}


class Config(QObject):
    changed = pyqtSignal(str)   # key that changed

    def __init__(self, path: Path | None = None):
        super().__init__()
        self.path = path or (USERDATA / "system.json")
        self.data = json.loads(json.dumps(DEFAULTS))
        self.load()

    def load(self):
        try:
            saved = json.loads(self.path.read_text())
            for k, v in saved.items():
                if isinstance(v, dict) and isinstance(self.data.get(k), dict):
                    self.data[k].update(v)
                else:
                    self.data[k] = v
        except Exception:
            pass
        if not self.data["device_id"]:
            self.data["device_id"] = uuid.uuid4().hex[:12]
        if not self.data["username"]:
            self.data["username"] = socket.gethostname().split(".")[0] or "CloudUser"
        self.save()

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=2))
        except Exception:
            pass

    def __getitem__(self, k):
        try:
            return self.data[k]
        except KeyError:                       # a setting added by a newer CloudOS: use its default
            import copy
            return copy.deepcopy(DEFAULTS[k])

    def set(self, key, value):
        self.data[key] = value
        self.save()
        self.changed.emit(key)

    def update_nested(self, key, **kw):
        self.data[key].update(kw)
        self.save()
        self.changed.emit(key)

    def reset(self):
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
