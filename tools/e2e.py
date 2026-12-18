"""End-to-end: fresh config -> boot (timed) -> setup wizard -> desktop -> every app. Offscreen."""
import os, sys, time, traceback
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--no-sandbox --disable-gpu"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from pathlib import Path
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer
from core import theme
from core.config import Config
from core.context import OSContext
import main as osmain
app = QApplication(sys.argv); app.setStyleSheet(theme.stylesheet()); app.setFont(theme.font(10))
cfgp = Path("/tmp/e2e_system.json"); cfgp.unlink(missing_ok=True)
cfg = Config(cfgp); ctx = OSContext(cfg, discovery_port=47990)
shell = osmain.Shell(ctx); shell.resize(1360, 860); shell.show()
out = Path("/tmp/shots"); U = theme.USERDATA
T0 = time.time(); R = {}
def shot(n): shell.grab().save(str(out / n))
orig = shell._boot_done
def boot_done(sec):
    R["boot_seconds"] = round(sec, 2); print(f"BOOT finished in {sec:.2f}s  (spec 4-9s: {'OK' if 4.0 <= sec <= 9.5 else 'OUT OF RANGE'})", flush=True); orig(sec)
shell.start()
shell.boot.finished.disconnect(); shell.boot.finished.connect(boot_done)
def wiz(): return shell.current
def seq():
    w = wiz(); steps = [
      (800,  lambda: w._next()),                                         # welcome
      (700,  lambda: w._next()),                                         # region (auto-selected)
      (700,  lambda: w._next()),                                         # keyboard
      (2500, lambda: (w.pages[3].yes.setChecked(True))),                 # cpu confirm
      (300,  lambda: w._next()),
      (3700, lambda: w._next()),                                         # network (needs ~3.4s)
      (4300, lambda: w._next()),                                         # install (~4s)
      (900,  lambda: w._next()),                                         # done -> desktop
    ]
    def run(i=0):
        if i >= len(steps): return after_setup()
        d, fn = steps[i]
        QTimer.singleShot(d, lambda: (fn(), run(i + 1)))
    run()
def after_setup():
    d = shell.current
    print("Reached:", type(d).__name__, "| setup_done:", cfg["setup_done"], "| cpu:", cfg["cpu"]["name"], "| apps:", len(cfg["installed_apps"]))
    apps = [("files", dict(path=str(U/"Documents")), "e2e_files.png"), ("settings", {}, "e2e_settings.png"),
            ("messages", {}, "e2e_messages.png"), ("browser", {}, None), ("editor", dict(path=str(U/"Apps"/"hello.opa")), "e2e_editor.png")]
    def runapps(i=0):
        if i >= len(apps):
            return QTimer.singleShot(200, lambda: (d.open_path(str(U/"Apps"/"hello.opa")), QTimer.singleShot(900, finish)))
        aid, kw, name = apps[i]
        for w in list(d.windows): w.close_window()
        def go():
            w = d.launch(aid, **kw); print(" launch", aid, "OK" if w else "FAILED", flush=True)
            if name: QTimer.singleShot(900, lambda: (shot(name), runapps(i + 1)))
            else: QTimer.singleShot(900, lambda: runapps(i + 1))
        QTimer.singleShot(350, go)
    runapps()
def finish():
    shot("e2e_opa.png"); print("windows open:", [w.title for w in shell.current.windows]); app.quit()
QTimer.singleShot(200, lambda: shell.boot.finished.connect(lambda s: QTimer.singleShot(1000, seq)))
app.exec()
print("TOTAL wall time %.1fs" % (time.time() - T0))
