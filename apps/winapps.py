"""WinApps: asks for confirmation, lets you pick a Windows .exe, and runs it inside CloudOS."""
import os
from pathlib import Path
from PyQt6.QtCore import Qt, QRectF, QTimer
from PyQt6.QtGui import QPainter, QColor
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QCheckBox, QListWidget, QListWidgetItem
from core import theme, winhost
from core.icons import draw_tile
from core.inapp import QFileDialog, QMessageBox

WARNING = ("WinApps runs real Windows programs inside CloudOS.\n\n"
           "These programs are not sandboxed: they can read and change your files like any program you start from "
           "Windows. Only open programs you trust.\n\nAre you sure you want to proceed?")


class WinApps(QWidget):
    def __init__(self, ctx, run=None):
        super().__init__()
        self.ctx = ctx
        self.cfg = ctx.cfg
        self.window_title = "WinApps"
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 18)
        v.setSpacing(12)
        head = QHBoxLayout()
        logo = QLabel()
        from core.icons import tile_pixmap
        logo.setPixmap(tile_pixmap("winapps", 48))
        col = QVBoxLayout()
        t = QLabel("WinApps")
        t.setStyleSheet(f"font-size:22px;font-weight:700;color:{theme.pal.ink};")
        s = QLabel("Run Windows programs inside CloudOS.")
        s.setStyleSheet(f"color:{theme.pal.muted};")
        col.addWidget(t)
        col.addWidget(s)
        head.addWidget(logo)
        head.addLayout(col, 1)
        self.b_open = QPushButton("Open a program…")
        self.b_open.setProperty("primary", True)
        self.b_open.clicked.connect(lambda: self.ask(None))
        head.addWidget(self.b_open)
        v.addLayout(head)
        self.c_gpu = QCheckBox("Use the high-performance GPU for these programs")
        self.c_gpu.setChecked(bool(self.cfg.data.get("winapp_gpu", True)))
        self.c_gpu.toggled.connect(lambda x: self.cfg.set("winapp_gpu", bool(x)))
        v.addWidget(self.c_gpu)
        lab = QLabel("Recent programs  (double-click to open again)")
        lab.setStyleSheet(f"color:{theme.pal.muted};font-weight:600;")
        v.addWidget(lab)
        self.lst = QListWidget()
        self.lst.itemDoubleClicked.connect(lambda it: self.ask(it.data(Qt.ItemDataRole.UserRole)))
        v.addWidget(self.lst, 1)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color:{theme.pal.muted};")
        v.addWidget(self.note)
        if not winhost.available():
            self.note.setText("Windows programs only run when CloudOS itself is running on Windows.")
        self._asking = False
        self._fill()
        QTimer.singleShot(0, lambda: self.ask(run, first=True))

    def _oswin(self):
        w = self.parentWidget()
        while w is not None and not hasattr(w, "close_window"):
            w = w.parentWidget()
        return w

    def _fill(self):
        self.lst.clear()
        for a in self.cfg.data.get("win_apps", []):
            if isinstance(a, dict) and a.get("path"):
                it = QListWidgetItem(f"{a['name']}      {a['path']}")
                it.setData(Qt.ItemDataRole.UserRole, a["path"])
                self.lst.addItem(it)

    def handle_args(self, run=None, **kw):
        self.ask(run)

    def ask(self, path, first=False):
        """Confirm, then (when no path was given) show the .exe picker, then run it."""
        if self._asking:
            return
        self._asking = True
        try:
            S = QMessageBox.StandardButton
            if QMessageBox.question(self, "WinApps", WARNING, S.Yes | S.No) != S.Yes:
                if first:
                    w = self._oswin()
                    if w is not None:
                        QTimer.singleShot(0, w.close_window)         # said no: close WinApps
                return
            if not path:
                start = os.environ.get("ProgramFiles", str(Path.home()))
                path, _ = QFileDialog.getOpenFileName(self, "Choose a Windows program (.exe)", start, "Programs (*.exe)")
            if path:
                self.run(path)
        finally:
            self._asking = False

    def run(self, path):
        d = self.ctx.desktop
        recents = [a for a in self.cfg.data.get("win_apps", []) if isinstance(a, dict) and a.get("path", "").lower() != path.lower()]
        recents.insert(0, {"name": Path(path).stem, "path": path})
        self.cfg.set("win_apps", recents[:12])
        self._fill()
        if d:
            d.launch("winhost", path=path)


def create(ctx, run=None, **kw):
    return WinApps(ctx, run)
