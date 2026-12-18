"""Boot screen: logo reveal + progress, takes a random 4–9 seconds, doing real start-up work."""
import math
import os
import random
import socket
from PyQt6.QtCore import Qt, QTimer, QElapsedTimer, QRectF, pyqtSignal, QPropertyAnimation, QEasingCurve, pyqtProperty
from PyQt6.QtCore import QRect
from PyQt6.QtGui import QColor, QPainter, QLinearGradient, QRadialGradient, QPen, QPixmap, QRegion
from PyQt6.QtWidgets import QWidget
from . import theme
from .theme import font, NAVY, logo_pixmap, OS_NAME, USERDATA


def _t_modules():
    import PyQt6.QtMultimedia, PyQt6.QtNetwork  # noqa: F401


def _t_storage():
    for d in ("Documents", "Music", "Videos", "Pictures", "Apps", "Downloads"):
        (USERDATA / d).mkdir(parents=True, exist_ok=True)


def _t_lua():
    from lupa import LuaRuntime
    LuaRuntime().eval("1+1")


def _t_net():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.2)
        s.connect(("10.255.255.255", 1))
        s.close()
    except Exception:
        pass


def _noop():
    pass


# (message, weight of boot time, real task)
STAGES = [
    ("Starting kernel services", 0.14, _t_modules),
    ("Mounting CloudOS drive", 0.14, _t_storage),
    ("Loading system configuration", 0.12, _noop),
    ("Starting Lua runtime for .opa apps", 0.16, _t_lua),
    ("Bringing up network stack", 0.18, _t_net),
    ("Starting window server", 0.16, _noop),
    ("Welcome", 0.10, _noop),
]


class BootScreen(QWidget):
    finished = pyqtSignal(float)   # emits actual boot seconds

    def __init__(self, duration: float | None = None, parent=None):
        super().__init__(parent)
        self.duration = duration if duration is not None else random.uniform(4.2, 8.8)
        self._clock = QElapsedTimer()
        self._progress = 0.0
        self._stage = -1
        self._status = ""
        self._fade_out = 0.0
        self._ending = False
        self._timer = QTimer(self)
        self._timer.setInterval(20)
        self._timer.timeout.connect(self._tick)
        self._logo = logo_pixmap(220)
        self._bounds = []
        acc = 0.0
        for msg, w, fn in STAGES:
            self._bounds.append(acc)
            acc += w
        self.setAutoFillBackground(False)
        self._bgpm = None
        self._bgkey = None

    def start(self):
        self._clock.start()
        self._timer.start()

    # ------------------------------------------------------------------
    def _tick(self):
        el = self._clock.elapsed() / 1000.0
        raw = min(1.0, el / max(1.0, self.duration - 0.55))
        # ease so the bar feels organic rather than linear
        self._progress = raw * raw * (3 - 2 * raw) * 0.35 + raw * 0.65
        for i, b in enumerate(self._bounds):
            if self._progress >= b and i > self._stage:
                self._stage = i
                self._status = STAGES[i][0]
                try:
                    STAGES[i][2]()
                except Exception:
                    pass
        if raw >= 1.0 and not self._ending:
            self._ending = True
            self._end_t = el
        if self._ending:
            self._fade_out = min(1.0, (el - self._end_t) / 0.55)
            if self._fade_out >= 1.0:
                self._timer.stop()
                self.finished.emit(el)
        self.update(self._dynamic_region())

    def _dynamic_region(self):
        """Only the centre (halo / logo / bar / status) and the footer change from frame to frame."""
        W, H = self.width(), self.height()
        half = int(min(W, H) * 0.20 * 1.02 * 1.3) + 8
        hw = max(half, 280)
        centre = QRect(W // 2 - hw, H // 2 - half - 40, 2 * hw, 2 * half + 170)
        return QRegion(centre).united(QRegion(QRect(0, H - 48, W, 32)))

    def _background(self):
        W, H = self.width(), self.height()
        if self._bgkey != (W, H):
            pm = QPixmap(W, H)
            q = QPainter(pm)
            q.fillRect(pm.rect(), QColor("#FFFFFF"))
            g = QRadialGradient(W / 2, H / 2, max(W, H) * 0.7)
            g.setColorAt(0, QColor(255, 255, 255, 0))
            g.setColorAt(1, QColor(220, 230, 248, 110))
            q.fillRect(pm.rect(), g)
            q.end()
            self._bgpm, self._bgkey = pm, (W, H)
        return self._bgpm

    # ------------------------------------------------------------------
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        W, H = self.width(), self.height()
        el = self._clock.elapsed() / 1000.0 if self._clock.isValid() else 0

        p.setClipRegion(e.region())
        p.drawPixmap(0, 0, self._background())

        # logo reveal: fade + rise + gentle breathing
        reveal = min(1.0, el / 1.1)
        ease = 1 - (1 - reveal) ** 3
        breathe = 1.0 + 0.018 * math.sin(el * 2.2)
        size = min(W, H) * 0.20 * breathe * (0.92 + 0.08 * ease)
        cx, cy = W / 2, H / 2 - size * 0.18 + (1 - ease) * 18
        # soft pulsing halo
        halo = QRadialGradient(cx, cy, size * 1.25)
        a = int(46 * ease * (0.6 + 0.4 * math.sin(el * 2.2)))
        halo.setColorAt(0, QColor(47, 107, 255, a))
        halo.setColorAt(1, QColor(47, 107, 255, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QRectF(cx - size * 1.25, cy - size * 1.25, size * 2.5, size * 2.5))
        p.setOpacity(ease * (1 - self._fade_out))
        p.drawPixmap(QRectF(cx - size / 2, cy - size / 2, size, size), self._logo, QRectF(self._logo.rect()))

        # progress pill
        bw, bh = min(260.0, W * 0.5), 5.0
        bx, by = W / 2 - bw / 2, cy + size / 2 + size * 0.28
        p.setOpacity(min(1.0, max(0.0, (el - 0.5) / 0.8)) * (1 - self._fade_out))
        p.setBrush(QColor("#E3EAF5"))
        p.drawRoundedRect(QRectF(bx, by, bw, bh), bh / 2, bh / 2)
        fill = QLinearGradient(bx, 0, bx + bw, 0)
        fill.setColorAt(0, QColor("#2F6BFF"))
        fill.setColorAt(1, QColor(NAVY))
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(bx, by, max(bh, bw * self._progress), bh), bh / 2, bh / 2)

        # status line
        p.setPen(QColor("#6B7A90"))
        p.setFont(font(9.5))
        p.drawText(QRectF(0, by + 16, W, 24), Qt.AlignmentFlag.AlignCenter, self._status)
        p.setOpacity(0.55 * (1 - self._fade_out))
        p.setFont(font(8.5))
        p.drawText(QRectF(0, H - 44, W, 24), Qt.AlignmentFlag.AlignCenter, f"{OS_NAME}  ·  v{theme.OS_VERSION}")
