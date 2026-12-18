"""In-app UI that replaces every OS-level popup.

Nothing here ever creates a native window: menus, dialogs, tooltips, combo-box lists, the file picker and the
colour picker are all ordinary widgets drawn *inside* the CloudOS window (as overlays on the top-level shell).

The classes are drop-in stand-ins for the Qt ones the apps used before:

    QMenu, QMessageBox, QInputDialog, QFileDialog, QColorDialog, QComboBox

so an app only needs to import them from here instead of PyQt6.QtWidgets. Calls are modal-blocking like Qt's.
"""
import fnmatch
import os
import re
import string
from pathlib import Path
from PyQt6.QtCore import Qt, QEvent, QEventLoop, QTimer, QPoint, QPointF, QRect, QRectF, QSize
from PyQt6.QtGui import QColor, QPainter, QPen, QFontMetrics, QCursor, QIcon
from PyQt6.QtWidgets import (QWidget, QApplication, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
                             QListWidget, QListWidgetItem, QFrame, QComboBox as _QComboBox, QSlider, QPlainTextEdit,
                             QTextEdit, QAbstractItemView)
from . import theme
from .theme import font, INK, MUTED, LINE, NAVY, USERDATA
from .icons import tile_pixmap, file_kind

SOFT = QColor("#E6EEFF")


# =============================================================================== host + modal base
def _host(parent=None):
    """The single top-level window everything is drawn inside."""
    w = parent.window() if isinstance(parent, QWidget) else None
    if w is None or not w.isVisible():
        w = QApplication.activeWindow()
    if w is None:
        for t in QApplication.topLevelWidgets():
            if t.isVisible():
                w = t
                break
    return w


class _Layer(QWidget):
    """Full-window overlay that runs its own little event loop so callers can block, like Qt's static dialogs."""
    dim = True

    def __init__(self, parent=None):
        host = _host(parent)
        super().__init__(host)
        self.host = host
        self.result = None
        self._loop = None
        self._cancel = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if host is not None:
            host.installEventFilter(self)
            self.setGeometry(host.rect())

    def eventFilter(self, obj, ev):
        if obj is self.host and ev.type() == QEvent.Type.Resize:
            self.setGeometry(self.host.rect())
            self.relayout()
        return False

    def relayout(self):
        pass

    def run(self):
        if self.host is None:
            return self._cancel
        self.relayout()
        self.show()
        self.raise_()
        self.setFocus()
        self._loop = QEventLoop()
        app = QApplication.instance()
        app.aboutToQuit.connect(self._loop.quit)
        self._loop.exec()
        try:
            app.aboutToQuit.disconnect(self._loop.quit)
        except Exception:
            pass
        self.host.removeEventFilter(self)
        self.hide()
        self.deleteLater()
        return self.result

    def finish(self, result):
        self.result = result
        if self._loop is not None:
            self._loop.quit()

    def paintEvent(self, e):
        if self.dim:
            QPainter(self).fillRect(self.rect(), QColor(4, 10, 30, 130))

    def mousePressEvent(self, e):
        e.accept()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.finish(self._cancel)
        else:
            e.accept()


# =============================================================================== menus
class Action:
    def __init__(self, text="", slot=None, sep=False):
        self.text, self.slot, self.sep = text, slot, sep
        self.enabled, self.checked = True, False

    def setEnabled(self, b):
        self.enabled = bool(b)

    def isEnabled(self):
        return self.enabled

    def setChecked(self, b):
        self.checked = bool(b)


