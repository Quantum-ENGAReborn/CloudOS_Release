"""Fluid animated wallpapers: soft drifting colour blobs, rendered at low-res and smooth-upscaled
so they read as liquid light and stay cheap on a software renderer."""
import math
import time
from PyQt6.QtCore import Qt, QTimer, QElapsedTimer, QRectF, QPointF
from PyQt6.QtGui import QColor, QImage, QPainter, QRadialGradient, QLinearGradient, QPixmap
from PyQt6.QtWidgets import QWidget

# base colour, then blobs (colour, size, speed-x, speed-y, phase)
PRESETS = {
    "Aurora": ("#06173A", [("#2F6BFF", .70, .11, .17, 0.0), ("#7B5CFF", .62, .15, .09, 1.7),
                           ("#10B5D8", .58, .13, .19, 3.1), ("#F0508C", .42, .08, .14, 4.6),
                           ("#2F6BFF", .50, .17, .12, 5.4)]),
    "Ocean": ("#02213F", [("#0EA5E9", .72, .10, .14, 0.4), ("#06B6D4", .60, .16, .10, 2.0),
                          ("#1D4ED8", .66, .12, .18, 3.6), ("#34D399", .38, .09, .15, 5.0)]),
    "Sunset": ("#2B0F3A", [("#F0508C", .70, .12, .15, 0.2), ("#F28A2E", .64, .14, .11, 1.9),
                           ("#7B5CFF", .62, .10, .17, 3.3), ("#FFC857", .36, .16, .13, 4.8)]),
    "Graphite": ("#0E1420", [("#3B4A66", .72, .10, .13, 0.0), ("#1F6FEB", .46, .15, .10, 2.2),
                             ("#5D6B84", .64, .12, .16, 3.8)]),
    "Forest": ("#04201C", [("#10B981", .68, .11, .14, 0.8), ("#0EA5A5", .62, .15, .10, 2.6),
                           ("#65A30D", .46, .12, .17, 4.2), ("#2F6BFF", .36, .09, .12, 5.6)]),
    "Daylight": ("#EAF1FF", [("#9CC0FF", .70, .10, .14, 0.0), ("#C8B8FF", .62, .14, .10, 1.8),
                             ("#A8EAF5", .60, .12, .17, 3.4), ("#FFC9DC", .42, .09, .13, 4.9),
                             ("#FFFFFF", .50, .16, .11, 2.6)]),
}


def render_fluid(img: QImage, preset: str, t: float):
    base, blobs = PRESETS.get(preset, PRESETS["Aurora"])
    img.fill(QColor(base))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    W, H = img.width(), img.height()
    for color, size, sx, sy, ph in blobs:
        cx = W * (0.5 + 0.42 * math.sin(t * sx + ph) * math.cos(t * sy * 0.7 + ph * 0.6))
        cy = H * (0.5 + 0.42 * math.cos(t * sy + ph * 1.3) * math.sin(t * sx * 0.8 + ph))
        r = max(W, H) * size * (0.9 + 0.12 * math.sin(t * 0.35 + ph))
        g = QRadialGradient(QPointF(cx, cy), r)
        c = QColor(color)
        c.setAlpha(210)
        g.setColorAt(0.0, c)
        c.setAlpha(110)
        g.setColorAt(0.5, c)
        c.setAlpha(0)
        g.setColorAt(1.0, c)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(cx, cy), r, r)
    p.end()


