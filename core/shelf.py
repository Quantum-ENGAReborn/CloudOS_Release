"""ChromeOS-style shelf (taskbar) + the lightweight "ghost" used for window animations."""
import math
import time
from PyQt6.QtCore import Qt, QTimer, QRect, QRectF, QPointF, QVariantAnimation, QEasingCurve
from PyQt6.QtGui import QColor, QPainter, QPen, QRegion, QFontMetrics
from PyQt6.QtWidgets import QWidget, QMenu
from . import theme
from .theme import font, logo_pixmap
from .sysinfo import Status
from PyQt6.QtCore import QEvent
from PyQt6.QtGui import QPainterPath
from PyQt6.QtWidgets import QSlider, QApplication
from .inapp import QMenu
from .icons import draw_tile
from apps import APPS, BY_ID


# =============================================================================== ghost
class Ghost(QWidget):
    """A snapshot of a window that is moved / scaled / faded instead of the real (heavy) widget tree."""

    def __init__(self, desktop, pm, start, end, a0, a1, ms, curve, done):
        super().__init__(desktop)
        self.d, self.pm, self.s, self.e, self.a0, self.a1, self.done = desktop, pm, QRect(start), QRect(end), a0, a1, done
        self._finished = False
        self._op = a0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(self.s)
        self.show()
        self.raise_()
        desktop.anim_begin()
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(ms)
        self._anim.setEasingCurve(curve)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._step)
        self._anim.finished.connect(self.finish)
        self._anim.start()

    def _step(self, v):
        v = float(v)
        s, e = self.s, self.e
        self.setGeometry(int(s.x() + (e.x() - s.x()) * v), int(s.y() + (e.y() - s.y()) * v),
                         max(8, int(s.width() + (e.width() - s.width()) * v)),
                         max(8, int(s.height() + (e.height() - s.height()) * v)))
        self._op = self.a0 + (self.a1 - self.a0) * v
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setOpacity(max(0.0, min(1.0, self._op)))
        p.drawPixmap(self.rect(), self.pm)

    def finish(self):
        if self._finished:
            return
        self._finished = True
        self._anim.stop()
        self.hide()
        try:
            if self.done:
                self.done()
        except Exception:
            import traceback
            traceback.print_exc()
        finally:
            self.d.anim_end()
            self.deleteLater()



