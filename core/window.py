"""OSWindow: frameless rounded window with Windows-style caption buttons.

Performance notes
* The drop shadow is rendered once per size and cached (it used to be re-drawn on every repaint).
* Open / close / minimise / maximise animate a *snapshot* of the window (a "ghost") instead of live-resizing
  the real widget tree every frame, so they stay smooth even for heavy windows.
* While a window is dragged or animated the animated wallpaper is paused.
"""
import traceback
from PyQt6.QtCore import Qt, QRect, QRectF, QPoint, QPointF, QLineF, QEasingCurve, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QRegion, QPolygonF
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QSizePolicy
from . import theme
from .icons import tile_pixmap

MARGIN = 16          # transparent margin that holds the shadow
RADIUS = 12
TITLE_H = 38
BTN_W = 46
MIN_W, MIN_H = 360, 240


class CaptionButton(QWidget):
    """Windows-style minimise / maximise(restore) / close button, drawn with the painter (no fonts)."""
    clicked = pyqtSignal()

    def __init__(self, kind, win):
        super().__init__()
        self.kind, self.win = kind, win
        self.hover = self.down = False
        self.setFixedSize(BTN_W, TITLE_H)
        self.setMouseTracking(True)

    def enterEvent(self, e):
        self.hover = True
        self.update()

    def leaveEvent(self, e):
        self.hover = self.down = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.down = True
            self.update()

    def mouseReleaseEvent(self, e):
        was, self.down = self.down, False
        self.update()
        if was and e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        close = self.kind == "close"
        lit = self.hover or self.down
        if lit:
            if close:
                p.fillRect(self.rect(), QColor("#C42B1C" if self.down else "#E81123"))
            else:
                p.fillRect(self.rect(), QColor(255, 255, 255, 40 if self.down else 24) if theme.DARK else QColor(0, 0, 0, 28 if self.down else 16))
        fg = QColor("white") if (close and lit) else QColor(theme.pal.ink if self.win.active else "#8C99AE")
        p.setPen(QPen(fg, 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx, cy = self.width() / 2, self.height() / 2
        if self.kind == "min":
            p.drawLine(QLineF(cx - 5, cy + 0.5, cx + 5, cy + 0.5))
        elif self.kind == "max":
            if self.win.is_max:      # "restore" glyph: two overlapping squares
                p.drawRect(QRectF(cx - 5, cy - 2, 7.5, 7.5))
                p.drawPolyline(QPolygonF([QPointF(cx - 2.5, cy - 2), QPointF(cx - 2.5, cy - 5), QPointF(cx + 5, cy - 5),
                                          QPointF(cx + 5, cy + 2.5), QPointF(cx + 2.5, cy + 2.5)]))
            else:
                p.drawRect(QRectF(cx - 5, cy - 5, 10, 10))
        else:
            p.drawLine(QLineF(cx - 5, cy - 5, cx + 5, cy + 5))
            p.drawLine(QLineF(cx + 5, cy - 5, cx - 5, cy + 5))


class TitleBar(QWidget):
    def __init__(self, win, title, icon):
        super().__init__()
        self.win = win
        self.setFixedHeight(TITLE_H)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 0, 0, 0)
        h.setSpacing(8)
        self.ic = QLabel()
        if icon:
            self.ic.setPixmap(tile_pixmap(icon, 18))
            self.ic.setFixedSize(18, 18)
            h.addWidget(self.ic)
        self.lbl = QLabel(title)
        self.lbl.setFont(theme.font(10, 600))
        self.lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl.setStyleSheet(f"color:{theme.INK};")
        h.addWidget(self.lbl, 1)
        self.min_b = CaptionButton("min", win)
        self.max_b = CaptionButton("max", win)
        self.close_b = CaptionButton("close", win)
        for b in (self.min_b, self.max_b, self.close_b):
            h.addWidget(b)
        self.min_b.clicked.connect(win.minimize)
        self.max_b.clicked.connect(win.toggle_maximize)
        self.close_b.clicked.connect(win.close_window)
        self._press = None
        self._off = QPoint()
        self._dragging = False

    def refresh(self):
        for b in (self.min_b, self.max_b, self.close_b):
            b.update()

    def set_active(self, on):
        self.refresh()
        self.lbl.setStyleSheet(f"color:{theme.INK if on else '#8C99AE'};")

    # ---- dragging
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = e.globalPosition().toPoint()
            self._off = self._press - self.win.pos()
            self._dragging = False
        self.win.desktop.focus_window(self.win)

    def mouseMoveEvent(self, e):
        if self._press is None:
            return
        g = e.globalPosition().toPoint()
        if not self._dragging:
            if (g - self._press).manhattanLength() < 4:
                return
            self._dragging = True
            self.win.desktop.anim_begin()
            if self.win.is_max:                       # drag a maximised window -> it un-maximises under the cursor
                self._off = self.win.drag_restore(g)
        self.win.move_clamped(g - self._off)

    def mouseReleaseEvent(self, e):
        if self._dragging:
            self._dragging = False
            self.win.desktop.anim_end()
            if e.globalPosition().toPoint().y() <= 2 and not self.win.is_max:   # fling to the top edge = maximise
                self.win.toggle_maximize()
        self._press = None

    def hideEvent(self, e):
        if self._dragging:                            # never leave the wallpaper paused
            self._dragging = False
            self.win.desktop.anim_end()
        super().hideEvent(e)

    def mouseDoubleClickEvent(self, e):
        self._press = None
        self.win.toggle_maximize()


class Edge(QWidget):
    """Invisible resize handle."""

    def __init__(self, win, mode):
        super().__init__(win)
        self.win, self.mode = win, mode
        self.setCursor({"r": Qt.CursorShape.SizeHorCursor, "b": Qt.CursorShape.SizeVerCursor,
                        "br": Qt.CursorShape.SizeFDiagCursor, "l": Qt.CursorShape.SizeHorCursor,
                        "bl": Qt.CursorShape.SizeBDiagCursor}[mode])
        self._start = None

    def mousePressEvent(self, e):
        self._start = (e.globalPosition().toPoint(), self.win.geometry())
        self.win.desktop.focus_window(self.win)
        self.win.desktop.anim_begin()

    def mouseMoveEvent(self, e):
        if not self._start:
            return
        d = e.globalPosition().toPoint() - self._start[0]
        g = QRect(self._start[1])
        if "r" in self.mode:
            g.setWidth(max(MIN_W + 2 * MARGIN, g.width() + d.x()))
        if "b" in self.mode:
            g.setHeight(max(MIN_H + 2 * MARGIN, g.height() + d.y()))
        if "l" in self.mode:
            nw = max(MIN_W + 2 * MARGIN, g.width() - d.x())
            g.setLeft(g.right() - nw + 1)
        self.win.setGeometry(g)

    def mouseReleaseEvent(self, e):
        if self._start:
            self._start = None
            self.win.desktop.anim_end()


class Rim(QWidget):
    """Anti-aliased hairline along the rounded outline. The window cut-out itself (QWidget.setMask) is 1-bit and
    therefore jagged; this thin stroke is drawn over the curve and hides the stair-steps."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 70 if self.win.active else 40) if theme.DARK else QColor(12, 30, 70, 175 if self.win.active else 120), 2.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        r = QRectF(self.rect()).adjusted(1.2, 1.2, -1.2, -1.2)
        p.drawRoundedRect(r, RADIUS - 1.2, RADIUS - 1.2)


class OSWindow(QWidget):
    closed = pyqtSignal(object)

    def __init__(self, desktop, content: QWidget, title: str, size=(900, 600), icon=None, on_close=None,
                 app_id=None, resizable=True):
        super().__init__(desktop)
        self.desktop = desktop
        self.content = content
        self.title = title
        self.icon = icon
        self.app_id = app_id
        self.on_close = on_close
        self.is_max = self.is_full = self.is_min = False
        self.active = False
        self._normal_geo = None
        self._restore_geo = None
        self._ghost = None
        self._closing = False
        self._sh = None
        self._sh_key = None
        self._mask_size = None
        self.m = MARGIN

        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        self.frame = QFrame()
        self.frame.setObjectName("winframe")
        self.frame.setStyleSheet("#winframe{background:white;}")
        self.outer.addWidget(self.frame)
        fl = QVBoxLayout(self.frame)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(0)
        self.titlebar = TitleBar(self, title, icon)
        fl.addWidget(self.titlebar)
        self.sep = QFrame()
        self.sep.setFixedHeight(1)
        self.sep.setStyleSheet(f"background:{theme.LINE};")
        fl.addWidget(self.sep)
        fl.addWidget(content, 1)
        self.rim = Rim(self)
        self.edges = [Edge(self, m) for m in ("r", "b", "br", "l", "bl")] if resizable else []
        self.resize(size[0] + 2 * MARGIN, size[1] + TITLE_H + 1 + 2 * MARGIN)
        self.setMinimumSize(MIN_W + 2 * MARGIN, MIN_H + 2 * MARGIN)

    # ------------------------------------------------------------------ painting
    def _make_shadow(self):
        from PyQt6.QtGui import QPixmap
        dpr = self.devicePixelRatioF()
        pm = QPixmap(int(self.width() * dpr), int(self.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(self.m, self.m, -self.m, -self.m)
        strength = 8 if self.active else 4
        for i in range(MARGIN, 0, -1):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, strength + 6) if theme.DARK else QColor(2, 12, 40, strength))
            p.drawRoundedRect(r.adjusted(-i, -i + 5, i, i + 5), RADIUS + i, RADIUS + i)
        p.setPen(QPen(QColor(0, 20, 60, 46 if self.active else 28), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)
        p.end()
        return pm

    def paintEvent(self, e):
        if self.is_max or self.is_full:
            return
        key = (self.width(), self.height(), self.active, theme.DARK)
        if self._sh_key != key:
            self._sh, self._sh_key = self._make_shadow(), key
        p = QPainter(self)
        p.setClipRect(e.rect())
        p.drawPixmap(0, 0, self._sh)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w, h, m = self.width(), self.height(), self.m
        if self.edges:
            on = not (self.is_max or self.is_full)
            r, b, br, l, bl = self.edges
            r.setGeometry(w - m - 4, m + 20, 10, h - 2 * m - 30)
            b.setGeometry(m + 20, h - m - 4, w - 2 * m - 40, 10)
            br.setGeometry(w - m - 14, h - m - 14, 22, 22)
            l.setGeometry(m - 6, m + 20, 10, h - 2 * m - 30)
            bl.setGeometry(m - 6, h - m - 14, 22, 22)
            for ed in self.edges:
                ed.setVisible(on)
                ed.raise_()
        self._update_mask()
        flat = self.is_max or self.is_full
        self.rim.setVisible(not flat)
        self.rim.setGeometry(m, m, w - 2 * m, h - 2 * m)
        self.rim.raise_()

    def _update_mask(self):
        """Rounded corners. Built from rects + 4 ellipses, which is far cheaper than a polygon region."""
        f = self.frame
        if self.is_max or self.is_full or f.width() < 40 or f.height() < 40:
            f.clearMask()
            self._mask_size = None
            return
        size = (f.width(), f.height())
        if size == self._mask_size:
            return
        self._mask_size = size
        w, h = size[0] - 2, size[1] - 2          # inset 1px: the rim stroke covers the 1-bit edge
        ox = oy = 1
        r, d = RADIUS - 1, 2 * (RADIUS - 1)
        reg = QRegion(ox + r, oy, w - d, h).united(QRegion(ox, oy + r, w, h - d))
        for x, y in ((0, 0), (w - d, 0), (0, h - d), (w - d, h - d)):
            reg = reg.united(QRegion(ox + x, oy + y, d, d, QRegion.RegionType.Ellipse))
        f.setMask(reg)

    # ------------------------------------------------------------------ state
    def set_active(self, on):
        if self.active != on:
            self.active = on
            self.titlebar.set_active(on)
            self.rim.update()
            self.update()

    def set_title(self, t):
        self.title = t
        self.titlebar.lbl.setText(t)

    def move_clamped(self, pos: QPoint):
        d = self.desktop
        x = max(-self.width() + 140 + self.m, min(d.width() - 140 - self.m, pos.x()))
        y = max(-self.m, min(d.height() - d.shelf_height() - TITLE_H - self.m, pos.y()))
        self.move(x, y)

    def _set_margin(self, m):
        self.m = m
        self.outer.setContentsMargins(m, m, m, m)
        self._sh_key = None
        self._mask_size = None
        self._update_mask()
        self.update()

    # ------------------------------------------------------------------ animation helpers
    def _can_animate(self):
        """Snapshots can't capture GPU/native surfaces (web pages, video), so those windows change instantly."""
        if not getattr(self.desktop, "animations", True):
            return False
        c = self.content
        return not (c.findChildren(QWebEngineView) or c.findChildren(QVideoWidget))

    @staticmethod
    def _scaled(r: QRect, k: float) -> QRect:
        dw, dh = int(r.width() * (1 - k) / 2), int(r.height() * (1 - k) / 2)
        return r.adjusted(dw, dh, -dw, -dh)

    def _settle(self):
        """Finish any animation in flight so a quick second click never leaves a stuck ghost."""
        g, self._ghost = self._ghost, None
        if g is not None:
            g.finish()

    def _after_show(self):
        self.show()
        if self.desktop.active_window is self:
            self.raise_()
        self.desktop._stack()

    def _animate(self, pm, start, end, a0, a1, ms, curve, done):
        self._ghost = self.desktop.animate_window(pm, start, end, a0, a1, ms, curve, done)

    # ------------------------------------------------------------------ open / min / max / close
    def open_animation(self, final: QRect):
        self.setGeometry(final)
        self.show()
        if not self._can_animate():
            return
        pm = self.grab()
        self.hide()
        self._animate(pm, self._scaled(final, 0.94), final, 0.0, 1.0, 160, QEasingCurve.Type.OutCubic, self._after_show)

    def minimize(self):
        if self.is_min:
            return
        self._settle()
        self.is_min = True
        self._restore_geo = self.geometry()
        self.desktop.after_window_change()
        if self._can_animate() and self.isVisible():
            pm = self.grab()
            self.hide()
            self._animate(pm, self._restore_geo, self.desktop.shelf.minimize_target(self), 1.0, 0.0, 180,
                          QEasingCurve.Type.InCubic, lambda: None)
        else:
            self.hide()

    def restore(self):
        if not self.is_min:
            return
        self._settle()
        self.is_min = False
        g = QRect(self._restore_geo)
        self.setGeometry(g)
        if self._can_animate():
            self.show()
            pm = self.grab()
            self.hide()
            self._animate(pm, self.desktop.shelf.minimize_target(self), g, 0.0, 1.0, 190,
                          QEasingCurve.Type.OutCubic, self._after_show)
        else:
            self.show()
            self.raise_()
        self.desktop.after_window_change()

    def toggle_maximize(self):
        if self.is_full:
            return self.set_fullscreen(False)
        self._settle()
        old = self.geometry()
        animate = self._can_animate() and self.isVisible()
        pm = self.grab() if animate else None
        if not self.is_max:
            self._normal_geo = old
            self.is_max = True
            self._set_margin(0)
            new = self.desktop.max_rect()
        else:
            self.is_max = False
            self._set_margin(MARGIN)
            new = QRect(self._normal_geo or QRect(80, 80, 900, 600))
        self.titlebar.refresh()
        self.setGeometry(new)
        if animate:
            self.hide()
            self._animate(pm, old, new, 1.0, 1.0, 180, QEasingCurve.Type.OutCubic, self._after_show)
        self.desktop.wallpaper_refresh()

    def drag_restore(self, gpos: QPoint) -> QPoint:
        """Called when a maximised window is dragged: shrink it back under the cursor."""
        ng = self._normal_geo or QRect(80, 80, 900, 600)
        ratio = (gpos.x() - self.x()) / max(1, self.width())
        self.is_max = False
        self._set_margin(MARGIN)
        x = int(gpos.x() - ratio * ng.width())
        y = gpos.y() - MARGIN - TITLE_H // 2
        self.setGeometry(x, y, ng.width(), ng.height())
        self.titlebar.refresh()
        return gpos - self.pos()

    def set_fullscreen(self, on: bool):
        """Cover the whole screen (hides title bar and shelf; used for fullscreen web video)."""
        if on == self.is_full:
            return
        self._settle()
        if on:
            if not self.is_max:
                self._normal_geo = self.geometry()
            self.is_full = True
            self.titlebar.hide()
            self.sep.hide()
            self._set_margin(0)
            self.setGeometry(self.desktop.rect())
            self.desktop.set_chrome_visible(False)
            self.raise_()
        else:
            self.is_full = False
            self.titlebar.show()
            self.sep.show()
            self.desktop.set_chrome_visible(True)
            if self.is_max:
                self._set_margin(0)
                self.setGeometry(self.desktop.max_rect())
            else:
                self._set_margin(MARGIN)
                self.setGeometry(self._normal_geo or QRect(80, 80, 900, 600))

    def close_window(self):
        if self._closing:
            return
        self._closing = True
        self._settle()
        if self.is_full:
            self.desktop.set_chrome_visible(True)
        try:
            if hasattr(self.content, "on_window_close"):
                self.content.on_window_close()
        except Exception:
            traceback.print_exc()
        self.desktop.window_closing(self)
        if self._can_animate() and self.isVisible():
            pm = self.grab()
            g = self.geometry()
            self.hide()
            self._animate(pm, g, self._scaled(g, 0.95), 1.0, 0.0, 120, QEasingCurve.Type.InCubic, self._finish_close)
        else:
            self._finish_close()

    def _finish_close(self):
        self.hide()
        self.closed.emit(self)
        if self.on_close:
            try:
                self.on_close()
            except Exception:
                traceback.print_exc()
        self.deleteLater()
        self.desktop.after_window_change()