class FluidBackground(QWidget):
    """Animated fluid preset.

    The blobs are rendered into a small cached image on a timer tick only; paint events just blit the part of
    that cache that was asked for. `exposed_fn` (optional) returns the region not hidden behind opaque windows, so
    a tick only repaints what is visible. `set_paused(True)` freezes it (used while dragging / animating windows).
    """

    def __init__(self, preset="Aurora", parent=None, fps=20, scale=10):
        super().__init__(parent)
        self.preset = preset
        self._scale = scale
        self._img = None
        self._t = 20.0
        self._last = QElapsedTimer()
        self._paused = False
        self._cost = 0.0
        self.exposed_fn = None
        self._timer = QTimer(self)
        self._timer.setInterval(int(1000 / fps))
        self._timer.timeout.connect(self._tick)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    # ---- control
    def set_preset(self, name):
        self.preset = name
        self._render()
        self.update()

    def set_paused(self, on):
        self._paused = on
        if not on:
            self._last.restart()

    def set_animated(self, on):
        self._animated = on
        if on and self.isVisible():
            self._last.restart()
            self._timer.start()
        elif not on:
            self._timer.stop()
        self.update()

    _animated = True

    def showEvent(self, e):
        super().showEvent(e)
        if self._animated and not self._timer.isActive():
            self._last.restart()
            self._timer.start()

    def hideEvent(self, e):
        self._timer.stop()
        super().hideEvent(e)

    # ---- rendering
    def _render(self):
        w = max(8, self.width() // self._scale)
        h = max(8, self.height() // self._scale)
        if self._img is None or self._img.width() != w or self._img.height() != h:
            self._img = QImage(w, h, QImage.Format.Format_RGB32)
        render_fluid(self._img, self.preset, self._t)

    def _tick(self):
        if self._paused:
            return
        reg = self.exposed_fn() if self.exposed_fn is not None else None
        if reg is not None and reg.isEmpty():          # fully covered by windows: don't render at all
            self._last.restart()
            return
        t0 = time.perf_counter()
        dt = self._last.restart() / 1000.0 if self._last.isValid() else 0.04
        self._t += min(dt, 0.25)
        self._render()
        if reg is not None:
            self.update(reg)
        else:
            self.update()
        # adaptive quality: if frames are costly (integrated GPU / slow CPU) drop the frame rate, then the resolution
        cost = (time.perf_counter() - t0) * 1000
        self._cost = self._cost * 0.8 + cost * 0.2
        if self._cost > 9 and self._timer.interval() < 80:
            self._timer.setInterval(min(80, self._timer.interval() + 8))
            self._cost = 4
        elif self._cost > 9 and self._scale < 16:
            self._scale += 2
            self._img = None
            self._cost = 4

    def paintEvent(self, e):
        w, h = max(8, self.width() // self._scale), max(8, self.height() // self._scale)
        if self._img is None or self._img.width() != w or self._img.height() != h:
            self._render()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        sx, sy = self._img.width() / max(1, self.width()), self._img.height() / max(1, self.height())
        r = e.rect()
        src = QRectF(r.x() * sx, r.y() * sy, r.width() * sx, r.height() * sy)
        p.drawImage(QRectF(r), self._img, src)


def preset_thumbnail(name: str, w=160, h=100) -> QPixmap:
    img = QImage(w // 2, h // 2, QImage.Format.Format_RGB32)
    render_fluid(img, name, 26.0)
    return QPixmap.fromImage(img.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation))


class Wallpaper(FluidBackground):
    """Desktop wallpaper: fluid preset, picture or solid colour — driven by config."""

    def __init__(self, cfg, parent=None):
        super().__init__(cfg["wallpaper"]["preset"], parent)
        self.cfg = cfg
        self._pix = None
        self._scaled = None
        self._scaled_key = None
        self.apply()
        cfg.changed.connect(lambda k: self.apply() if k == "wallpaper" else None)

    def apply(self):
        wp = self.cfg["wallpaper"]
        self.mode = wp["mode"]
        self.preset = wp.get("preset", "Aurora")
        self._pix = None
        self._scaled_key = None
        if self.mode == "image":
            pm = QPixmap(wp.get("image", ""))
            self._pix = pm if not pm.isNull() else None
            if self._pix is None:
                self.mode = "preset"
        self.set_animated(self.mode == "preset" and wp.get("animated", True))
        self.update()

    def paintEvent(self, e):
        if self.mode == "preset":
            return super().paintEvent(e)
        p = QPainter(self)
        p.setClipRect(e.rect())
        if self.mode == "image" and self._pix:
            key = (self.width(), self.height())
            if self._scaled_key != key:
                self._scaled = self._pix.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                Qt.TransformationMode.SmoothTransformation)
                self._scaled_key = key
            s = self._scaled
            p.drawPixmap((self.width() - s.width()) // 2, (self.height() - s.height()) // 2, s)
        else:
            c = QColor(self.cfg["wallpaper"].get("color", "#012652"))
            g = QLinearGradient(0, 0, self.width(), self.height())
            g.setColorAt(0, c.lighter(130))
            g.setColorAt(1, c.darker(150))
            p.fillRect(self.rect(), g)

    def paint_static_if_needed(self):
        pass