# =============================================================================== tray glyphs
def draw_wifi(p, c, kind, signal, col):
    """Wi-Fi fan with `signal` 0-100 lighting up the arcs; a plug-ish dot for wired; a slash when offline."""
    p.save()
    p.setBrush(Qt.BrushStyle.NoBrush)
    bars = 0 if kind == "offline" else (4 if kind == "wired" else 1 + int(min(99, signal) / 25))
    lit = max(0, min(3, bars - 1))
    for i in range(3):
        r = 4.5 + i * 4.2
        c2 = QColor(col)
        c2.setAlpha(255 if i < lit or (kind == "wired") else 70)
        p.setPen(QPen(c2, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(c.x() - r, c.y() + 4 - r, 2 * r, 2 * r), 45 * 16, 90 * 16)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(col) if kind != "offline" else QColor(col.red(), col.green(), col.blue(), 80))
    p.drawEllipse(QPointF(c.x(), c.y() + 4), 1.7, 1.7)
    if kind == "offline":
        p.setPen(QPen(QColor("#F28A2E"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(c.x() - 7, c.y() - 6), QPointF(c.x() + 7, c.y() + 8))
    p.restore()


def draw_speaker(p, c, level, muted, col):
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(col)
    path = QPainterPath()
    path.moveTo(c.x() - 7, c.y() - 3)
    path.lineTo(c.x() - 3.5, c.y() - 3)
    path.lineTo(c.x() + 1, c.y() - 7)
    path.lineTo(c.x() + 1, c.y() + 7)
    path.lineTo(c.x() - 3.5, c.y() + 3)
    path.lineTo(c.x() - 7, c.y() + 3)
    path.closeSubpath()
    p.drawPath(path)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(col, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    if muted or level <= 0:
        p.drawLine(QPointF(c.x() + 4, c.y() - 3), QPointF(c.x() + 9, c.y() + 3))
        p.drawLine(QPointF(c.x() + 9, c.y() - 3), QPointF(c.x() + 4, c.y() + 3))
    else:
        for i, r in enumerate((3.5, 6.5)):
            if level > (15 if i == 0 else 55):
                p.drawArc(QRectF(c.x() + 1 - r, c.y() - r, 2 * r, 2 * r), -45 * 16, 90 * 16)
    p.restore()


def draw_battery(p, r, pct, charging, col):
    """Battery outline whose inner fill width follows `pct`; green when charging, amber/red when low."""
    p.save()
    body = QRectF(r.left(), r.center().y() - 6, r.width() - 3, 12)
    p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 200), 1.3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(body, 3, 3)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(col.red(), col.green(), col.blue(), 200))
    p.drawRoundedRect(QRectF(body.right() + 1, r.center().y() - 2.5, 2, 5), 1, 1)
    fill = QColor("#34D399") if charging else (QColor("#EF4444") if pct <= 15 else QColor("#F5B83D") if pct <= 30 else col)
    inner = body.adjusted(2, 2, -2, -2)
    w = max(1.5, inner.width() * max(0, min(100, pct)) / 100)
    p.setBrush(fill)
    p.drawRoundedRect(QRectF(inner.left(), inner.top(), w, inner.height()), 1.5, 1.5)
    if charging:
        bolt = QPainterPath()
        cx, cy = body.center().x(), body.center().y()
        for i, (x, y) in enumerate([(1.5, -5), (-2.5, 0.5), (0, 0.5), (-1.5, 5), (2.5, -0.5), (0, -0.5)]):
            (bolt.moveTo if i == 0 else bolt.lineTo)(cx + x, cy + y)
        bolt.closeSubpath()
        p.setBrush(QColor(8, 18, 44, 230))
        p.drawPath(bolt)
    p.restore()


class QuickPanel(QWidget):
    """Volume slider + Wi-Fi and battery details, opened from the tray. Drawn by CloudOS (no native widgets)."""

    def __init__(self, desktop):
        super().__init__(desktop)
        self.d = desktop
        self.hide()
        self.setFixedWidth(300)
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(0, 100)
        self.slider.valueChanged.connect(self._vol)
        self.slider.setStyleSheet(
            "QSlider::groove:horizontal{height:6px;border-radius:3px;background:rgba(255,255,255,45);}"
            "QSlider::sub-page:horizontal{border-radius:3px;background:#5B8DFF;}"
            "QSlider::handle:horizontal{width:16px;height:16px;margin:-5px 0;border-radius:8px;background:white;}")
        self.slider.setGeometry(50, 52, 200, 24)
        self.setFixedHeight(150)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, False)

    def _vol(self, v):
        cfg = self.d.ctx.cfg
        cfg.set("master_volume", v)
        if v > 0 and cfg["muted"]:
            cfg.set("muted", False)
        self.update()
        self.d.shelf.update()

    def toggle(self, anchor):
        if self.isVisible():
            self.hide()
            return
        cfg = self.d.ctx.cfg
        self.slider.blockSignals(True)
        self.slider.setValue(int(cfg["master_volume"]))
        self.slider.blockSignals(False)
        x = max(8, min(self.d.width() - self.width() - 8, int(anchor.right()) - self.width()))
        y = int(self.d.shelf.y() + anchor.top()) - self.height() - 8
        self.move(x, y)
        self.raise_()
        self.show()
        QApplication.instance().installEventFilter(self)

    def hideEvent(self, e):
        try:
            QApplication.instance().removeEventFilter(self)
        except Exception:
            pass
        super().hideEvent(e)

    def eventFilter(self, o, ev):
        if ev.type() == QEvent.Type.MouseButtonPress and self.isVisible():
            w = o if isinstance(o, QWidget) else None
            if w is not None and not (w is self or self.isAncestorOf(w) or w is self.d.shelf):
                self.hide()
        return False

    def mousePressEvent(self, e):
        if QRectF(16, 46, 30, 36).contains(e.position()):          # speaker icon = mute toggle
            cfg = self.d.ctx.cfg
            cfg.set("muted", not cfg["muted"])
            self.update()
            self.d.shelf.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.setBrush(QColor(8, 18, 44, 238))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 18, 18)
        cfg = self.d.ctx.cfg
        st = self.d.shelf.status
        white = QColor("white")
        p.setPen(white)
        p.setFont(font(10, 700))
        p.drawText(QRectF(18, 10, 200, 24), Qt.AlignmentFlag.AlignVCenter, "Sound")
        draw_speaker(p, QPointF(31, 64), cfg["master_volume"], cfg["muted"], white)
        p.setFont(font(9.5, 600))
        p.setPen(QColor(255, 255, 255, 220))
        p.drawText(QRectF(254, 52, 36, 24), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   "0" if cfg["muted"] else str(int(cfg["master_volume"])))
        p.setPen(QColor(255, 255, 255, 40))
        p.drawLine(16, 92, self.width() - 16, 92)
        w = st.wifi
        draw_wifi(p, QPointF(31, 116), w["kind"], w["signal"], white)
        p.setPen(white)
        p.setFont(font(9.5, 600))
        if w["kind"] == "wifi":
            line1 = w["ssid"] or "Wi-Fi"
            line2 = f"Connected · signal {w['signal']}%"
        elif w["kind"] == "wired":
            line1, line2 = "Wired network", "Connected"
        else:
            line1, line2 = "No network", "Not connected"
        p.drawText(QRectF(54, 98, 160, 18), Qt.AlignmentFlag.AlignVCenter, line1)
        p.setPen(QColor(255, 255, 255, 160))
        p.setFont(font(8.5, 500))
        p.drawText(QRectF(54, 114, 170, 16), Qt.AlignmentFlag.AlignVCenter, line2)
        if st.battery:
            pct, chg = st.battery
            draw_battery(p, QRectF(222, 110, 30, 14), pct, chg, white)
            p.setPen(white)
            p.setFont(font(9.5, 700))
            p.drawText(QRectF(254, 106, 40, 22), Qt.AlignmentFlag.AlignVCenter, f"{pct}%")

