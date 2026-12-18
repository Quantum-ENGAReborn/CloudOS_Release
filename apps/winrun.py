"""Windows program host: runs a real .exe and keeps EVERY window it opens inside CloudOS.

The program is an ordinary native process (so it draws with the GPU like on the normal desktop). A Session watches
the process and everything it starts; each new window with a title bar (main window, dialogs, "save changes?" prompts,
extra windows) gets its own CloudOS window. A window is either re-parented into CloudOS ("embedded") or, when Windows
refuses (Microsoft Store apps, some protected programs), kept as a window owned by CloudOS and moved over its CloudOS
window ("tracked"). While a CloudOS window, menu or animation covers it, a snapshot is shown instead, because a native
window would otherwise draw on top of everything.
Programs that run as administrator are outside what CloudOS is allowed to control (Windows blocks it).
"""
import os
import time
from pathlib import Path
from PyQt6.QtCore import Qt, QTimer, QRect, QRectF, QPoint, QObject
from PyQt6.QtGui import QPainter, QColor, QCursor
from PyQt6.QtWidgets import QWidget, QLabel, QVBoxLayout, QApplication
from core import theme, winhost

HOSTS = []
SESSIONS = []
_wired = False


def _release_all():
    for h in list(HOSTS):
        try:
            h.release()
        except Exception:
            pass


class Session(QObject):
    """Watches one launched program and hands every window it opens to a CloudOS window."""

    def __init__(self, ctx, proc, name, primary):
        super().__init__()
        self.ctx, self.proc, self.name = ctx, proc, name
        self.pid = proc.pid
        self.before = {w[0] for w in winhost.top_windows(True)}
        self.claimed = set()
        self.seen = {}
        self.waiting = [primary]
        self.t0 = time.monotonic()
        self.timer = QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        SESSIONS.append(self)

    def alive(self):
        return any(winhost.pid_alive(p) for p in winhost.child_pids(self.pid))

    def poll(self):
        me = os.getpid()
        tree = winhost.child_pids(self.pid)
        exited = self.proc.poll() is not None
        wins = [w for w in winhost.top_windows(True) if w[0] not in self.before and w[0] not in self.claimed
                and w[1] != me and w[4]]
        mine = [w for w in wins if w[1] in tree]
        if not mine and exited and self.waiting and time.monotonic() - self.t0 > 3:
            mine = wins[:1]                              # a launcher stub handed over to a program outside our tree
        live = set()
        for w in mine:
            live.add(w[0])
            self.seen[w[0]] = self.seen.get(w[0], 0) + 1
            if self.seen[w[0]] >= 2:                     # same window on two polls in a row: not a flash/splash
                self.claimed.add(w[0])
                self.adopt(w)
        for h in list(self.seen):
            if h not in live:
                self.seen.pop(h, None)
        if self.waiting and time.monotonic() - self.t0 > 25 and not self.claimed:
            for h in self.waiting:
                h._say(f"{self.name} didn't open a window.\nIt may still be starting or running in the background.")
            self.waiting.clear()
        if not tree or (exited and not self.alive()):
            if not [h for h in HOSTS if h.session is self] and not self.waiting:
                self.stop()

    def adopt(self, w):
        hwnd = w[0]
        if self.waiting:
            self.waiting.pop(0).attach(hwnd, w[3])
            return
        d = self.ctx.desktop
        if d is None:
            return
        pw, ph = winhost.size_of(hwnd)
        dpr = QApplication.primaryScreen().devicePixelRatio() if QApplication.primaryScreen() else 1.0
        size = (max(320, min(1100, int(pw / dpr))), max(200, min(700, int(ph / dpr))))
        host = WinAppHost(self.ctx, session=self, title=w[2])
        d.open_widget(host, w[2] or self.name, size, icon="winhost", app_id="winhost")
        host.attach(hwnd, w[3])

    def stop(self):
        self.timer.stop()
        if self in SESSIONS:
            SESSIONS.remove(self)


