"""Shared services every screen and app can reach."""
import time
from PyQt6.QtCore import QObject
from .config import Config
from .netbridge import NetBridge
from .sounds import SoundCenter


class OSContext(QObject):
    def __init__(self, cfg: Config | None = None, discovery_port: int | None = None):
        super().__init__()
        self.cfg = cfg or Config()
        kw = {"discovery_port": discovery_port} if discovery_port else {}
        self.net = NetBridge(self.cfg["device_id"], self.cfg["username"], **kw)
        self.net.set_visible(self.cfg["visible_on_network"])
        self.sounds = SoundCenter(self.cfg)
        self.started = time.time()
        self.desktop = None        # set by Desktop
        self.calls = None          # set by Desktop (CallManager)
        self.cfg.changed.connect(self._cfg_changed)

    def open_window(self, widget, title, size=(800, 560), icon=None, on_close=None, app_id=None):
        """Open `widget` in the desktop window manager (or as a plain top-level window in headless tests)."""
        if self.desktop:
            return self.desktop.open_widget(widget, title, size, icon=icon, on_close=on_close, app_id=app_id)
        return _Standalone(widget, title, size, on_close)

    def _cfg_changed(self, key):
        if key == "username":
            self.net.set_name(self.cfg["username"])
        elif key == "visible_on_network":
            self.net.set_visible(self.cfg["visible_on_network"])


class _Standalone:
    """Fallback window used when no desktop exists (unit tests / headless)."""

    def __init__(self, widget, title, size, on_close):
        self.widget = widget
        widget.setWindowTitle(title)
        widget.resize(*size)
        widget.show()
        self.on_close = on_close

    def close_window(self):
        self.widget.close()
        if self.on_close:
            self.on_close()