class _MenuLayer(_Layer):
    dim = False
    ROW, SEP, PAD = 32, 13, 6

    def __init__(self, menu, gpos):
        super().__init__(menu.parent)
        self.menu, self.gpos = menu, gpos
        self.hover = -1
        self.scroll = 0
        self.setMouseTracking(True)
        self.panel = QRect()

    def _content_h(self):
        return sum(self.SEP if a.sep else self.ROW for a in self.menu.items)

    def relayout(self):
        m = self.menu
        W, H = self.host.width(), self.host.height()
        sz = m.sizeHint()
        h = min(sz.height(), H - 12)
        p = self.host.mapFromGlobal(self.gpos)
        x = max(6, min(p.x(), W - sz.width() - 6))
        y = p.y()
        if y + h + 6 > H:
            y = p.y() - h if p.y() - h >= 6 else H - h - 6
        self.panel = QRect(x, max(6, y), sz.width(), h)

    def _rows(self):
        y = self.panel.top() + self.PAD - self.scroll
        for i, a in enumerate(self.menu.items):
            hh = self.SEP if a.sep else self.ROW
            yield i, a, QRect(self.panel.left() + self.PAD, y, self.panel.width() - 2 * self.PAD, hh)
            y += hh

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.panel)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(8, 0, -1):                      # soft shadow
            p.setBrush(QColor(2, 12, 40, 6))
            p.drawRoundedRect(r.adjusted(-i, -i + 4, i, i + 4), 12 + i, 12 + i)
        p.setBrush(QColor(theme.pal.surface))
        p.setPen(QPen(QColor(theme.pal.line), 1))
        p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), 12, 12)
        p.setClipRect(self.panel.adjusted(0, 3, 0, -3))
        f = font(10, 500)
        p.setFont(f)
        for i, a, rr in self._rows():
            if rr.bottom() < self.panel.top() or rr.top() > self.panel.bottom():
                continue
            if a.sep:
                p.setPen(QPen(QColor(theme.pal.line), 1))
                p.drawLine(rr.left() + 6, rr.center().y(), rr.right() - 6, rr.center().y())
                continue
            if i == self.hover and a.enabled:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(theme.pal.soft))
                p.drawRoundedRect(QRectF(rr), 8, 8)
            p.setPen(QColor(theme.pal.ink) if a.enabled else QColor(theme.pal.dis_text))
            if a.checked:
                p.drawText(QRect(rr.left() + 8, rr.top(), 18, rr.height()), Qt.AlignmentFlag.AlignCenter, "✓")
            p.drawText(QRect(rr.left() + 28, rr.top(), rr.width() - 36, rr.height()), Qt.AlignmentFlag.AlignVCenter, a.text)

    def _at(self, pos):
        if not self.panel.contains(pos):
            return -1
        for i, a, rr in self._rows():
            if not a.sep and rr.contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, e):
        i = self._at(e.position().toPoint())
        if i != self.hover:
            self.hover = i
            self.update()

    def mousePressEvent(self, e):
        pos = e.position().toPoint()
        if not self.panel.contains(pos):
            return self.finish(None)
        i = self._at(pos)
        if i >= 0 and self.menu.items[i].enabled:
            self.finish(self.menu.items[i])

    def wheelEvent(self, e):
        maxs = max(0, self._content_h() + 2 * self.PAD - self.panel.height())
        self.scroll = max(0, min(maxs, self.scroll - e.angleDelta().y() // 2))
        self.update()

    def keyPressEvent(self, e):
        items = self.menu.items
        k = e.key()
        if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if k == Qt.Key.Key_Down else -1
            i = self.hover
            for _ in range(len(items)):
                i = (i + step) % len(items)
                if not items[i].sep and items[i].enabled:
                    self.hover = i
                    break
            self.update()
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if 0 <= self.hover < len(items):
                self.finish(items[self.hover])
        else:
            super().keyPressEvent(e)


class Menu:
    """QMenu look-alike: addAction(text, slot) / addSeparator() / exec(globalPos) -> Action | None."""

    def __init__(self, parent=None):
        self.parent = parent
        self.items = []
        self.min_width = 0

    def addAction(self, text, slot=None):
        a = Action(text, slot)
        self.items.append(a)
        return a

    def addSeparator(self):
        self.items.append(Action(sep=True))

    def sizeHint(self):
        fm = QFontMetrics(font(10, 500))
        w = max([fm.horizontalAdvance(a.text) for a in self.items if not a.sep] + [90]) + 28 + 36 + 12
        h = sum(_MenuLayer.SEP if a.sep else _MenuLayer.ROW for a in self.items) + 2 * _MenuLayer.PAD
        return QSize(max(w, self.min_width), h)

    def exec(self, gpos=None):
        if not self.items:
            return None
        if gpos is None:
            gpos = QCursor.pos()
        act = _MenuLayer(self, QPoint(gpos)).run()
        if act is not None and act.slot:
            act.slot()
        return act


QMenu = Menu


# =============================================================================== combo box
class QComboBox(_QComboBox):
    """Same API as Qt's combo box, but the list opens as an in-window menu instead of an OS popup."""
    _open = False

    def showPopup(self):
        if self._open or self.count() == 0:
            return
        self._open = True
        try:
            m = Menu(self)
            m.min_width = self.width()
            for i in range(self.count()):
                a = m.addAction(self.itemText(i))
                a.index, a.checked = i, i == self.currentIndex()
            act = m.exec(self.mapToGlobal(QPoint(0, self.height() + 4)))
            if act is not None:
                self.setCurrentIndex(act.index)
        finally:
            self._open = False

    def hidePopup(self):
        pass


# =============================================================================== dialog card
class _Card(_Layer):
    def __init__(self, parent, title, width=430, fixed_h=None):
        super().__init__(parent)
        self.cw, self.fixed_h = width, fixed_h
        self.card = QFrame(self)
        self.card.setObjectName("dlgcard")
        self.card.setStyleSheet("#dlgcard{background:white;border-radius:18px;}")
        self.v = QVBoxLayout(self.card)
        self.v.setContentsMargins(24, 20, 24, 18)
        self.v.setSpacing(12)
        t = QLabel(title)
        t.setFont(font(13, 700))
        t.setStyleSheet(f"color:{INK};")
        self.v.addWidget(t)
        self.btn_row = None

    def label(self, text, muted=True):
        l = QLabel(text)
        l.setWordWrap(True)
        l.setFont(font(10.5))
        l.setStyleSheet(f"color:{MUTED if muted else INK};")
        self.v.addWidget(l)
        return l

    def buttons(self, specs):
        """specs: [(text, value, style)] style = 'primary' | 'flat' | None. The last 'primary' is the default."""
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        self.default_btn = None
        for text, value, style in specs:
            b = QPushButton(text)
            b.setMinimumHeight(40)
            b.setMinimumWidth(92)
            if style:
                b.setProperty(style, True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, v=value: self.on_button(v))
            if style == "primary":
                self.default_btn = b
            row.addWidget(b)
        self.v.addLayout(row)

    def on_button(self, value):
        self.finish(value)

    def relayout(self):
        w = min(self.cw, self.width() - 40)
        self.card.setFixedWidth(w)
        if self.fixed_h:
            h = min(self.fixed_h, self.height() - 40)
        else:
            self.v.activate()
            h = max(self.v.sizeHint().height(), self.v.heightForWidth(w))
        self.card.setFixedHeight(h)
        self.card.move((self.width() - w) // 2, max(20, (self.height() - h) // 2 - 20))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(4, 10, 30, 130))
        r = QRectF(self.card.geometry())
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(14, 0, -1):
            p.setBrush(QColor(0, 6, 28, 8))
            p.drawRoundedRect(r.adjusted(-i, -i + 8, i, i + 8), 18 + i, 18 + i)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.default_btn is not None:
            self.default_btn.click()
        else:
            super().keyPressEvent(e)


# =============================================================================== message / question / text
def message(parent, title, text):
    d = _Card(parent, title)
    d._cancel = None
    d.label(text)
    d.buttons([("OK", None, "primary")])
    d.run()


def confirm(parent, title, text, yes="Yes", no="No") -> bool:
    d = _Card(parent, title)
    d._cancel = False
    d.label(text)
    d.buttons([(no, False, "flat"), (yes, True, "primary")])
    return bool(d.run())


def get_text(parent, title, label, text="", password=False):
    d = _Card(parent, title)
    d._cancel = None
    d.label(label)
    edit = QLineEdit(text)
    edit.setMinimumHeight(42)
    if password:
        edit.setEchoMode(QLineEdit.EchoMode.Password)
    d.v.addWidget(edit)
    d.buttons([("Cancel", None, "flat"), ("OK", "ok", "primary")])
    edit.returnPressed.connect(lambda: d.finish("ok"))
    edit.selectAll()
    QTimer.singleShot(0, edit.setFocus)
    r = d.run()
    return (edit.text(), True) if r == "ok" else ("", False)
    # (edit is read before deleteLater() has run, so this is safe)


class QMessageBox:
    class StandardButton:
        Yes, No, Ok, Cancel = 16384, 65536, 1024, 4194304

    @staticmethod
    def warning(parent, title, text, *a, **k):
        message(parent, title, text)

    information = critical = warning

    @staticmethod
    def question(parent, title, text, *a, **k):
        S = QMessageBox.StandardButton
        return S.Yes if confirm(parent, title, text) else S.No


class QInputDialog:
    @staticmethod
    def getText(parent, title, label, *a, text="", **k):
        return get_text(parent, title, label, text)


# =============================================================================== colour picker
PALETTE = ["#012652", "#1F6FEB", "#2F6BFF", "#10B5D8", "#10B981", "#65A30D", "#FFC857", "#F28A2E",
           "#E5484D", "#F0508C", "#7B5CFF", "#4B5B78", "#0E1420", "#3B4A66", "#8C99AE", "#FFFFFF"]


def get_color(parent, initial, title="Choose a colour"):
    d = _Card(parent, title, width=440)
    d._cancel = None
    cur = {"c": QColor(initial) if QColor(initial).isValid() else QColor("#012652")}

    class Preview(QWidget):
        def paintEvent(s, e):
            p = QPainter(s)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(LINE), 1))
            p.setBrush(cur["c"])
            p.drawRoundedRect(QRectF(s.rect()).adjusted(.5, .5, -.5, -.5), 12, 12)

    prev = Preview()
    prev.setFixedHeight(64)
    d.v.addWidget(prev)
    sliders, hexe = [], QLineEdit()
    for name in "RGB":
        r = QHBoxLayout()
        l = QLabel(name)
        l.setFixedWidth(14)
        l.setStyleSheet(f"color:{MUTED};")
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(0, 255)
        r.addWidget(l)
        r.addWidget(s, 1)
        d.v.addLayout(r)
        sliders.append(s)
    busy = {"on": False}

    def sync():
        busy["on"] = True
        c = cur["c"]
        for s, v in zip(sliders, (c.red(), c.green(), c.blue())):
            s.setValue(v)
        if not hexe.hasFocus():
            hexe.setText(c.name().upper())
        busy["on"] = False
        prev.update()

    def from_sliders():
        if not busy["on"]:
            cur["c"] = QColor(*[s.value() for s in sliders])
            sync()

    for s in sliders:
        s.valueChanged.connect(from_sliders)

    def from_hex(t):
        c = QColor(t if t.startswith("#") else "#" + t)
        if c.isValid() and len(t.lstrip("#")) in (3, 6):
            cur["c"] = c
            sync()
    hexe.textEdited.connect(from_hex)
    hexe.setMinimumHeight(40)
    d.v.addWidget(hexe)
    sw = QHBoxLayout()
    sw.setSpacing(6)
    for col in PALETTE:
        b = QPushButton()
        b.setFixedSize(28, 28)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setStyleSheet(f"QPushButton{{background:{col};border:1px solid {LINE};border-radius:14px;padding:0;min-height:0;}}")
        b.clicked.connect(lambda _=False, c=col: (cur.__setitem__("c", QColor(c)), sync()))
        sw.addWidget(b)
    d.v.addLayout(sw)
    d.buttons([("Cancel", None, "flat"), ("Select", "ok", "primary")])
    sync()
    r = d.run()
    return QColor(cur["c"]) if r == "ok" else QColor()


class QColorDialog:
    @staticmethod
    def getColor(initial=None, parent=None, title="Choose a colour", *a, **k):
        return get_color(parent, initial if initial is not None else QColor("#012652"), title)


# =============================================================================== search helpers
def search_icon():
    """Magnifier icon for search boxes (drawn, so it needs no image files)."""
    from PyQt6.QtGui import QPixmap, QIcon
    pm = QPixmap(40, 40)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#8C99AE"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawEllipse(QRectF(4, 4, 8.5, 8.5))
    p.drawLine(QPointF(11, 11), QPointF(16, 16))
    p.end()
    return QIcon(pm)


def search_tree(root, query, limit=300, seconds=1.2):
    """Case-insensitive name search under `root` (all sub-folders). Returns ([(Path, is_dir)], truncated)."""
    import time
    q, out, t0 = query.lower(), [], time.monotonic()
    root = Path(root)
    truncated = False
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name, isd in [(d, True) for d in dirnames] + [(f, False) for f in sorted(filenames)]:
            if name.startswith("."):
                continue
            if q in name.lower():
                out.append((Path(dirpath) / name, isd))
        if len(out) >= limit or time.monotonic() - t0 > seconds:
            truncated = True
            break
    out.sort(key=lambda x: (len(x[0].relative_to(root).parts), not x[1], x[0].name.lower()))
    return out[:limit], truncated


# =============================================================================== file picker
def _parse_filter(flt):
    out = []
    for part in (flt or "").split(";;"):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(.*?)\((.*)\)\s*$", part)
        if m:
            out.append((part, m.group(2).split() or ["*"]))
        else:
            out.append((part, part.split() or ["*"]))
    return out or [("All files (*)", ["*"])]


def _places():
    out = [("CloudOS", USERDATA)]
    for n in ("Documents", "Pictures", "Music", "Videos", "Apps", "Downloads"):
        out.append((n, USERDATA / n))
    home = Path.home()
    out.append(("—", None))
    out.append(("This computer", home))
    for n in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"):
        if (home / n).is_dir():
            out.append((n, home / n))
    if os.name == "nt":
        out.append(("—", None))
        for l in string.ascii_uppercase:
            if os.path.exists(f"{l}:\\"):
                out.append((f"Drive {l}:", Path(f"{l}:\\")))
    else:
        out.append(("—", None))
        out.append(("Root", Path("/")))
    return out


class _FileDialog(_Card):
    def __init__(self, parent, title, directory, flt, mode):
        super().__init__(parent, title, width=860, fixed_h=560)
        self._cancel = None
        self.mode = mode                      # "open" | "multi" | "save"
        self.filters = _parse_filter(flt)
        d = Path(directory) if directory else USERDATA
        self.save_name = ""
        if d.is_file() or (not d.exists() and d.suffix):
            self.save_name = d.name
            d = d.parent
        self.cwd = d if d.is_dir() else USERDATA
        self.v.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.up = QPushButton("↑")
        self.up.setProperty("compact", True)
        self.up.setFixedSize(40, 38)
        self.up.clicked.connect(lambda: self.go(self.cwd.parent))
        self.path = QLineEdit()
        self.path.setMinimumHeight(38)
        self.path.returnPressed.connect(self._typed_path)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search this folder")
        self.search.setMinimumHeight(38)
        self.search.setFixedWidth(230)
        self.search.setClearButtonEnabled(True)
        self.search.addAction(search_icon(), QLineEdit.ActionPosition.LeadingPosition)
        self._st = QTimer(self)
        self._st.setSingleShot(True)
        self._st.setInterval(180)
        self._st.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda _: self._st.start())
        top.addWidget(self.up)
        top.addWidget(self.path, 1)
        top.addWidget(self.search)
        self.v.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(10)
        self.side = QListWidget()
        self.side.setFixedWidth(170)
        self.side.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for name, p in _places():
            it = QListWidgetItem(name)
            if p is None:
                it.setFlags(Qt.ItemFlag.NoItemFlags)
                it.setSizeHint(QSize(10, 8))
                it.setText("")
            else:
                it.setData(Qt.ItemDataRole.UserRole, str(p))
            self.side.addItem(it)
        self.side.itemClicked.connect(lambda it: it.data(Qt.ItemDataRole.UserRole) and self.go(Path(it.data(Qt.ItemDataRole.UserRole))))
        body.addWidget(self.side)
        self.list = QListWidget()
        self.list.setIconSize(QSize(22, 22))
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if mode == "multi"
                                   else QAbstractItemView.SelectionMode.SingleSelection)
        self.list.itemSelectionChanged.connect(self._sel)
        self.list.itemDoubleClicked.connect(lambda it: self._activate(it))
        body.addWidget(self.list, 1)
        self.v.addLayout(body, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.name = QLineEdit(self.save_name)
        self.name.setMinimumHeight(38)
        self.name.setPlaceholderText("File name" if mode == "save" else "Selected file")
        self.name.setReadOnly(mode != "save")
        self.name.returnPressed.connect(self._accept)
        self.flt = QComboBox()
        self.flt.addItems([f[0] for f in self.filters])
        self.flt.setMinimumWidth(230)
        self.flt.setMinimumHeight(38)
        self.flt.currentIndexChanged.connect(lambda _: self.refresh())
        bottom.addWidget(self.name, 1)
        bottom.addWidget(self.flt)
        self.v.addLayout(bottom)
        self.buttons([("Cancel", None, "flat"), ("Save" if mode == "save" else "Open", "ok", "primary")])
        self.refresh()

    def on_button(self, value):
        if value == "ok":
            self._accept()
        else:
            self.finish(None)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return self._accept()
        super().keyPressEvent(e)

    # ---- navigation
    def go(self, p: Path):
        try:
            p = Path(p)
            if p.is_dir():
                list(os.scandir(p))        # permission check
                self.cwd = p
        except Exception:
            pass
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.refresh()

    def _typed_path(self):
        p = Path(self.path.text().strip().strip('"'))
        if p.is_dir():
            self.go(p)
        elif p.parent.is_dir():
            self.go(p.parent)
            self.name.setText(p.name)

    def _patterns(self):
        return self.filters[max(0, self.flt.currentIndex())][1]

    def refresh(self):
        self.path.setText(str(self.cwd))
        self.up.setEnabled(self.cwd.parent != self.cwd)
        self.list.clear()
        pats = self._patterns()
        q = self.search.text().strip()
        rows = []
        if q:
            res, trunc = search_tree(self.cwd, q)
            for p, isd in res:
                if isd or any(fnmatch.fnmatch(p.name.lower(), pt.lower()) for pt in pats):
                    rel = p.parent.relative_to(self.cwd)
                    rows.append((p.name if str(rel) == "." else f"{p.name}   ·   {rel}", str(p), isd, p.name))
        else:
            dirs, files = [], []
            try:
                for e in os.scandir(self.cwd):
                    if e.name.startswith("."):
                        continue
                    try:
                        isd = e.is_dir()
                    except OSError:
                        continue
                    if isd:
                        dirs.append(e)
                    elif any(fnmatch.fnmatch(e.name.lower(), pt.lower()) for pt in pats):
                        files.append(e)
            except Exception:
                pass
            for e in sorted(dirs, key=lambda x: x.name.lower()) + sorted(files, key=lambda x: x.name.lower()):
                rows.append((e.name, e.path, e in dirs, e.name))
        for text, path, isd, name in rows:
            it = QListWidgetItem(text)
            it.setIcon(QIcon(tile_pixmap(file_kind(name, isd), 22)))
            it.setData(Qt.ItemDataRole.UserRole, (path, isd))
            it.setToolTip(path)
            self.list.addItem(it)
        if q and not rows:
            it = QListWidgetItem(f"No results for “{q}”")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)

    def _sel(self):
        its = self.list.selectedItems()
        its = [i for i in its if i.data(Qt.ItemDataRole.UserRole)]
        if its and (self.mode != "save" or not its[0].data(Qt.ItemDataRole.UserRole)[1]):
            self.name.setText("; ".join(Path(i.data(Qt.ItemDataRole.UserRole)[0]).name for i in its))

    def _activate(self, it):
        if not it.data(Qt.ItemDataRole.UserRole):
            return
        path, isd = it.data(Qt.ItemDataRole.UserRole)
        if isd:
            self.go(Path(path))
        else:
            self._accept()

    def _accept(self):
        its = [i for i in self.list.selectedItems() if i.data(Qt.ItemDataRole.UserRole)]
        if self.mode != "save":
            if len(its) == 1 and its[0].data(Qt.ItemDataRole.UserRole)[1]:
                return self.go(Path(its[0].data(Qt.ItemDataRole.UserRole)[0]))
            files = [i.data(Qt.ItemDataRole.UserRole)[0] for i in its if not i.data(Qt.ItemDataRole.UserRole)[1]]
            if files:
                self.finish(files)
            return
        name = self.name.text().strip()
        if not name:
            return
        p = self.cwd / name
        if p.is_dir():
            self.name.clear()
            return self.go(p)
        pats = self._patterns()
        if not p.suffix and len(pats) == 1 and pats[0].startswith("*.") and "*" not in pats[0][2:]:
            p = p.with_name(p.name + pats[0][1:])
        if p.exists() and not confirm(self, "Replace file?", f"“{p.name}” already exists. Replace it?", "Replace", "Cancel"):
            return
        self.finish([str(p)])