class WinAppHost(QWidget):
    def __init__(self, ctx, path=None, args=None, session=None, title=None):
        super().__init__()
        global _wired
        self.ctx = ctx
        self.path = str(path or "")
        self.name = Path(self.path).stem if path else (title or "Program")
        self.window_title = title or self.name
        self.session = session
        self.hwnd = None
        self.saved = None
        self.pix = None
        self.cover = False
        self._track_mode = False
        self._uwp = False
        self._released = False
        self.box = QWidget(self)
        self.box.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.box.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors, True)
        self.box.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.box.hide()
        self.msg = QLabel("", self)
        self.msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.msg.setWordWrap(True)
        self.msg.setStyleSheet(f"color:{theme.pal.muted};font-size:14px;padding:30px;background:transparent;")
        v = QVBoxLayout(self)
        v.addWidget(self.msg)
        self._watch = QTimer(self)
        self._watch.setInterval(80)
        self._watch.timeout.connect(self._tick)
        HOSTS.append(self)
        if not _wired:
            _wired = True
            QApplication.instance().aboutToQuit.connect(_release_all)
        if path:
            QTimer.singleShot(0, lambda: self._start(args))

    # --------------------------------------------------------------- starting
    def _say(self, text):
        self.msg.setText(text)
        self.msg.show()

    def _start(self, args):
        if not winhost.available():
            self._say("Windows programs can only run when CloudOS itself is running on Windows.")
            return
        if not os.path.exists(self.path):
            self._say(f"{self.path}\n\nwas not found.")
            return
        if self.ctx.cfg.data.get("winapp_gpu", True):
            winhost.set_gpu_preference(self.path, True)
        try:
            proc = winhost.launch(self.path, args)
        except OSError as e:
            if getattr(e, "winerror", 0) == 740:           # needs administrator rights: Windows won't let us control it
                try:
                    import ctypes
                    ctypes.windll.shell32.ShellExecuteW(None, "runas", self.path, None, None, 1)
                    self._say(f"{self.name} needs administrator rights. Windows only allows programs running as "
                              f"administrator to be controlled by other administrator programs, so it opened in its own window.")
                    return
                except Exception:
                    pass
            self._say(f"Couldn't start {self.name}.\n\n{e}")
            return
        self.session = Session(self.ctx, proc, self.name, self)
        self._say(f"Starting {self.name}…")

    def attach(self, hwnd, cls=""):
        """Bring a program window into this CloudOS window (embedded; tracked if Windows refuses)."""
        self._uwp = cls == "ApplicationFrameWindow"
        if self._uwp:
            self._track(hwnd)
            return
        self.box.show()
        self.box.raise_()
        w, h = self._px()
        saved = winhost.embed(hwnd, int(self.box.winId()), w, h)
        if saved is None:
            self.box.hide()
            self._track(hwnd)
            return
        self.hwnd, self.saved = hwnd, saved
        self._attached()

    def _track(self, hwnd):
        """Windows won't re-parent it: keep it as a window owned by CloudOS, moved to sit over this CloudOS window."""
        self.saved = winhost.track_prepare(hwnd, int(self.window().winId()), strip_frame=not self._uwp)
        self.hwnd, self._track_mode = hwnd, True
        self.box.hide()
        self._attached()
        self._place(True)

    def _attached(self):
        self.msg.hide()
        t = winhost.title(self.hwnd)
        if t:
            self.window_title = t
            self._oswin_call("set_title", t)
        winhost.focus(self.hwnd)
        self._watch.start()

    def _place(self, frame=False):
        if not (self._track_mode and self.hwnd) or self.cover:
            return
        dpr = self.devicePixelRatioF()
        gp = self.mapToGlobal(QPoint(0, 0))
        w, h = self._px()
        winhost.place(self.hwnd, gp.x() * dpr, gp.y() * dpr, w, h, frame)

    # --------------------------------------------------------------- geometry / covering
    def _px(self):
        dpr = self.devicePixelRatioF()
        return max(1, round(self.width() * dpr)), max(1, round(self.height() * dpr))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.box.setGeometry(0, 0, self.width(), self.height())
        if self.hwnd and not self._track_mode:
            winhost.resize(self.hwnd, *self._px())
        self._place()

    def _oswin(self):
        w = self.parentWidget()
        while w is not None and not hasattr(w, "close_window"):
            w = w.parentWidget()
        return w

    def _oswin_call(self, name, *a):
        w = self._oswin()
        if w is not None and hasattr(w, name):
            try:
                getattr(w, name)(*a)
            except Exception:
                pass

    def _covered(self):
        w = self._oswin()
        if w is None or not self.isVisible() or getattr(w, "is_min", False):
            return True
        d = w.desktop
        if d._busy > 0 or d._modal_open() or d.launcher.isVisible():
            return True
        mine = QRect(self.mapTo(d, QPoint(0, 0)), self.size())
        kids = d.children()
        try:
            above = kids[kids.index(w) + 1:]
        except ValueError:
            above = []
        for o in above:
            if isinstance(o, QWidget) and o.isVisible() and o is not d.wallpaper:
                if o is d.shelf:
                    sh = d.shelf
                    if mine.intersects(sh._pill.toAlignedRect().translated(sh.pos())) or \
                            mine.intersects(sh._tray.toAlignedRect().translated(sh.pos())):
                        return True
                elif hasattr(o, "close_window") and getattr(o, "is_min", False):
                    continue
                elif o.geometry().intersects(mine):
                    return True
        for o in kids:                                      # toasts / call overlay sit above everything
            if o.__class__.__name__ in ("Toast", "CallOverlay") and o.isVisible() and o.geometry().intersects(mine):
                return True
        return d.shelf.panel_open() and d.shelf.panel.geometry().intersects(mine)

    def _tick(self):
        if not winhost.is_window(self.hwnd):                # the program closed this window: close ours
            self._watch.stop()
            self.hwnd = None
            self._oswin_call("close_window")
            return
        c = self._covered()
        if c != self.cover:
            self.cover = c
            if c:
                self.pix = winhost.snapshot(self.hwnd)
                if self._track_mode:
                    winhost.show(self.hwnd, False)
                else:
                    self.box.hide()
            else:
                self.pix = None
                if self._track_mode:
                    self._place(True)
                    winhost.show(self.hwnd, True)
                else:
                    self.box.show()
                    winhost.resize(self.hwnd, *self._px())
            self.update()
        elif self._track_mode and not c:
            self._place()
        w = self._oswin()
        if not c and w is not None and w.desktop.active_window is not w and winhost.user32.GetAsyncKeyState(1) & 0x8000:
            if self.box.rect().contains(self.box.mapFromGlobal(QCursor.pos())):
                w.desktop.focus_window(w)                   # a click inside the program activates its CloudOS window
                winhost.focus(self.hwnd)
        t = winhost.title(self.hwnd)
        if t and t != self.window_title:
            self.window_title = t
            self._oswin_call("set_title", t)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.pal.surface))
        if self.cover and self.pix is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(QRectF(self.rect()), self.pix)

    # --------------------------------------------------------------- window events
    def on_activated(self):
        if self.hwnd and not self.cover:
            winhost.focus(self.hwnd)

    def release(self):
        """Give the window back to Windows and ask it to close (the program may ask to save first - that prompt then
        opens in a CloudOS window of its own)."""
        if self._released:
            return
        self._released = True
        self._watch.stop()
        if self.hwnd and winhost.is_window(self.hwnd):
            if self.session is not None and not QApplication.closingDown():
                sess, hw = self.session, self.hwnd           # if it refuses to close (e.g. "save changes?" -> Cancel)
                QTimer.singleShot(2500, lambda: sess.claimed.discard(hw))   # it is taken into a CloudOS window again
            if self._track_mode:
                winhost.untrack(self.hwnd, self.saved)
            else:
                winhost.restore(self.hwnd, self.saved)
            winhost.close(self.hwnd)
        self.hwnd = None
        if self in HOSTS:
            HOSTS.remove(self)

    def on_window_close(self):
        self.release()


def create(ctx, path=None, args=None, **kw):
    return WinAppHost(ctx, path or "", args)
