"""The CloudOS desktop: wallpaper, ChromeOS-style shelf, launcher, toasts, call overlay, window manager."""
import importlib
import math
import time
from pathlib import Path
from PyQt6.QtCore import (Qt, QTimer, QRect, QRectF, QPoint, QPointF, QPropertyAnimation, QEasingCurve, pyqtSignal,
                          QSize, QEvent)
from PyQt6.QtGui import (QColor, QPainter, QPainterPath, QPen, QLinearGradient, QFontMetrics, QCursor, QShortcut,
                         QKeySequence, QPolygonF)
from PyQt6.QtWidgets import (QWidget, QApplication, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
                             QGridLayout, QMenu, QGraphicsOpacityEffect, QScrollArea, QFrame)
from . import theme
from .inapp import QMenu
from .theme import font, logo_pixmap, OS_NAME, USERDATA, NAVY
from .fluid import Wallpaper
from .icons import draw_tile, tile_pixmap, file_kind
from .window import OSWindow, MARGIN
from .shelf import Shelf, Ghost
from .calls import CallManager
from apps import APPS, BY_ID


# =============================================================================== launcher
class AppTile(QWidget):
    clicked = pyqtSignal()

    def __init__(self, kind, name, size=76, parent=None):
        super().__init__(parent)
        self.kind, self.name, self.s = kind, name, size
        self.setFixedSize(size + 36, size + 40)
        self.hover = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, e):
        self.hover = True
        self.update()

    def leaveEvent(self, e):
        self.hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.hover:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 36))
            p.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 18, 18)
        draw_tile(p, self.kind, QRectF((self.width() - self.s) / 2, 10, self.s, self.s))
        p.setPen(QColor("white"))
        p.setFont(font(10, 600))
        p.drawText(QRect(0, self.s + 14, self.width(), 24), Qt.AlignmentFlag.AlignCenter,
                   QFontMetrics(font(10, 600)).elidedText(self.name, Qt.TextElideMode.ElideRight, self.width() - 6))