# =============================================================================== shelf
class Shelf(QWidget):
    GAP = 6

    def __init__(self, desktop):
        super().__init__(desktop)
        self.d = desktop
        self.setMouseTracking(True)
        self._logo = logo_pixmap(22, "#FFFFFF")
        self.items = []          # [{key, kind, name, rect}]
        self._hover = None       # key, "launcher", "net", "power" or None
        self._bounce = {}
        self._hit = {}
        self._pill = QRectF()
        self._tray = QRectF()
        self.icon = 42
        self.refresh_size()
        self._bt = QTimer(self)
        self._bt.setInterval(16)
        self._bt.timeout.connect(self._bounce_step)
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._tick)
        self._clock.start()
        self._last_minute = ""
        self.status = Status()
        self.panel = QuickPanel(desktop)
        self._st = QTimer(self)
        self._st.setInterval(5000)
        self._st.timeout.connect(self._status_tick)
        self._st.start()
        QTimer.singleShot(300, self._status_tick)
        desktop.ctx.cfg.changed.connect(lambda k: self.update(self._tray.toAlignedRect()) if k in ("master_volume", "muted") else None)

    def panel_open(self):
        return self.panel.isVisible()

    def _status_tick(self):
        old = (self.status.battery, dict(self.status.wifi))
        self.status.refresh()
        if (self.status.battery, self.status.wifi) != old:
            self.relayout()
            if self.panel.isVisible():
                self.panel.update()

    # ---------------------------------------------------------------- sizing / items
    def refresh_size(self):
        self.icon = max(32, min(52, int(int(self.d.ctx.cfg["dock_size"]) * 0.78)))
        self.setFixedHeight(self.icon + 16 + 14)

    def key_for(self, win):
        return win.app_id or f"icon:{win.icon}"

    def _build_items(self):
        items, seen = [], set()
        for a in APPS:
            if a["dock"]:
                items.append({"key": a["id"], "kind": a["id"], "name": a["name"]})
                seen.add(a["id"])
        for w in self.d.windows:
            k = self.key_for(w)
            if k in seen:
                continue
            seen.add(k)
            if k in BY_ID:
                items.append({"key": k, "kind": k, "name": BY_ID[k]["name"]})
            else:
                items.append({"key": k, "kind": w.icon or "opa", "name": w.title})
        self.items = items

    def relayout(self):
        self._build_items()
        W, H = self.width(), self.height()
        ph = self.icon + 16
        y = H - ph - 6
        n = len(self.items)
        lw = ph - 12                                   # launcher circle
        total = 10 + lw + 10 + n * self.icon + max(0, n - 1) * self.GAP + 10
        x0 = (W - total) / 2
        self._pill = QRectF(x0, y, total, ph)
        self._hit = {"launcher": QRectF(x0 + 10, y + 6, lw, lw)}
        x = x0 + 10 + lw + 10
        for it in self.items:
            it["rect"] = QRectF(x, y + 8, self.icon, self.icon)
            x += self.icon + self.GAP
        # tray (wi-fi, volume, battery | clock | power)
        fm = QFontMetrics(font(9.5, 600))
        time_w = fm.horizontalAdvance("00:00 PM") + 4
        bat = self.status.battery
        batt_w = 30 + 6 + fm.horizontalAdvance("100%") if bat else 0
        gw = 22 + 8 + 22 + (8 + batt_w if bat else 0)
        tw = 14 + gw + 14 + time_w + 14 + 24 + 12
        th = 46
        ty = H - th - 12
        self._tray = QRectF(W - tw - 12, ty, tw, th)
        tx = self._tray.left() + 14
        self._hit["net"] = QRectF(tx - 6, ty, gw + 12, th)       # the whole status group
        self._grp = QRectF(tx, ty, gw, th)
        tx += gw + 14
        self._hit["clock"] = QRectF(tx, ty, time_w, th)
        tx += time_w + 14
        self._hit["power"] = QRectF(tx - 6, ty, 24 + 18, th)
        reg = QRegion(self._pill.toAlignedRect()).united(QRegion(self._tray.toAlignedRect()))
        self.setMask(reg)
        self.update()

    def minimize_target(self, win):
        k = self.key_for(win)
        for it in self.items:
            if it["key"] == k and "rect" in it:
                r = it["rect"].toAlignedRect()
                return QRect(self.x() + r.x(), self.y() + r.y(), r.width(), r.height())
        return QRect(self.d.width() // 2 - 20, self.d.height() - 50, 40, 40)

    def resizeEvent(self, e):
        self.relayout()

    # ---------------------------------------------------------------- animation / time
    def bounce(self, key):
        self._bounce[key] = 0.001
        if not self._bt.isActive():
            self._bt.start()

    def _bounce_step(self):
        for k in list(self._bounce):
            self._bounce[k] += 0.04
            if self._bounce[k] >= 1:
                del self._bounce[k]
        if not self._bounce:
            self._bt.stop()
        self.update(self._pill.toAlignedRect().adjusted(-4, -30, 4, 4))

    def _tick(self):
        m = time.strftime("%H:%M")
        if m != self._last_minute:
            self._last_minute = m
            self.update(self._tray.toAlignedRect())

    # ---------------------------------------------------------------- painting
    def _glass(self, p, r, radius):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(8, 18, 44, 205))
        p.drawRoundedRect(r, radius, radius)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), radius, radius)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pr = self._pill
        self._glass(p, pr, pr.height() / 2)
        # launcher button
        lr = self._hit["launcher"]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 70 if self._hover == "launcher" else 36))
        p.drawEllipse(lr)
        c = lr.center()
        p.drawPixmap(QPointF(c.x() - self._logo.width() / self._logo.devicePixelRatio() / 2,
                             c.y() - self._logo.height() / self._logo.devicePixelRatio() / 2), self._logo)
        # divider
        dx = lr.right() + 5
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawLine(QPointF(dx, pr.top() + 14), QPointF(dx, pr.bottom() - 14))
        running = {}
        for w in self.d.windows:
            running.setdefault(self.key_for(w), []).append(w)
        for it in self.items:
            r = it["rect"]
            wins = running.get(it["key"], [])
            if self._hover == it["key"]:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 38))
                p.drawRoundedRect(r.adjusted(-4, -4, 4, 4), 12, 12)
            b = self._bounce.get(it["key"])
            dy = -abs(math.sin(b * math.pi * 2.2)) * 14 * (1 - b) if b else 0
            draw_tile(p, it["kind"], r.translated(0, dy))
            if wins:
                active = any(w is self.d.active_window and not w.is_min for w in wins)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 245 if active else 150))
                if active:
                    p.drawRoundedRect(QRectF(r.center().x() - 8, pr.bottom() - 6, 16, 3.5), 1.75, 1.75)
                else:
                    p.drawEllipse(QPointF(r.center().x(), pr.bottom() - 4.5), 2.2, 2.2)
        # ---- tray
        tr = self._tray
        self._glass(p, tr, tr.height() / 2)
        g = self._grp
        if self._hover == "net":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 34))
            p.drawRoundedRect(self._hit["net"].adjusted(0, 6, 0, -6), 14, 14)
        white = QColor(255, 255, 255, 235)
        cy = tr.center().y()
        w = self.status.wifi
        draw_wifi(p, QPointF(g.left() + 11, cy + 2.8), w["kind"], w["signal"], white)
        cfg = self.d.ctx.cfg
        draw_speaker(p, QPointF(g.left() + 22 + 8 + 9, cy), cfg["master_volume"], cfg["muted"], white)
        if self.status.battery:
            pct, chg = self.status.battery
            bx = g.left() + 22 + 8 + 22 + 8
            draw_battery(p, QRectF(bx, cy - 7, 30, 14), pct, chg, white)
            p.setPen(white)
            p.setFont(font(9.5, 600))
            p.drawText(QRectF(bx + 36, tr.top(), 44, tr.height()), Qt.AlignmentFlag.AlignVCenter, f"{pct}%")
        cr = self._hit["clock"]
        h24 = self.d.ctx.cfg["clock_24h"]
        tm = time.strftime("%H:%M") if h24 else time.strftime("%I:%M %p").lstrip("0")
        p.setPen(QColor("white"))
        p.setFont(font(10, 700))
        p.drawText(QRectF(cr.left(), tr.top() + 6, cr.width(), 18), Qt.AlignmentFlag.AlignCenter, tm)
        p.setPen(QColor(255, 255, 255, 170))
        p.setFont(font(8.5, 500))
        p.drawText(QRectF(cr.left(), tr.top() + 23, cr.width(), 16), Qt.AlignmentFlag.AlignCenter, time.strftime("%a, %b %d"))
        # power glyph
        pw = self._hit["power"]
        pc = QPointF(pw.left() + 6 + 12, tr.center().y())
        if self._hover == "power":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 40))
            p.drawEllipse(pc, 14, 14)
        p.setPen(QPen(QColor("white"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(pc.x() - 6.5, pc.y() - 6, 13, 13), 120 * 16, -300 * 16)
        p.drawLine(QPointF(pc.x(), pc.y() - 7.5), QPointF(pc.x(), pc.y() - 1))

    # ---------------------------------------------------------------- input
    def _at(self, pos):
        pt = QPointF(pos)
        for k in ("launcher", "net", "power"):
            if self._hit.get(k) and self._hit[k].contains(pt):
                return k
        for it in self.items:
            if it["rect"].adjusted(-3, -8, 3, 8).contains(pt):
                return it["key"]
        return None

    def mouseMoveEvent(self, e):
        h = self._at(e.position())
        if h != self._hover:
            self._hover = h
            tip = ""
            for it in self.items:
                if it["key"] == h:
                    tip = it["name"]
            self.setToolTip(tip or {"launcher": "Launcher", "net": "Sound, Wi-Fi & battery", "power": "Power"}.get(h, ""))
            self.update()

    def wheelEvent(self, e):
        if self._at(e.position()) == "net":
            cfg = self.d.ctx.cfg
            step = 5 if e.angleDelta().y() > 0 else -5
            cfg.set("master_volume", max(0, min(100, int(cfg["master_volume"]) + step)))
            if cfg["muted"] and step > 0:
                cfg.set("muted", False)
            if self.panel.isVisible():
                self.panel.slider.blockSignals(True)
                self.panel.slider.setValue(int(cfg["master_volume"]))
                self.panel.slider.blockSignals(False)
                self.panel.update()

    def leaveEvent(self, e):
        self._hover = None
        self.update()

    def mousePressEvent(self, e):
        h = self._at(e.position())
        if h is None:
            return
        if e.button() == Qt.MouseButton.RightButton and h not in ("launcher", "net", "power"):
            self._context(h, e.globalPosition().toPoint())
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if h == "launcher":
            self.d.toggle_launcher()
        elif h == "net":
            self.panel.toggle(self._hit["net"])
        elif h == "power":
            self.d.power_menu(self.mapToGlobal(QRect(self._hit["power"].toAlignedRect()).topRight()))
        else:
            self.d.shelf_click(h)

    def _context(self, key, gpos):
        mine = [w for w in self.d.windows if self.key_for(w) == key]
        m = QMenu(self)
        new = m.addAction("New window") if key in BY_ID else None
        close = m.addAction("Close all windows")
        close.setEnabled(bool(mine))
        act = m.exec(gpos)
        if act is None:
            return
        if act == new:
            self.d.launch(key, force_new=True)
        elif act == close:
            for w in mine:
                w.close_window()