def _file_dialog(parent, title, directory, flt, mode):
    r = _FileDialog(parent, title, directory, flt, mode).run()
    return r or []


class QFileDialog:
    @staticmethod
    def getOpenFileName(parent=None, caption="Open", directory="", filter="", *a, **k):
        r = _file_dialog(parent, caption, directory, filter, "open")
        return (r[0] if r else "", filter if r else "")

    @staticmethod
    def getOpenFileNames(parent=None, caption="Open", directory="", filter="", *a, **k):
        r = _file_dialog(parent, caption, directory, filter, "multi")
        return (r, filter if r else "")

    @staticmethod
    def getSaveFileName(parent=None, caption="Save", directory="", filter="", *a, **k):
        r = _file_dialog(parent, caption, directory, filter, "save")
        return (r[0] if r else "", filter if r else "")


# =============================================================================== tooltips + text-edit menus
class _Tip(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setStyleSheet(f"background:{NAVY};color:white;border-radius:8px;padding:6px 10px;")
        self.setFont(font(9.5, 500))
        self.hide()


class _Manager:
    """App-wide event filter: swaps native tooltips and text-edit right-click menus for in-window ones."""

    def __init__(self):
        from PyQt6.QtCore import QObject
        outer = self

        class F(QObject):
            def eventFilter(s, obj, ev):
                return outer.filter(obj, ev)
        self.f = F()
        self.tip = None
        self.owner = None
        self.timer = QTimer()
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._hide)

    def _hide(self):
        if self.tip is not None:
            self.tip.hide()

    def _tip_text(self, obj, ev):
        t = obj.toolTip() if isinstance(obj, QWidget) else ""
        if not t and isinstance(obj.parent(), QAbstractItemView) and obj.parent().viewport() is obj:
            idx = obj.parent().indexAt(ev.pos())
            t = idx.data(Qt.ItemDataRole.ToolTipRole) if idx.isValid() else ""
        return t or ""

    def filter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Type.ToolTip and isinstance(obj, QWidget):
            text = self._tip_text(obj, ev)
            if not text:
                return False
            host = obj.window()
            if self.tip is None or self.tip.parent() is not host:
                self.tip = _Tip(host)
            self.tip.setText(text)
            self.tip.adjustSize()
            p = host.mapFromGlobal(ev.globalPos()) + QPoint(14, 20)
            x = max(4, min(p.x(), host.width() - self.tip.width() - 4))
            y = p.y() if p.y() + self.tip.height() < host.height() - 4 else p.y() - self.tip.height() - 34
            self.tip.move(x, max(4, y))
            self.tip.show()
            self.tip.raise_()
            self.owner = obj
            self.timer.start(5000)
            return True
        if t in (QEvent.Type.MouseButtonPress, QEvent.Type.Wheel, QEvent.Type.KeyPress, QEvent.Type.Leave):
            if self.tip is not None and self.tip.isVisible() and (t != QEvent.Type.Leave or obj is self.owner):
                self._hide()
            return False
        if t == QEvent.Type.ContextMenu and isinstance(obj, QWidget):
            w = obj
            if not isinstance(w, (QLineEdit, QPlainTextEdit, QTextEdit)):
                par = obj.parent()
                if isinstance(par, (QPlainTextEdit, QTextEdit)) and par.viewport() is obj:
                    w = par
                else:
                    return False
            if w.contextMenuPolicy() != Qt.ContextMenuPolicy.DefaultContextMenu:
                return False
            self._edit_menu(w, ev.globalPos())
            return True
        return False

    def _edit_menu(self, w, gpos):
        ro = w.isReadOnly()
        if isinstance(w, QLineEdit):
            has = w.hasSelectedText()
            pw = w.echoMode() != QLineEdit.EchoMode.Normal
        else:
            has, pw = w.textCursor().hasSelection(), False
        m = Menu(w)
        m.addAction("Cut", w.cut).setEnabled(has and not ro and not pw)
        m.addAction("Copy", w.copy).setEnabled(has and not pw)
        m.addAction("Paste", w.paste).setEnabled(not ro and bool(QApplication.clipboard().text()))
        m.addSeparator()
        m.addAction("Select all", w.selectAll)
        m.exec(gpos)
        w.setFocus()


_mgr = None


def install(app=None):
    """Call once after QApplication exists."""
    global _mgr
    if _mgr is None:
        _mgr = _Manager()
        (app or QApplication.instance()).installEventFilter(_mgr.f)
