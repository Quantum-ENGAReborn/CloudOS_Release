"""OPA Runtime: pick a .opa file, run it, watch its output. Double-clicking an .opa file anywhere opens this."""
import time
from pathlib import Path
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QTextCursor, QColor
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit, QFileDialog,
                             QComboBox)
from core import theme
from core.inapp import QFileDialog, QComboBox   # in-window UI instead of OS dialogs
from core.opa import OpaRuntime
from core.theme import USERDATA

COLORS = {"out": "#E6EDF8", "err": "#FF7B8A", "info": "#7FB0FF"}


class OpaConsole(QWidget):
    def __init__(self, ctx, path=None):
        super().__init__()
        self.ctx = ctx
        self.rt = None
        self.window_title = "OPA Runtime"
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 16)
        v.setSpacing(10)
        top = QHBoxLayout()
        self.combo = QComboBox()
        self.combo.setMinimumWidth(260)
        self.combo.setEditable(False)
        self._fill()
        self.run_b = QPushButton("▶  Run")
        self.run_b.setProperty("primary", True)
        self.stop_b = QPushButton("■  Stop")
        self.stop_b.setEnabled(False)
        self.browse = QPushButton("Open…")
        self.clear_b = QPushButton("Clear")
        self.clear_b.setProperty("flat", True)
        for w in (self.combo,):
            top.addWidget(w, 1)
        for b in (self.browse, self.run_b, self.stop_b, self.clear_b):
            top.addWidget(b)
        v.addLayout(top)
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setStyleSheet("QPlainTextEdit{background:#0B1530;color:#E6EDF8;border:none;border-radius:14px;padding:14px;"
                               "font-family:'DejaVu Sans Mono','Menlo','Consolas',monospace;font-size:12px;}")
        v.addWidget(self.out, 1)
        self.status = QLabel("Idle")
        self.status.setStyleSheet(f"color:{theme.MUTED};")
        v.addWidget(self.status)
        self.run_b.clicked.connect(self.run_selected)
        self.stop_b.clicked.connect(self.stop)
        self.clear_b.clicked.connect(self.out.clear)
        self.browse.clicked.connect(self._browse)
        if path:
            self.add_path(path)
            QTimer.singleShot(60, self.run_selected)
        else:
            self._line("Pick an .opa program above and press Run.", "info")

    def handle_args(self, path=None, **kw):
        if path:
            self.add_path(path)
            self.run_selected()

    def _fill(self):
        self.combo.clear()
        d = USERDATA / "Apps"
        for f in sorted(d.glob("*.opa")) if d.exists() else []:
            self.combo.addItem(f.name, str(f))

    def add_path(self, path):
        i = self.combo.findData(str(path))
        if i < 0:
            self.combo.addItem(Path(path).name, str(path))
            i = self.combo.count() - 1
        self.combo.setCurrentIndex(i)

    def _browse(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open .opa", str(USERDATA / "Apps"), "OPA apps (*.opa)")
        if f:
            self.add_path(f)

    def _line(self, text, level="out"):
        c = COLORS.get(level, COLORS["out"])
        self.out.moveCursor(QTextCursor.MoveOperation.End)
        self.out.appendHtml(f'<span style="color:{c}">{text.replace("&", "&amp;").replace("<", "&lt;")}</span>')

    def run_selected(self):
        path = self.combo.currentData()
        if not path:
            return
        self.stop()
        self.out.clear()
        self.rt = OpaRuntime(self.ctx, path, self)
        self.rt.output.connect(self._line)
        self.rt.stopped.connect(self._stopped)
        ok = self.rt.run()
        running = bool(self.rt and self.rt.running)
        self.stop_b.setEnabled(running)
        self.status.setText(f"Running {Path(path).name}" if running else ("Finished with errors" if not ok else "Finished"))
        if ok and not self.rt.windows and not self.rt.timers:
            self._line("✔ Script finished (no windows or timers kept it alive)", "info")
            self.rt.stop(announce=False)

    def _stopped(self):
        self.stop_b.setEnabled(False)
        self.status.setText("Stopped")

    def stop(self):
        if self.rt:
            rt, self.rt = self.rt, None
            rt.stop()

    def on_window_close(self):
        self.stop()


def create(ctx, path=None, **kw):
    return OpaConsole(ctx, path)
