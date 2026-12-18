#!/usr/bin/env python3
"""CloudOS - a desktop operating system written in Python (PyQt6).

    python3 main.py                 # windowed (1280x800)
    python3 main.py --fullscreen    # take over the whole screen (F11 toggles; Ctrl+Alt+Q shuts down)
    python3 main.py --reset         # forget the first-run setup and show it again
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))

# Version this copy of CloudOS last started on. At startup it is compared with OS_VERSION (core/theme.py, the latest
# version). If they differ, the update screen runs, and the updater then rewrites this line to the latest version.
STARTUP_VERSION = "1.3"
sys.path.insert(0, ROOT)

# Chromium (QtWebEngine) refuses to run as root without this; harmless otherwise.
_flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
if hasattr(os, "geteuid") and os.geteuid() == 0 and "--no-sandbox" not in _flags:
    _flags += " --no-sandbox"
# let the web engine use the GPU (also on integrated graphics) for rasterisation and compositing
for _f in ("--ignore-gpu-blocklist", "--enable-gpu-rasterization", "--enable-zero-copy", "--enable-features=CanvasOopRasterization"):
    if _f.split("=")[0] not in _flags:
        _flags += " " + _f
if "--autoplay-policy" not in _flags:
    _flags += " --autoplay-policy=no-user-gesture-required"
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = _flags.strip()
os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false;qt.multimedia.*=false")

from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation
from PyQt6.QtWebEngineWidgets import QWebEngineView  # noqa: F401  (must be imported before QApplication)
from PyQt6.QtWidgets import QApplication, QWidget, QStackedLayout

from core import theme
from core.boot import BootScreen
from core.config import Config
from core.context import OSContext
from core.desktop import Desktop
from core.setup_wizard import SetupWizard, apply_keyboard
from core import updater
from core.update_screen import UpdateScreen


class Shell(QWidget):
    """Hosts boot -> (first-run setup) -> desktop, cross-fading between them."""

    def __init__(self, ctx: OSContext):
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(theme.OS_NAME)
        self.setMinimumSize(900, 600)
        self.current = None
        self.boot = None

    def start(self):
        self.boot = BootScreen(parent=self)
        self.boot.setGeometry(self.rect())
        self.boot.show()
        self.boot.start()
        self.boot.finished.connect(self._boot_done)

    def resizeEvent(self, e):
        for w in (self.boot, self.current):
            if w is not None:
                w.setGeometry(self.rect())

    def _boot_done(self, seconds):
        self.ctx.cfg.set("last_boot_seconds", round(seconds, 2))
        apply_keyboard(self.ctx.cfg["keyboard"]["code"])
        pend = updater.pending(STARTUP_VERSION, self.ctx.cfg)   # (old, new) when STARTUP_VERSION != theme.OS_VERSION
        if pend:
            self._show_update(*pend)
        elif self.ctx.cfg["setup_done"]:
            self._show_desktop()
        else:
            self._show_setup()
        self.boot.hide()
        self.boot.deleteLater()
        self.boot = None

    def _show_setup(self):
        w = SetupWizard(self.ctx, self)
        w.finished.connect(self._setup_done)
        self._swap(w)

    def _setup_done(self):
        updater.record()                              # a fresh install is already on the latest version
        self._show_desktop()

    def _show_update(self, old, new):
        w = UpdateScreen(self.ctx, old, new, self)
        w.finished.connect(lambda: self._update_done(new))
        self._swap(w)

    def _update_done(self, new):
        self._show_desktop()
        QTimer.singleShot(900, lambda: self.current.toast(f"Updated to {theme.OS_NAME} V. {new}",
                                                          "Tap to see what's new", "settings", action=self._changelog))

    def _changelog(self):
        from core.update_screen import show_changelog
        show_changelog(self.current)

    def _show_desktop(self):
        d = Desktop(self.ctx, self)
        d.power_action.connect(self._power)
        self._swap(d)

    def _swap(self, w):
        old = self.current
        self.current = w
        w.setGeometry(self.rect())
        w.show()
        if old is not None:
            old.hide()
            old.deleteLater()

    def _power(self, action):
        if action == "restart":
            os.execv(sys.executable, [sys.executable] + sys.argv)
        QApplication.instance().quit()


def _install_crash_guard(ctx_holder):
    """PyQt6 calls abort() on any unhandled Python exception inside a Qt callback, which made the whole OS
    vanish. Log the error instead and keep running."""
    import traceback

    def hook(et, ev, tb):
        text = "".join(traceback.format_exception(et, ev, tb))
        try:
            sys.stderr.write(text)
            with open(os.path.join(theme.USERDATA, "crash.log"), "a", encoding="utf-8") as f:
                f.write(time.strftime("[%Y-%m-%d %H:%M:%S]\n") + text + "\n")
        except Exception:
            pass
        d = getattr(ctx_holder[0], "desktop", None) if ctx_holder else None
        if d is not None:
            try:
                QTimer.singleShot(0, lambda: d.toast("Something went wrong", f"{et.__name__}: {ev} (logged)", "settings"))
            except Exception:
                pass

    sys.excepthook = hook


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(theme.OS_NAME)
    theme.install_fonts()
    app.setFont(theme.font(10))
    from core import inapp
    inapp.install(app)       # in-window tooltips / text menus (no OS popups)
    cfg = Config()
    if "--reset" in sys.argv:
        cfg.reset()
        cfg = Config()
        sys.argv.remove("--reset")
    app.setStyleSheet(theme.stylesheet(cfg["accent"]))
    from PyQt6.QtGui import QIcon
    app.setWindowIcon(QIcon(str(theme.ASSETS / "logo.png")))
    ctx = OSContext(cfg)
    _install_crash_guard([ctx])
    shell = Shell(ctx)
    if "--fullscreen" in sys.argv:
        shell.showFullScreen()
    else:
        shell.resize(1280, 800)
        shell.show()
    from PyQt6.QtGui import QShortcut, QKeySequence
    QShortcut(QKeySequence("F11"), shell, activated=lambda: shell.showNormal() if shell.isFullScreen() else shell.showFullScreen())
    shell.start()
    code = app.exec()
    ctx.net.stop()
    sys.exit(code)


if __name__ == "__main__":
    main()
