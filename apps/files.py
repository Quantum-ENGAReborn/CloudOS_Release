"""Files: folder manager with previews. MP3/MP4 -> media player, PDF -> viewer, .opa -> Lua runtime."""
import os
import shutil
import time
from pathlib import Path
from PyQt6.QtCore import Qt, QSize, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap, QImageReader, QAction
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit, QListWidget,
                             QListWidgetItem, QMenu, QFileDialog, QMessageBox, QInputDialog, QFrame, QPlainTextEdit,
                             QAbstractItemView, QSizePolicy)
from core import theme
from core.inapp import QMenu, QFileDialog, QMessageBox, QInputDialog, search_icon, search_tree   # in-window UI instead of OS dialogs
from core.icons import tile_pixmap, file_kind
from core.theme import USERDATA, MUTED, LINE, NAVY
from apps.pdfviewer import render_pdf_page, pdf_page_count

TRASH = USERDATA / ".trash"
THUMB_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}


def human(n: int) -> str:
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


class DropList(QListWidget):
    dropped = pyqtSignal(list)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.dropped.emit(paths)
            e.acceptProposedAction()


class FilesApp(QWidget):
    PLACES = [("CloudOS Drive", USERDATA), ("Documents", USERDATA / "Documents"), ("Music", USERDATA / "Music"),
              ("Videos", USERDATA / "Videos"), ("Pictures", USERDATA / "Pictures"), ("Apps", USERDATA / "Apps"),
              ("Downloads", USERDATA / "Downloads")]

    def __init__(self, ctx, path=None):
        super().__init__()
        self.ctx = ctx
        self.window_title = "Files"
        self.cwd = Path(path) if path else USERDATA
        self.hist = [self.cwd]
        self.hi = 0
        self.grid = True
        self.filter = ""
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ------------------------------------------------ sidebar
        side = QFrame()
        side.setFixedWidth(196)
        side.setStyleSheet(f".QFrame{{background:{theme.SURFACE_2};border-right:1px solid {LINE};}}")
        sv = QVBoxLayout(side)
        sv.setContentsMargins(10, 14, 10, 10)
        sv.setSpacing(2)
        cap = QLabel("FAVOURITES")
        cap.setFont(theme.font(8, 700))
        cap.setStyleSheet(f"color:{MUTED};padding:4px 10px;border:none;")
        sv.addWidget(cap)
        self.places = QListWidget()
        self.places.setIconSize(QSize(22, 22))
        self.places.setStyleSheet("QListWidget{border:none;background:transparent;}")
        for name, p in self.PLACES:
            it = QListWidgetItem(QIcon(tile_pixmap("folder", 22)), name)
            it.setData(Qt.ItemDataRole.UserRole, str(p))
            self.places.addItem(it)
        self.places.addItem(self._sep("THIS COMPUTER"))
        for name, p in (("Home", Path.home()), ("File system", Path("/"))):
            it = QListWidgetItem(QIcon(tile_pixmap("text", 22)), name)
            it.setData(Qt.ItemDataRole.UserRole, str(p))
            self.places.addItem(it)
        self.places.itemClicked.connect(lambda it: it.data(Qt.ItemDataRole.UserRole) and self.go(Path(it.data(Qt.ItemDataRole.UserRole))))
        sv.addWidget(self.places, 1)
        root.addWidget(side)

        # ------------------------------------------------ main column
        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(12, 10, 12, 10)
        bar.setSpacing(6)
        self.b_back, self.b_fwd, self.b_up = QPushButton("←"), QPushButton("→"), QPushButton("↑")
        for b in (self.b_back, self.b_fwd, self.b_up):
            b.setProperty("flat", True)
            b.setFixedWidth(36)
            bar.addWidget(b)
        self.path_edit = QLineEdit()
        self.path_edit.setMinimumWidth(180)
        self.path_edit.returnPressed.connect(lambda: self.go(Path(self.path_edit.text()).expanduser()))
        bar.addWidget(self.path_edit, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search files  (Ctrl+F)")
        self.search.setMinimumWidth(170)
        self.search.setMaximumWidth(260)
        self.search.setClearButtonEnabled(True)
        self.search.addAction(search_icon(), QLineEdit.ActionPosition.LeadingPosition)
        self._st = QTimer(self)
        self._st.setSingleShot(True)
        self._st.setInterval(180)
        self._st.timeout.connect(self.refresh)
        self.search.textChanged.connect(self._set_filter)
        bar.addWidget(self.search, 1)
        self.b_view = QPushButton("☰")
        self.b_view.setProperty("flat", True)
        self.b_view.setFixedWidth(36)
        self.b_view.setToolTip("Switch grid / list")
        self.b_new = QPushButton("＋")
        self.b_new.setToolTip("New folder")
        self.b_imp = QPushButton("Import")
        for b in (self.b_view, self.b_new, self.b_imp):
            bar.addWidget(b)
        main.addLayout(bar)
        self.b_back.clicked.connect(self.back)
        self.b_fwd.clicked.connect(self.forward)
        self.b_up.clicked.connect(lambda: self.go(self.cwd.parent))
        self.b_view.clicked.connect(self._toggle_view)
        self.b_new.clicked.connect(self.new_folder)
        self.b_imp.clicked.connect(self.import_files)

        self.list = DropList()
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setMovement(QListWidget.Movement.Static)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.setWordWrap(True)
        self.list.setUniformItemSizes(True)
        self.list.setStyleSheet("QListWidget{background:white;padding:8px;}")
        self.list.itemDoubleClicked.connect(self._open_item)
        self.list.itemSelectionChanged.connect(self._selection)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.dropped.connect(self._import_paths)
        main.addWidget(self.list, 1)
        self.status = QLabel("")
        self.status.setStyleSheet(f"color:{MUTED};padding:6px 14px;border-top:1px solid {LINE};")
        main.addWidget(self.status)
        root.addLayout(main, 1)

        # ------------------------------------------------ preview
        self.preview = QFrame()
        self.preview.setFixedWidth(270)
        self.preview.setStyleSheet(f".QFrame{{background:{theme.SURFACE_2};border-left:1px solid {LINE};}}")
        pv = QVBoxLayout(self.preview)
        pv.setContentsMargins(16, 18, 16, 16)
        pv.setSpacing(8)
        self.p_img = QLabel()
        self.p_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.p_img.setMinimumHeight(190)
        self.p_img.setStyleSheet("border:none;background:transparent;")
        self.p_name = QLabel("")
        self.p_name.setWordWrap(True)
        self.p_name.setFont(theme.font(11, 700))
        self.p_name.setStyleSheet("border:none;background:transparent;")
        self.p_meta = QLabel("")
        self.p_meta.setStyleSheet(f"color:{MUTED};border:none;background:transparent;")
        self.p_meta.setWordWrap(True)
        self.p_code = QPlainTextEdit()
        self.p_code.setReadOnly(True)
        self.p_code.setStyleSheet("QPlainTextEdit{background:white;border:1px solid #E3E8F0;border-radius:10px;font-family:'DejaVu Sans Mono',monospace;font-size:10px;padding:6px;}")
        self.p_code.hide()
        self.p_open = QPushButton("Open")
        self.p_open.setProperty("primary", True)
        self.p_open.clicked.connect(self._open_selected)
        pv.addWidget(self.p_img)
        pv.addWidget(self.p_name)
        pv.addWidget(self.p_meta)
        pv.addWidget(self.p_code, 1)
        pv.addStretch(1)
        pv.addWidget(self.p_open)
        root.addWidget(self.preview)
        self.preview.hide()
        self.refresh()

    @staticmethod
    def _sep(text):
        it = QListWidgetItem(text)
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        it.setFont(theme.font(8, 700))
        it.setForeground(Qt.GlobalColor.gray)
        return it

    def handle_args(self, path=None, **kw):
        if path:
            self.go(Path(path))

    # ------------------------------------------------------------ navigation
    def go(self, p: Path, push=True):
        p = Path(p)
        if not p.exists() or not p.is_dir():
            return
        self.cwd = p
        if push:
            self.hist = self.hist[:self.hi + 1] + [p]
            self.hi = len(self.hist) - 1
        self.search.blockSignals(True)
        self.search.clear()
        self.filter = ""
        self.search.blockSignals(False)
        self.refresh()

    def back(self):
        if self.hi > 0:
            self.hi -= 1
            self.go(self.hist[self.hi], push=False)

    def forward(self):
        if self.hi < len(self.hist) - 1:
            self.hi += 1
            self.go(self.hist[self.hi], push=False)

    def _set_filter(self, t):
        self.filter = t.strip().lower()
        if self.filter:
            self._st.start()                  # debounced: searches this folder and everything inside it
        else:
            self._st.stop()
            self.refresh()

    def _toggle_view(self):
        self.grid = not self.grid
        self.refresh()

    # ------------------------------------------------------------ listing
    def refresh(self):
        self.path_edit.setText(str(self.cwd))
        self.window_title = self.cwd.name or "/"
        self.b_back.setEnabled(self.hi > 0)
        self.b_fwd.setEnabled(self.hi < len(self.hist) - 1)
        self.b_up.setEnabled(self.cwd.parent != self.cwd)
        self.list.clear()
        searching = bool(self.filter)
        grid = self.grid and not searching          # results are easier to read as a list (shows the sub-folder)
        if grid:
            self.list.setViewMode(QListWidget.ViewMode.IconMode)
            self.list.setIconSize(QSize(64, 64))
            self.list.setGridSize(QSize(112, 112))
            self.list.setSpacing(4)
        else:
            self.list.setViewMode(QListWidget.ViewMode.ListMode)
            self.list.setIconSize(QSize(28, 28))
            self.list.setGridSize(QSize())
            self.list.setSpacing(0)
        hits = None
        try:
            if searching:
                hits, trunc = search_tree(self.cwd, self.filter)
                entries = [p for p, _ in hits]
            else:
                entries = [e for e in self.cwd.iterdir() if not e.name.startswith(".")]
        except PermissionError:
            self.status.setText("You don't have permission to open this folder")
            return
        if not searching:
            entries.sort(key=lambda e: (not e.is_dir(), e.name.lower()))
        thumbs = 0
        shown = 0
        for e in entries:
            kind = file_kind(e.name, e.is_dir())
            rel = ""
            if searching:
                r = e.parent.relative_to(self.cwd)
                rel = "" if str(r) == "." else f"   ·   {r}"
            it = QListWidgetItem(e.name + rel)
            sz = 64 if grid else 28
            if kind == "image" and thumbs < 80 and e.suffix.lower() in THUMB_EXT:
                pm = self._thumb(e, sz)
                thumbs += 1
                it.setIcon(QIcon(pm) if pm else QIcon(tile_pixmap("image", sz)))
            else:
                it.setIcon(QIcon(tile_pixmap(kind, sz)))
            it.setData(Qt.ItemDataRole.UserRole, str(e))
            if grid:
                it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            it.setToolTip(str(e))
            self.list.addItem(it)
            shown += 1
        if searching:
            self.status.setText((f"{shown} result{'s' if shown != 1 else ''} for “{self.filter}” in {self.cwd.name or '/'} and its folders"
                                 + ("  (showing the first matches)" if trunc else "")) if shown else f"No results for “{self.filter}”")
        else:
            self.status.setText(f"{shown} item{'s' if shown != 1 else ''}")
        self.preview.hide()

    @staticmethod
    def _thumb(path: Path, size: int):
        r = QImageReader(str(path))
        r.setAutoTransform(True)
        if r.size().isValid():
            r.setScaledSize(r.size().scaled(size * 2, size * 2, Qt.AspectRatioMode.KeepAspectRatio))
        img = r.read()
        if img.isNull():
            return None
        return QPixmap.fromImage(img).scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)

    # ------------------------------------------------------------ selection / preview
    def _selected_paths(self):
        return [Path(i.data(Qt.ItemDataRole.UserRole)) for i in self.list.selectedItems()]

    def _selection(self):
        sel = self._selected_paths()
        if not sel:
            self.preview.hide()
            return
        if len(sel) > 1:
            total = sum(p.stat().st_size for p in sel if p.is_file())
            self.status.setText(f"{len(sel)} selected · {human(total)}")
            self.preview.hide()
            return
        p = sel[0]
        self.preview.show()
        self.p_code.hide()
        self.p_img.clear()
        kind = file_kind(p.name, p.is_dir())
        self.p_name.setText(p.name)
        try:
            st = p.stat()
            when = time.strftime("%d %b %Y, %H:%M", time.localtime(st.st_mtime))
        except OSError:
            st, when = None, ""
        meta = []
        self.p_open.setText("Open")
        if p.is_dir():
            try:
                n = sum(1 for _ in p.iterdir())
            except OSError:
                n = 0
            meta.append(f"Folder · {n} items")
            self.p_img.setPixmap(tile_pixmap("folder", 96))
        elif kind == "image":
            pm = QPixmap(str(p))
            if not pm.isNull():
                meta.append(f"Image · {pm.width()}×{pm.height()}")
                self.p_img.setPixmap(pm.scaled(236, 200, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        elif p.suffix.lower() == ".pdf":
            n = pdf_page_count(str(p))
            meta.append(f"PDF · {n} page{'s' if n != 1 else ''}")
            img = render_pdf_page(str(p), 0, 0.42)
            if img:
                self.p_img.setPixmap(QPixmap.fromImage(img).scaled(220, 280, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            self.p_open.setText("Open PDF")
        elif kind in ("audio", "video"):
            meta.append("Audio" if kind == "audio" else "Video")
            self.p_img.setPixmap(tile_pixmap(kind, 96))
            self.p_open.setText("▶  Play")
        elif kind == "opa":
            meta.append("OPA app (Lua)")
            self.p_img.setPixmap(tile_pixmap("opa", 72))
            self.p_img.setMinimumHeight(90)
            try:
                self.p_code.setPlainText("\n".join(p.read_text(errors="replace").splitlines()[:40]))
                self.p_code.show()
            except Exception:
                pass
            self.p_open.setText("▶  Run")
        else:
            meta.append("Document")
            self.p_img.setPixmap(tile_pixmap("text", 80))
            if st and st.st_size < 200_000:
                try:
                    self.p_code.setPlainText("\n".join(p.read_text(errors="strict").splitlines()[:40]))
                    self.p_code.show()
                except Exception:
                    pass
        if kind != "opa":
            self.p_img.setMinimumHeight(190 if kind in ("image", "pdf") else 110)
        if st and not p.is_dir():
            meta.append(human(st.st_size))
        meta.append(when)
        self.p_meta.setText("\n".join(m for m in meta if m))

    # ------------------------------------------------------------ actions
    def _open_item(self, it):
        self._open(Path(it.data(Qt.ItemDataRole.UserRole)))

    def _open_selected(self):
        s = self._selected_paths()
        if s:
            self._open(s[0])

    def _open(self, p: Path):
        if p.is_dir():
            return self.go(p)
        d = self.ctx.desktop
        if d:
            d.open_path(str(p))

    def new_folder(self):
        name, ok = QInputDialog.getText(self, "New folder", "Folder name:", text="New folder")
        if ok and name.strip():
            try:
                (self.cwd / name.strip()).mkdir(exist_ok=False)
            except Exception as e:
                QMessageBox.warning(self, "Couldn't create folder", str(e))
            self.refresh()

    def import_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Import files into this folder", str(Path.home()))
        self._import_paths(files)

    def _import_paths(self, paths):
        n = 0
        for f in paths:
            src = Path(f)
            dst = self.cwd / src.name
            i = 1
            while dst.exists():
                dst = self.cwd / f"{src.stem} ({i}){src.suffix}"
                i += 1
            try:
                shutil.copytree(src, dst) if src.is_dir() else shutil.copy2(src, dst)
                n += 1
            except Exception:
                pass
        if n:
            self.refresh()
            if self.ctx.desktop:
                self.ctx.desktop.toast("Files", f"Imported {n} item{'s' if n != 1 else ''}", "files")

    def _menu(self, pos):
        sel = self._selected_paths()
        m = QMenu(self)
        if sel:
            m.addAction("Open", lambda: self._open(sel[0]))
            m.addAction("Rename…", lambda: self.rename(sel[0]))
            m.addAction("Move to Trash", lambda: self.trash(sel))
            m.addSeparator()
            m.addAction("Copy path", lambda: __import__("PyQt6.QtWidgets", fromlist=["QApplication"]).QApplication.clipboard().setText(str(sel[0])))
        m.addAction("New folder", self.new_folder)
        m.addAction("Import files…", self.import_files)
        m.addAction("Refresh", self.refresh)
        m.exec(self.list.mapToGlobal(pos))

    def rename(self, p: Path):
        name, ok = QInputDialog.getText(self, "Rename", "New name:", text=p.name)
        if ok and name.strip() and name != p.name:
            try:
                p.rename(p.with_name(name.strip()))
            except Exception as e:
                QMessageBox.warning(self, "Couldn't rename", str(e))
            self.refresh()

    def trash(self, paths):
        TRASH.mkdir(parents=True, exist_ok=True)
        for p in paths:
            try:
                shutil.move(str(p), str(TRASH / f"{int(time.time())}_{p.name}"))
            except Exception as e:
                QMessageBox.warning(self, "Couldn't move to Trash", str(e))
        self.refresh()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_F and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.search.setFocus()
            self.search.selectAll()
        elif e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self._selected_paths():
            self.trash(self._selected_paths())
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._selected_paths():
            self._open(self._selected_paths()[0])
        else:
            super().keyPressEvent(e)


def create(ctx, path=None, **kw):
    return FilesApp(ctx, path)