class Launcher(QWidget):
    def __init__(self, desktop):
        super().__init__(desktop)
        self.d = desktop
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 70, 0, 130)
        v.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search apps")
        self.search.setFixedWidth(380)
        self.search.setStyleSheet("QLineEdit{background:rgba(255,255,255,0.16);border:1px solid rgba(255,255,255,0.25);"
                                  "border-radius:16px;padding:11px 16px;color:white;font-size:14px;}"
                                  "QLineEdit:focus{border:1px solid rgba(255,255,255,0.55);}")
        self.search.textChanged.connect(self._filter)
        v.addWidget(self.search, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addSpacing(26)
        self.holder = QWidget()
        self.grid = QGridLayout(self.holder)
        self.grid.setSpacing(10)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        v.addWidget(self.holder, 1, Qt.AlignmentFlag.AlignHCenter)
        foot = QHBoxLayout()
        foot.setSpacing(12)
        foot.addStretch(1)
        for text, action in (("Restart", "restart"), ("Shut down", "shutdown")):
            b = QPushButton(text)
            b.setStyleSheet("QPushButton{background:rgba(255,255,255,0.14);border:1px solid rgba(255,255,255,0.22);color:white;"
                            "border-radius:12px;padding:9px 22px;font-weight:600;}QPushButton:hover{background:rgba(255,255,255,0.26);}")
            b.clicked.connect(lambda _=False, a=action: self.d.power(a))
            foot.addWidget(b)
        foot.addStretch(1)
        v.addLayout(foot)
        self.tiles = []

    def populate(self):
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.tiles = []
        for a in [a for a in APPS if a["dock"]]:
            t = AppTile(a["id"], a["name"])
            t.clicked.connect(lambda aid=a["id"]: (self.d.hide_launcher(), self.d.launch(aid)))
            self.tiles.append((a["name"], t))
        apps_dir = USERDATA / "Apps"
        if apps_dir.exists():
            for f in sorted(apps_dir.glob("*.opa")):
                t = AppTile("opa", f.stem)
                t.clicked.connect(lambda p=str(f): (self.d.hide_launcher(), self.d.run_opa(p)))
                self.tiles.append((f.stem, t))
        self._layout_tiles(self.tiles)

    def _layout_tiles(self, items):
        cols = max(3, min(6, (self.width() - 160) // 122))
        self.holder.setFixedWidth(cols * 122)
        for i, (_, t) in enumerate(items):
            self.grid.addWidget(t, i // cols, i % cols)
            t.show()

    def _filter(self, text):
        q = text.lower().strip()
        for name, t in self.tiles:
            self.grid.removeWidget(t)
            t.hide()
        self._layout_tiles([(n, t) for n, t in self.tiles if q in n.lower()])

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(4, 10, 30, 200))

    def mousePressEvent(self, e):
        self.d.hide_launcher()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.d.hide_launcher()
        else:
            super().keyPressEvent(e)


# =============================================================================== toasts
class Toast(QWidget):
    def __init__(self, desktop, title, text, icon, action):
        super().__init__(desktop)
        self.d, self.title, self.text, self.icon, self.action = desktop, title, text, icon, action
        self.setFixedSize(350, 74)
        self.setCursor(Qt.CursorShape.PointingHandCursor if action else Qt.CursorShape.ArrowCursor)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(QPen(QColor(255, 255, 255, 36), 1))
        p.setBrush(QColor(9, 20, 48, 238))
        p.drawRoundedRect(r, 18, 18)
        draw_tile(p, self.icon, QRectF(14, 17, 40, 40))
        p.setPen(QColor("white"))
        p.setFont(font(10.5, 700))
        fm = QFontMetrics(font(10.5, 700))
        p.drawText(QRect(66, 14, 270, 22), Qt.AlignmentFlag.AlignVCenter, fm.elidedText(self.title, Qt.TextElideMode.ElideRight, 262))
        p.setPen(QColor(255, 255, 255, 185))
        p.setFont(font(9.5))
        fm2 = QFontMetrics(font(9.5))
        p.drawText(QRect(66, 38, 270, 22), Qt.AlignmentFlag.AlignVCenter, fm2.elidedText(self.text.replace("\n", " "), Qt.TextElideMode.ElideRight, 262))

    def mousePressEvent(self, e):
        if self.action:
            self.action()
        self.d.dismiss_toast(self)


# =============================================================================== call overlay
class CallOverlay(QWidget):
    def __init__(self, desktop):
        super().__init__(desktop)
        self.d = desktop
        self.setFixedSize(380, 86)
        h = QHBoxLayout(self)
        h.setContentsMargins(86, 0, 16, 0)
        h.setSpacing(8)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.name = QLabel("")
        self.name.setFont(font(11.5, 700))
        self.name.setStyleSheet("color:white;")
        self.status = QLabel("")
        self.status.setFont(font(9.5))
        self.status.setStyleSheet("color:rgba(255,255,255,0.72);")
        col.addStretch(1)
        col.addWidget(self.name)
        col.addWidget(self.status)
        col.addStretch(1)
        h.addLayout(col, 1)
        self.b1 = QPushButton()
        self.b2 = QPushButton()
        for b in (self.b1, self.b2):
            b.setFixedSize(46, 46)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            h.addWidget(b)
        self.b1.clicked.connect(self._b1)
        self.b2.clicked.connect(self._b2)
        self.hide()
        self._tick = QTimer(self)
        self._tick.setInterval(500)
        self._tick.timeout.connect(self._refresh)

    def _style(self, b, color, glyph):
        b.setText(glyph)
        b.setStyleSheet(f"QPushButton{{background:{color};border:none;border-radius:23px;color:white;font-size:17px;font-weight:700;}}"
                        f"QPushButton:hover{{background:{QColor(color).lighter(115).name()};}}")

    def sync(self):
        c = self.d.ctx.calls
        if c.state == "idle":
            self._tick.stop()
            self.hide()
            return
        self.name.setText(c.peer_name)
        if c.state == "ringing":
            self._style(self.b1, "#22B07D", "✆")
            self._style(self.b2, "#E5484D", "✕")
            self.b1.show()
        elif c.state == "calling":
            self.b1.hide()
            self._style(self.b2, "#E5484D", "✕")
        else:
            self._style(self.b1, "#4B5B78" if not c.muted else "#F28A2E", "🎙" if not c.muted else "🔇")
            self._style(self.b2, "#E5484D", "✕")
            self.b1.show()
        self._refresh()
        self._tick.start()
        self.show()
        self.raise_()

    def _refresh(self):
        c = self.d.ctx.calls
        if c.state == "ringing":
            self.status.setText("Incoming call…")
        elif c.state == "calling":
            self.status.setText("Calling…")
        elif c.state == "active":
            s = c.duration
            self.status.setText(f"In call · {s // 60}:{s % 60:02d}" + ("  ·  muted" if c.muted else ""))
        self.update()

    def _b1(self):
        c = self.d.ctx.calls
        if c.state == "ringing":
            c.accept()
        elif c.state == "active":
            c.set_muted(not c.muted)
            self.sync()

    def _b2(self):
        c = self.d.ctx.calls
        if c.state == "ringing":
            c.decline()
        else:
            c.hangup()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.setBrush(QColor(9, 20, 48, 244))
        p.drawRoundedRect(r, 26, 26)
        # avatar
        c = self.d.ctx.calls
        initial = (c.peer_name or "?")[:1].upper()
        g = QLinearGradient(16, 16, 70, 70)
        g.setColorAt(0, QColor("#4FA3FF"))
        g.setColorAt(1, QColor("#7B5CFF"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        pulse = 2 + 3 * (0.5 + 0.5 * math.sin(time.time() * 6)) if c.state in ("ringing", "calling") else 0
        p.drawEllipse(QRectF(14 - pulse / 2, 14 - pulse / 2, 58 + pulse, 58 + pulse))
        p.setPen(QColor("white"))
        p.setFont(font(18, 800))
        p.drawText(QRectF(14, 14, 58, 58), Qt.AlignmentFlag.AlignCenter, initial)


# =============================================================================== desktop
class Desktop(QWidget):
    power_action = pyqtSignal(str)      # "restart" | "shutdown"

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        ctx.desktop = self
        ctx.calls = CallManager(ctx)
        self.windows: list[OSWindow] = []
        self.active_window: OSWindow | None = None
        self.topbar_h = 0
        self.animations = True
        self._cascade = 0
        self._toasts: list[Toast] = []
        self._busy = 0
        self._launcher_busy = False
        # taskbar auto-hide while the active window is maximised
        self._chrome = True
        self._shelf_shown = True
        self._shelf_anim = None
        self._edge_since = None
        self._leave_since = None

        self.wallpaper = Wallpaper(ctx.cfg, self)
        self.wallpaper.exposed_fn = self._exposed
        self.shelf = Shelf(self)
        self._watchdog = QTimer(self)
        self._watchdog.setSingleShot(True)
        self._watchdog.timeout.connect(self._anim_watchdog)
        self.launcher = Launcher(self)
        self.launcher.hide()
        self.call_overlay = CallOverlay(self)
        ctx.calls.state_changed.connect(lambda s: self.call_overlay.sync())
        ctx.calls.state_changed.connect(self._call_state)
        ctx.calls.log.connect(self._call_log)
        ctx.net.peers_changed.connect(self.shelf.relayout)
        ctx.net.message.connect(self._incoming_message)
        ctx.cfg.changed.connect(self._cfg_changed)
        QApplication.instance().installEventFilter(self)
        QShortcut(QKeySequence("Ctrl+Space"), self, activated=self.toggle_launcher)
        QShortcut(QKeySequence("Alt+Space"), self, activated=self.toggle_launcher)
        QShortcut(QKeySequence("Ctrl+Alt+Q"), self, activated=lambda: self.power("shutdown"))
        if not ctx.net.running:
            ctx.net.start()
        QTimer.singleShot(900, lambda: self.toast(f"Welcome to {OS_NAME}", "Press Ctrl+Space for the app launcher", "settings"))
        self._apply_theme()
        try:
            from PyQt6.QtGui import QGuiApplication
            QGuiApplication.styleHints().colorSchemeChanged.connect(
                lambda *_: self._apply_theme() if ctx.cfg["theme_mode"] == "system" else None)
        except Exception:
            pass
        self._hover_timer = QTimer(self)
        self._hover_timer.setInterval(50)
        self._hover_timer.timeout.connect(self._poll_shelf)
        self._hover_timer.start()

    # ------------------------------------------------------------ layout
    def shelf_height(self):
        return self.shelf.height()

    def resizeEvent(self, e):
        W, H = self.width(), self.height()
        self.wallpaper.setGeometry(0, 0, W, H)
        sh = self.shelf.height()
        if self._shelf_anim is not None:
            self._shelf_anim.stop()
            self._shelf_anim = None
        self.shelf.setGeometry(0, self._shelf_y(self._shelf_shown), W, sh)
        self.launcher.setGeometry(0, 0, W, H)
        self.call_overlay.move((W - self.call_overlay.width()) // 2, 14)
        for w in self.windows:
            if w.is_full:
                w.setGeometry(self.rect())
            elif w.is_max:
                w.setGeometry(self.max_rect())
        self._layout_toasts(animate=False)
        self._stack()

    def work_rect(self):
        """Area normal windows are placed in (above the taskbar)."""
        return QRect(0, 0, self.width(), self.height() - self.shelf.height())

    def max_rect(self):
        """A maximised window covers the whole screen; the taskbar hides until the pointer touches the bottom edge."""
        return QRect(0, 0, self.width(), self.height())

    # ------------------------------------------------------------ taskbar auto-hide
    def _shelf_y(self, shown):
        return self.height() - self.shelf.height() if shown else self.height() + 2

    def _autohide_on(self):
        w = self.active_window
        return bool(self._chrome and w is not None and w in self.windows and w.is_max and not w.is_min and not w.is_full)

    def _modal_open(self):
        host = self.window()
        from .inapp import _Layer
        return any(isinstance(c, _Layer) and c.isVisible() for c in host.children())

    def _poll_shelf(self):
        if not self._chrome or not self.isVisible():
            return
        now = time.monotonic()
        want = True
        if self._autohide_on():
            pos = self.mapFromGlobal(QCursor.pos())
            inside = self.rect().contains(pos)
            zone = self.shelf.height() + 8 if self._shelf_shown else 2
            near = inside and pos.y() >= self.height() - zone
            if near:
                self._leave_since = None
                if self._shelf_shown:
                    want = True
                else:                                   # tiny dwell so a stray flick doesn't pop it up
                    self._edge_since = self._edge_since or now
                    want = now - self._edge_since > 0.09
            else:
                self._edge_since = None
                if self._shelf_shown:
                    if self._modal_open() or self.launcher.isVisible() or self.shelf.panel_open():
                        self._leave_since = None
                        want = True
                    else:
                        self._leave_since = self._leave_since or now
                        want = now - self._leave_since < 0.35      # linger a moment, then slide away
                else:
                    want = False
        else:
            self._edge_since = self._leave_since = None
        if want != self._shelf_shown:
            self._animate_shelf(want)

    def _animate_shelf(self, shown):
        self._shelf_shown = shown
        if self._shelf_anim is not None:
            self._shelf_anim.stop()
        a = QPropertyAnimation(self.shelf, b"pos", self)
        a.setDuration(360 if shown else 240)
        a.setStartValue(self.shelf.pos())
        a.setEndValue(QPoint(0, self._shelf_y(shown)))
        c = QEasingCurve(QEasingCurve.Type.OutBack if shown else QEasingCurve.Type.InCubic)
        if shown:
            c.setOvershoot(1.0)
        a.setEasingCurve(c)
        self._shelf_anim = a
        a.start()
        self._layout_toasts(animate=True)

    def _stack(self):
        for g in self.findChildren(Ghost, options=Qt.FindChildOption.FindDirectChildrenOnly):
            g.raise_()
        if self.launcher.isVisible():
            self.launcher.raise_()
        self.call_overlay.raise_()
        for t in self._toasts:
            t.raise_()
        self.shelf.raise_()

    def set_chrome_visible(self, v):
        self._chrome = v
        self.shelf.setVisible(v)
        if v:
            self._shelf_shown = True
            self.shelf.move(0, self._shelf_y(True))

    # ------------------------------------------------------------ animation plumbing
    def _exposed(self):
        """Screen region not covered by an opaque window: the animated wallpaper only repaints this."""
        from PyQt6.QtGui import QRegion
        reg = QRegion(self.rect())
        for w in self.windows:
            if w.isVisible() and not w.is_min:
                reg = reg.subtracted(QRegion(w.geometry().adjusted(w.m, w.m, -w.m, -w.m)))
        return reg

    def anim_begin(self):
        self._busy += 1
        self.wallpaper.set_paused(True)
        self._watchdog.start(1500)

    def anim_end(self):
        self._busy = max(0, self._busy - 1)
        if self._busy == 0:
            self.wallpaper.set_paused(False)
            self._watchdog.stop()

    def _anim_watchdog(self):
        """Safety net: never leave the wallpaper paused if a begin() was never matched."""
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton or self._launcher_busy or \
                any(g.isVisible() for g in self.findChildren(Ghost, options=Qt.FindChildOption.FindDirectChildrenOnly)):
            self._watchdog.start(1500)
            return
        self._busy = 0
        self.wallpaper.set_paused(False)

    def animate_window(self, pm, start, end, a0, a1, ms, curve, done):
        if not self.animations:
            done()
            return None
        return Ghost(self, pm, start, end, a0, a1, ms, curve, done)

    def _apply_theme(self):
        theme.apply_mode(QApplication.instance(), self.ctx.cfg["accent"], self.ctx.cfg["theme_mode"])
        for w in self.windows:
            w._sh_key = None
            w.update()
        self.shelf.update()

    def wallpaper_refresh(self):
        self.wallpaper.update()

    def _cfg_changed(self, key):
        if key in ("accent", "theme_mode"):
            self._apply_theme()
        elif key == "dock_size":
            self.shelf.refresh_size()
            self.resizeEvent(None)
            self.shelf.relayout()
            for w in self.windows:
                if w.is_max and not w.is_full:
                    w.setGeometry(self.max_rect())
        elif key == "clock_24h":
            self.shelf.update()

    # ------------------------------------------------------------ windows
    def open_widget(self, widget, title, size=(900, 600), icon=None, on_close=None, app_id=None, resizable=True):
        win = OSWindow(self, widget, title, size, icon, on_close, app_id, resizable)
        self.windows.append(win)
        W, H = self.width(), self.height()
        gw, gh = win.width(), win.height()
        gw = min(gw, W - 20)
        sh = self.shelf.height()
        gh = min(gh, H - sh - 16 + 2 * MARGIN)
        off = (self._cascade % 7) * 30
        self._cascade += 1
        x = max(0, (W - gw) // 2 - 80 + off)
        y = (H - sh - gh) // 2 + off - 20
        y = min(y, H - sh - 8 - gh + MARGIN)
        y = max(y, 8 - MARGIN)
        final = QRect(x, y, gw, gh)
        win.show()
        win.open_animation(final)
        self.focus_window(win)
        self.shelf.relayout()
        return win

    def focus_window(self, win):
        if win is None:
            return
        if win.is_min:
            win.restore()
        for w in self.windows:
            w.set_active(w is win)
        self.active_window = win
        win.raise_()
        if hasattr(win.content, "on_activated"):
            win.content.on_activated()
        self._stack()
        self.shelf.update()

    def window_closing(self, win):
        if win in self.windows:
            self.windows.remove(win)
        if self.active_window is win:
            vis = [w for w in self.windows if not w.is_min]
            self.active_window = None
            if vis:
                self.focus_window(vis[-1])
        self.shelf.relayout()

    def after_window_change(self):
        if self.active_window and self.active_window.is_min:
            vis = [w for w in self.windows if not w.is_min]
            self.active_window = vis[-1] if vis else None
            if self.active_window:
                self.focus_window(self.active_window)
        self.shelf.relayout()

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.MouseButtonPress and isinstance(obj, QWidget):
            w = obj
            while w is not None:
                if isinstance(w, OSWindow) and w in self.windows:
                    if w is not self.active_window:
                        self.focus_window(w)
                    break
                w = w.parentWidget()
        return False

    # ------------------------------------------------------------ launching
    def launch(self, app_id, force_new=False, **kw):
        spec = BY_ID[app_id]
        existing = [w for w in self.windows if w.app_id == app_id]
        if spec["single"] and existing and not force_new:
            w = existing[-1]
            self.focus_window(w)
            if hasattr(w.content, "handle_args"):
                w.content.handle_args(**kw)
            return w
        try:
            mod = importlib.import_module(spec["module"])
            widget = mod.create(self.ctx, **kw)
        except Exception as ex:   # an app crashing must never take the desktop down
            import traceback
            traceback.print_exc()
            self.toast(f"{spec['name']} failed to start", str(ex), "settings")
            return None
        title = getattr(widget, "window_title", spec["name"])
        self.shelf.bounce(app_id)
        return self.open_widget(widget, title, spec["size"], icon=app_id, app_id=app_id)

    def shelf_click(self, key):
        mine = [w for w in self.windows if self.shelf.key_for(w) == key]
        if not mine:
            if key in BY_ID:
                self.launch(key)
            return
        if len(mine) == 1:
            w = mine[0]
            if not w.is_min and w is self.active_window:
                w.minimize()
            else:
                self.focus_window(w)
            return
        m = QMenu(self)
        for w in mine:
            m.addAction(("• " if w is self.active_window else "") + w.title, lambda w=w: self.focus_window(w))
        r = self.shelf.minimize_target(mine[0])
        m.exec(self.mapToGlobal(QPoint(r.x(), r.y() - m.sizeHint().height() - 6)))

    def open_path(self, path: str):
        p = Path(path)
        ext = p.suffix.lower()
        kind = file_kind(p.name, p.is_dir())
        if p.is_dir():
            return self.launch("files", force_new=True, path=str(p))
        if ext == ".opa":
            return self.run_opa(str(p))
        if ext == ".exe":
            return self.launch("winapps", run=str(p))
        if kind in ("audio", "video"):
            return self.launch("player", path=str(p))
        if ext == ".pdf":
            return self.launch("pdf", path=str(p))
        if kind == "image":
            from apps.pdfviewer import ImageViewer
            return self.open_widget(ImageViewer(str(p)), p.name, (860, 640), icon="image", app_id="pdf")
        return self.launch("editor", force_new=True, path=str(p))

    def run_opa(self, path: str):
        return self.launch("opa", force_new=True, path=path)

    # ------------------------------------------------------------ launcher / power
    def toggle_launcher(self):
        if self.launcher.isVisible():
            self.hide_launcher()
        else:
            self.show_launcher()

    def show_launcher(self):
        self.launcher.populate()
        self.launcher.setGeometry(self.rect())
        self.launcher.search.clear()
        eff = QGraphicsOpacityEffect(self.launcher)
        self.launcher.setGraphicsEffect(eff)
        self.launcher.show()
        self.launcher.raise_()
        self.launcher.search.setFocus()
        if not self._launcher_busy:
            self._launcher_busy = True
            self.anim_begin()
        a = QPropertyAnimation(eff, b"opacity", self.launcher)
        a.setDuration(180)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.finished.connect(lambda: self.launcher.setGraphicsEffect(None))
        self._launch_anim = a
        a.start()
        self._stack()

    def hide_launcher(self):
        self.launcher.hide()
        if self._launcher_busy:
            self._launcher_busy = False
            self.anim_end()

    def power_menu(self, pos):
        m = QMenu(self)
        m.addAction("Settings", lambda: self.launch("settings"))
        m.addSeparator()
        m.addAction("Restart", lambda: self.power("restart"))
        m.addAction("Shut down", lambda: self.power("shutdown"))
        m.exec(QPoint(pos.x() - m.sizeHint().width(), pos.y() - m.sizeHint().height() - 6))

    def power(self, action):
        self.ctx.net.stop()
        self.power_action.emit(action)

    # ------------------------------------------------------------ toasts
    def toast(self, title, text, icon="settings", action=None, ms=5000):
        t = Toast(self, title, text, icon, action)
        self._toasts.append(t)
        t.show()
        t.raise_()
        self._layout_toasts(animate=True, new=t)
        QTimer.singleShot(ms, lambda: self.dismiss_toast(t))

    def dismiss_toast(self, t):
        if t in self._toasts:
            self._toasts.remove(t)
            a = QPropertyAnimation(t, b"pos", t)
            a.setDuration(220)
            a.setEndValue(QPoint(self.width() + 10, t.y()))
            a.setEasingCurve(QEasingCurve.Type.InCubic)
            a.finished.connect(t.deleteLater)
            t._a = a
            a.start()
            self._layout_toasts(animate=True)

    def _layout_toasts(self, animate=True, new=None):
        y = (self.height() - self.shelf.height() - 4) if self._shelf_shown else self.height() - 16
        for t in reversed(self._toasts):
            y -= t.height() + 10
            target = QPoint(self.width() - t.width() - 16, y)
            if t is new:
                t.move(self.width() + 10, y)
            if animate:
                a = QPropertyAnimation(t, b"pos", t)
                a.setDuration(280)
                a.setEndValue(target)
                a.setEasingCurve(QEasingCurve.Type.OutCubic)
                t._a = a
                a.start()
            else:
                t.move(target)

    # ------------------------------------------------------------ messaging / calls
    def _incoming_message(self, m):
        # the messenger app stores history; the desktop plays the tone + shows a banner if it isn't focused
        msgs = [w for w in self.windows if w.app_id == "messages" and not w.is_min]
        if msgs and msgs[-1] is self.active_window:
            return
        self.ctx.sounds.message_tone()
        text = m.get("text") if m.get("t") == "msg" else "📷 Photo"
        self.toast(m.get("name", "Message"), text or "", "messages", action=lambda: self.launch("messages", open_peer=m["from"]))

    def _call_state(self, state):
        self._layout_toasts(animate=False)
        if state == "ringing":
            self.launch("messages", open_peer=self.ctx.calls.peer_id) if False else None

    def _call_log(self, pid, kind, text):
        self.toast("Phone", text, "messages")
