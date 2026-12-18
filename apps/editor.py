"""Notepad: edits text and .opa (Lua) files with syntax highlighting, and runs .opa apps."""
import re
from pathlib import Path
from PyQt6.QtCore import Qt, QRegularExpression, QRect, QSize
from PyQt6.QtGui import (QColor, QFont, QPainter, QSyntaxHighlighter, QTextCharFormat, QTextFormat, QKeySequence,
                         QShortcut, QFontDatabase)
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit, QFileDialog,
                             QMessageBox, QTextEdit)
from core import theme
from core.inapp import QFileDialog, QMessageBox   # in-window UI instead of OS dialogs
from core.theme import USERDATA

LUA_KW = ("and break do else elseif end false for function goto if in local nil not or repeat return then true until while").split()
LUA_API = ("cloud print pairs ipairs tostring tonumber type table string math select pcall error assert").split()


def _fmt(color, bold=False, italic=False):
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Weight.Bold)
    f.setFontItalic(italic)
    return f


class LuaHighlighter(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        self.rules = [
            (QRegularExpression(r"\b\d+(\.\d+)?\b"), _fmt("#D97706")),
            (QRegularExpression(r"\b(" + "|".join(LUA_API) + r")\b"), _fmt("#0E7490")),
            (QRegularExpression(r"\b(" + "|".join(LUA_KW) + r")\b"), _fmt("#7C3AED", True)),
            (QRegularExpression(r"\"([^\"\\]|\\.)*\"|'([^'\\]|\\.)*'"), _fmt("#15803D")),
            (QRegularExpression(r"--[^\n]*"), _fmt("#8A97AB", italic=True)),
        ]
        self.enabled = True

    def highlightBlock(self, text):
        if not self.enabled:
            return
        for rx, fmt in self.rules:
            it = rx.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), fmt)


class Gutter(QWidget):
    def __init__(self, ed):
        super().__init__(ed)
        self.ed = ed

    def sizeHint(self):
        return QSize(self.ed.gutter_width(), 0)

    def paintEvent(self, e):
        self.ed.paint_gutter(e)


class CodeEdit(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        f = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        f.setPointSize(11)
        self.setFont(f)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 2)
        self.setStyleSheet("QPlainTextEdit{border:none;border-radius:0;background:#FBFCFE;padding:6px;}")
        self.gutter = Gutter(self)
        self.blockCountChanged.connect(lambda: self.setViewportMargins(self.gutter_width(), 0, 0, 0))
        self.updateRequest.connect(self._upd)
        self.cursorPositionChanged.connect(self._hl_line)
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)
        self._hl_line()

    def gutter_width(self):
        return 18 + self.fontMetrics().horizontalAdvance("9") * len(str(max(1, self.blockCount())))

    def _upd(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cr = self.contentsRect()
        self.gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def paint_gutter(self, ev):
        p = QPainter(self.gutter)
        p.fillRect(ev.rect(), QColor(theme.pal.surface2))
        b = self.firstVisibleBlock()
        n = b.blockNumber()
        top = round(self.blockBoundingGeometry(b).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(b).height())
        cur = self.textCursor().blockNumber()
        while b.isValid() and top <= ev.rect().bottom():
            if b.isVisible() and bottom >= ev.rect().top():
                p.setPen(QColor("#2F6BFF") if n == cur else QColor(theme.pal.faint))
                p.drawText(0, top, self.gutter.width() - 8, self.fontMetrics().height(), Qt.AlignmentFlag.AlignRight, str(n + 1))
            b = b.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(b).height())
            n += 1

    def _hl_line(self):
        sel = QTextEdit.ExtraSelection()
        sel.format.setBackground(QColor(theme.pal.soft))
        sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        sel.cursor = self.textCursor()
        sel.cursor.clearSelection()
        self.setExtraSelections([sel])

    def keyPressEvent(self, e):
        # keep indentation on Enter
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            line = self.textCursor().block().text()
            indent = re.match(r"\s*", line).group(0)
            extra = "  " if re.search(r"\b(then|do|function\b.*\)|else|repeat)\s*$", line) else ""
            super().keyPressEvent(e)
            self.insertPlainText(indent + extra)
            return
        if e.key() == Qt.Key.Key_Tab:
            self.insertPlainText("  ")
            return
        super().keyPressEvent(e)


class EditorApp(QWidget):
    def __init__(self, ctx, path=None):
        super().__init__()
        self.ctx = ctx
        self.path: Path | None = None
        self.window_title = "Notepad"
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(12, 8, 12, 8)
        bar.setSpacing(6)
        self.b_new, self.b_open, self.b_save = QPushButton("New"), QPushButton("Open…"), QPushButton("Save")
        self.b_run = QPushButton("▶  Run")
        self.b_run.setProperty("primary", True)
        self.name = QLabel("untitled")
        self.name.setStyleSheet(f"color:{theme.MUTED};font-weight:600;")
        for b in (self.b_new, self.b_open, self.b_save):
            bar.addWidget(b)
        bar.addSpacing(10)
        bar.addWidget(self.name, 1)
        bar.addWidget(self.b_run)
        v.addLayout(bar)
        self.edit = CodeEdit()
        self.hl = LuaHighlighter(self.edit.document())
        v.addWidget(self.edit, 1)
        self.status = QLabel("")
        self.status.setStyleSheet(f"color:{theme.MUTED};padding:5px 14px;border-top:1px solid {theme.LINE};")
        v.addWidget(self.status)
        self.b_new.clicked.connect(self.new)
        self.b_open.clicked.connect(self.open_dialog)
        self.b_save.clicked.connect(self.save)
        self.b_run.clicked.connect(self.run)
        self.edit.cursorPositionChanged.connect(self._status)
        self.edit.textChanged.connect(self._dirty)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.run)
        self._modified = False
        if path:
            self.load(Path(path))
        else:
            self.new()

    def handle_args(self, path=None, **kw):
        if path:
            self.load(Path(path))

    def _set_name(self):
        n = self.path.name if self.path else "untitled.opa"
        self.name.setText(n + ("  •" if self._modified else ""))
        self.window_title = n
        w = self.window()
        if hasattr(w, "set_title"):
            w.set_title(f"{n}{' •' if self._modified else ''}")
        self.hl.enabled = (self.path is None) or self.path.suffix.lower() in (".opa", ".lua")
        self.hl.rehighlight()
        self.b_run.setEnabled(self.path is None or self.path.suffix.lower() == ".opa")

    def _dirty(self):
        if not self._modified:
            self._modified = True
            self._set_name()

    def _status(self):
        c = self.edit.textCursor()
        self.status.setText(f"Line {c.blockNumber() + 1}, Col {c.columnNumber() + 1}   ·   {self.edit.blockCount()} lines   ·   Lua")

    def new(self):
        self.path = None
        self.edit.setPlainText('-- new .opa app\nlocal win = cloud.window("My App", 360, 240)\nwin:label("Hello, CloudOS!")\nwin:show()\n')
        self._modified = False
        self._set_name()

    def load(self, p: Path):
        try:
            self.edit.setPlainText(p.read_text(encoding="utf-8", errors="replace"))
        except Exception as e:
            QMessageBox.warning(self, "Can't open file", str(e))
            return
        self.path = p
        self._modified = False
        self._set_name()

    def open_dialog(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open", str(USERDATA))
        if f:
            self.load(Path(f))

    def save(self) -> bool:
        if self.path is None:
            f, _ = QFileDialog.getSaveFileName(self, "Save as", str(USERDATA / "Apps" / "my_app.opa"), "OPA apps (*.opa);;All files (*)")
            if not f:
                return False
            self.path = Path(f)
        try:
            self.path.write_text(self.edit.toPlainText(), encoding="utf-8")
        except Exception as e:
            QMessageBox.warning(self, "Can't save", str(e))
            return False
        self._modified = False
        self._set_name()
        return True

    def run(self):
        if self.path is None or self._modified:
            if not self.save():
                return
        if self.ctx.desktop:
            self.ctx.desktop.run_opa(str(self.path))


def create(ctx, path=None, **kw):
    return EditorApp(ctx, path)
