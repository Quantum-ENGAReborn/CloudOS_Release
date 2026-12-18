"""PDF viewer (pypdfium2) and image viewer."""
from pathlib import Path
from PyQt6.QtCore import Qt, QTimer, QSize, QRectF, QPointF, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap, QPainter, QPainterPath, QPen, QColor, QTransform
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QFrame, QLineEdit)
from core import theme


def render_pdf_page(path: str, index: int = 0, scale: float = 1.0) -> QImage | None:
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(path)
        try:
            page = pdf[index]
            pil = page.render(scale=scale).to_pil().convert("RGB")
        finally:
            pdf.close()
        return QImage(pil.tobytes("raw", "RGB"), pil.width, pil.height, pil.width * 3, QImage.Format.Format_RGB888).copy()
    except Exception:
        return None


def pdf_page_count(path: str) -> int:
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(path)
        n = len(pdf)
        pdf.close()
        return n
    except Exception:
        return 0


CANVAS = "#E9EEF6"


class Glyph(QPushButton):
    """Flat round toolbar button with a painted icon (no font glyphs, so it looks the same everywhere)."""

    def __init__(self, kind, tip=""):
        super().__init__()
        self.kind = kind
        self.setFixedSize(34, 34)
        self.setToolTip(tip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isEnabled() and (self.underMouse() or self.isDown()):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.pal.pressed if self.isDown() else theme.pal.hover))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)
        col = QColor(theme.pal.ink if self.isEnabled() else theme.pal.dis_text)
        p.setPen(QPen(col, 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        c = QPointF(self.width() / 2, self.height() / 2)
        path = QPainterPath()
        k = self.kind
        if k == "up":
            path.moveTo(c.x() - 5.5, c.y() + 2.5); path.lineTo(c.x(), c.y() - 3); path.lineTo(c.x() + 5.5, c.y() + 2.5)
        elif k == "down":
            path.moveTo(c.x() - 5.5, c.y() - 2.5); path.lineTo(c.x(), c.y() + 3); path.lineTo(c.x() + 5.5, c.y() - 2.5)
        elif k in ("minus", "plus"):
            path.moveTo(c.x() - 5.5, c.y()); path.lineTo(c.x() + 5.5, c.y())
            if k == "plus":
                path.moveTo(c.x(), c.y() - 5.5); path.lineTo(c.x(), c.y() + 5.5)
        elif k == "left":
            path.moveTo(c.x() + 2.5, c.y() - 5.5); path.lineTo(c.x() - 3, c.y()); path.lineTo(c.x() + 2.5, c.y() + 5.5)
        elif k == "right":
            path.moveTo(c.x() - 2.5, c.y() - 5.5); path.lineTo(c.x() + 3, c.y()); path.lineTo(c.x() - 2.5, c.y() + 5.5)
        elif k in ("rotl", "rotr"):
            sgn = -1 if k == "rotl" else 1
            rc = QRectF(c.x() - 6, c.y() - 6, 12, 12)
            path.arcMoveTo(rc, 90 - sgn * 40)
            path.arcTo(rc, 90 - sgn * 40, -sgn * 280)
            e = path.currentPosition()
            path.moveTo(e.x() + sgn * 0.5, e.y() - 5); path.lineTo(e); path.lineTo(e.x() + sgn * 5, e.y() + 0.5)
        elif k == "one":       # 1:1 actual size
            path.moveTo(c.x() - 3, c.y() - 3); path.lineTo(c.x(), c.y() - 6); path.lineTo(c.x(), c.y() + 6)
        elif k == "fit":       # arrows pointing out left/right
            path.moveTo(c.x() - 7, c.y()); path.lineTo(c.x() + 7, c.y())
            path.moveTo(c.x() - 3.5, c.y() - 3.5); path.lineTo(c.x() - 7, c.y()); path.lineTo(c.x() - 3.5, c.y() + 3.5)
            path.moveTo(c.x() + 3.5, c.y() - 3.5); path.lineTo(c.x() + 7, c.y()); path.lineTo(c.x() + 3.5, c.y() + 3.5)
        p.drawPath(path)


class PageView(QWidget):
    """One PDF page: soft shadow + white sheet + the rendered bitmap (rendered lazily)."""
    PAD = 14

    def __init__(self, index, w, h):
        super().__init__()
        self.index, self.pm = index, None
        self.set_size(w, h)

    def set_size(self, w, h):
        self.pw, self.ph = int(w), int(h)
        self.setFixedSize(self.pw + 2 * self.PAD, self.ph + 2 * self.PAD)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.PAD, self.PAD, self.pw, self.ph)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(9, 0, -1):
            p.setBrush(QColor(20, 40, 90, 6))
            p.drawRoundedRect(r.adjusted(-i, -i + 3, i, i + 3), 4 + i, 4 + i)
        p.setBrush(QColor("white"))
        p.drawRoundedRect(r, 3, 3)
        if self.pm is not None:
            p.drawPixmap(self.PAD, self.PAD, self.pw, self.ph, self.pm)
        else:
            p.setPen(QColor("#C3CCDB"))
            p.setFont(theme.font(14, 600))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, f"Page {self.index + 1}")


class ZoomScroll(QScrollArea):
    zoomed = pyqtSignal(int)          # +1 / -1 steps (Ctrl + wheel)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoomed.emit(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
        else:
            super().wheelEvent(e)


class PdfViewer(QWidget):
    STEPS = [25, 50, 67, 80, 90, 100, 110, 125, 150, 175, 200, 250, 300, 400]

    def __init__(self, ctx, path: str):
        super().__init__()
        self.ctx, self.path = ctx, path
        self.window_title = Path(path).name
        self.pct = 100.0
        self.pages: list[PageView] = []
        self.sizes: list[tuple] = []          # page size in points
        self.doc = None
        self.count = 0
        accent = ctx.cfg["accent"] if ctx else "#2F6BFF"
        try:
            import pypdfium2 as pdfium
            self.doc = pdfium.PdfDocument(path)
            self.count = len(self.doc)
            self.sizes = [self.doc[i].get_size() for i in range(self.count)]
        except Exception:
            self.doc, self.count = None, 0

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        bar = QFrame()
        bar.setObjectName("pdfbar")
        bar.setFixedHeight(54)
        bar.setStyleSheet(f"#pdfbar{{background:white;border-bottom:1px solid {theme.LINE};}}")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 0, 14, 0)
        bl.setSpacing(4)
        self.prev, self.next = Glyph("up", "Previous page"), Glyph("down", "Next page")
        self.page_edit = QLineEdit("1")
        self.page_edit.setFixedSize(48, 32)
        self.page_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_edit.setStyleSheet(
            f"QLineEdit{{background:#F1F4FA;border:1.5px solid transparent;border-radius:9px;padding:0;color:{theme.INK};font-weight:600;}}"
            f"QLineEdit:focus{{background:white;border:1.5px solid {accent};}}")
        self.of = QLabel(f"/ {self.count}")
        self.of.setStyleSheet(f"color:{theme.MUTED};padding:0 8px 0 4px;")
        self.zo, self.zi, self.fit = Glyph("minus", "Zoom out"), Glyph("plus", "Zoom in"), Glyph("fit", "Fit to width")
        self.zl = QPushButton("100%")
        self.zl.setToolTip("Actual size")
        self.zl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.zl.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.zl.setFixedSize(58, 32)
        self.zl.setStyleSheet(f"QPushButton{{background:transparent;border:none;border-radius:9px;color:{theme.INK};font-weight:600;padding:0;min-height:0;}}"
                              "QPushButton:hover{background:#EAF0FB;}")
        for w in (self.prev, self.next, self.page_edit, self.of):
            bl.addWidget(w)
        bl.addStretch(1)
        for w in (self.fit, self.zo, self.zl, self.zi):
            bl.addWidget(w)
        v.addWidget(bar)

        self.scroll = ZoomScroll()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet(f"QScrollArea{{background:{CANVAS};border:none;}}")
        self.holder = QWidget()
        self.holder.setObjectName("pdfcanvas")
        self.holder.setStyleSheet(f"#pdfcanvas{{background:{CANVAS};}}")
        self.col = QVBoxLayout(self.holder)
        self.col.setContentsMargins(0, 14, 0, 22)
        self.col.setSpacing(2)
        self.col.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.holder)
        v.addWidget(self.scroll, 1)

        self.prev.clicked.connect(lambda: self._goto(self.cur - 1))
        self.next.clicked.connect(lambda: self._goto(self.cur + 1))
        self.zo.clicked.connect(lambda: self._step(-1))
        self.zi.clicked.connect(lambda: self._step(1))
        self.zl.clicked.connect(lambda: self._set_pct(100))
        self.fit.clicked.connect(self.fit_width)
        self.page_edit.returnPressed.connect(lambda: self._goto(int(self.page_edit.text() or 1) - 1))
        self.scroll.zoomed.connect(self._step)
        self.scroll.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.cur = 0
        self._rt = QTimer(self)
        self._rt.setSingleShot(True)
        self._rt.setInterval(40)
        self._rt.timeout.connect(self._render_visible)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._update_nav()
        if self.count == 0:
            err = QLabel("This PDF can't be opened.")
            err.setStyleSheet(f"color:{theme.MUTED};padding:40px;")
            self.col.addWidget(err)
        else:
            QTimer.singleShot(30, self._first)

    # ---------------------------------------------------------------- zoom / layout
    def _first(self):
        self.pages = [PageView(i, 10, 10) for i in range(self.count)]
        for pv in self.pages:
            self.col.addWidget(pv, 0, Qt.AlignmentFlag.AlignHCenter)
        self.fit_width()

    def _factor(self):
        """points -> logical pixels. 100% = 96 dpi (the usual 'actual size')."""
        return self.pct / 100.0 * 96.0 / 72.0

    def fit_width(self):
        if not self.sizes:
            return
        avail = self.scroll.viewport().width() - 2 * PageView.PAD - 36
        wmax = max(s[0] for s in self.sizes)
        self._set_pct(max(25, min(400, avail / wmax * 72.0 / 96.0 * 100.0)))

    def _step(self, d):
        cur = self.pct
        if d > 0:
            nxt = next((s for s in self.STEPS if s > cur + 0.5), self.STEPS[-1])
        else:
            nxt = next((s for s in reversed(self.STEPS) if s < cur - 0.5), self.STEPS[0])
        self._set_pct(nxt)

    def _set_pct(self, pct):
        if not self.pages:
            return
        sb = self.scroll.verticalScrollBar()
        before = (sb.value() / max(1, sb.maximum())) if sb.maximum() else 0
        self.pct = float(pct)
        f = self._factor()
        for pv, (w, h) in zip(self.pages, self.sizes):
            pv.set_size(w * f, h * f)
            pv.pm = None
        self.zl.setText(f"{int(round(self.pct))}%")
        self.zo.setEnabled(self.pct > self.STEPS[0] + 0.5)
        self.zi.setEnabled(self.pct < self.STEPS[-1] - 0.5)
        self.holder.adjustSize()
        QTimer.singleShot(0, lambda: sb.setValue(int(before * sb.maximum())))
        self._rt.start()

    # ---------------------------------------------------------------- rendering (only what is near the viewport)
    def _render_visible(self):
        if not self.pages or self.doc is None:
            return
        sb = self.scroll.verticalScrollBar()
        top, vh = sb.value(), self.scroll.viewport().height()
        dpr = self.devicePixelRatioF()
        for pv in self.pages:
            y = pv.y()
            if y + pv.height() >= top - 500 and y <= top + vh + 500 and pv.pm is None:
                try:
                    pil = self.doc[pv.index].render(scale=self._factor() * dpr).to_pil().convert("RGB")
                    img = QImage(pil.tobytes("raw", "RGB"), pil.width, pil.height, pil.width * 3, QImage.Format.Format_RGB888).copy()
                    pv.pm = QPixmap.fromImage(img)
                    pv.pm.setDevicePixelRatio(1.0)
                    pv.update()
                except Exception:
                    pass
            elif pv.pm is not None and (y + pv.height() < top - 3000 or y > top + vh + 3000):
                pv.pm = None                      # free memory for far-away pages

    def _scrolled(self, val):
        self._rt.start()
        mid = val + self.scroll.viewport().height() * 0.35
        for i, pv in enumerate(self.pages):
            if pv.y() + pv.height() > mid:
                if i != self.cur:
                    self.cur = i
                    self._update_nav()
                break

    def _update_nav(self):
        if not self.page_edit.hasFocus():
            self.page_edit.setText(str(self.cur + 1))
        self.prev.setEnabled(self.cur > 0)
        self.next.setEnabled(self.cur < self.count - 1)

    def _goto(self, i):
        if not self.pages:
            return
        i = max(0, min(len(self.pages) - 1, i))
        self.cur = i
        self.page_edit.clearFocus()
        self._update_nav()
        self.scroll.verticalScrollBar().setValue(max(0, self.pages[i].y() - 6))
        self.setFocus()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._rt.start()

    def keyPressEvent(self, e):
        k, ctrl = e.key(), bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if k in (Qt.Key.Key_PageDown, Qt.Key.Key_Right) and not ctrl:
            self._goto(self.cur + 1)
        elif k in (Qt.Key.Key_PageUp, Qt.Key.Key_Left) and not ctrl:
            self._goto(self.cur - 1)
        elif ctrl and k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self._step(1)
        elif ctrl and k == Qt.Key.Key_Minus:
            self._step(-1)
        elif ctrl and k == Qt.Key.Key_0:
            self._set_pct(100)
        else:
            super().keyPressEvent(e)


class _Canvas(QWidget):
    """Zoom + pan surface. Pre-scales with a high-quality filter at *device* resolution, so it stays sharp on
    scaled (125% / 150%) Windows displays."""
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.src = QPixmap()
        self.rot = 0
        self.fit_mode = True
        self.zoom = 1.0
        self.off = QPointF(0, 0)
        self._cache = None
        self._key = None
        self._drag = None
        self.setMouseTracking(True)

    def set_pixmap(self, pm):
        self.src, self.rot, self.fit_mode, self.off, self._key = pm, 0, True, QPointF(0, 0), None
        self.update()
        self.changed.emit()

    def _size(self):
        s = self.src.size()
        return (s.height(), s.width()) if self.rot % 180 else (s.width(), s.height())

    def fit_zoom(self):
        w, h = self._size()
        if w <= 0 or h <= 0:
            return 1.0
        return min(1.0, (self.width() - 48) / w, (self.height() - 48) / h)      # never upscale small images when fitting

    def current_zoom(self):
        return self.fit_zoom() if self.fit_mode else self.zoom

    def set_zoom(self, z, anchor=None):
        old = self.current_zoom()
        z = max(0.05, min(16.0, z))
        a = anchor if anchor is not None else QPointF(self.width() / 2, self.height() / 2)
        # keep the point under the cursor fixed
        c = QPointF(self.width() / 2, self.height() / 2) + self.off
        self.off = self.off + (a - c) * (1 - z / old)
        self.zoom, self.fit_mode = z, False
        self.update()
        self.changed.emit()

    def fit(self):
        self.fit_mode, self.off = True, QPointF(0, 0)
        self.update()
        self.changed.emit()

    def rotate(self, d):
        self.rot = (self.rot + d) % 360
        self._key = None
        if self.fit_mode:
            self.off = QPointF(0, 0)
        self.update()
        self.changed.emit()

    def _scaled(self):
        z, dpr = self.current_zoom(), self.devicePixelRatioF()
        key = (round(z, 4), self.rot, dpr, self.src.cacheKey())
        if key != self._key:
            pm = self.src
            if self.rot:
                pm = pm.transformed(QTransform().rotate(self.rot), Qt.TransformationMode.SmoothTransformation)
            tw, th = max(1, int(pm.width() * z * dpr)), max(1, int(pm.height() * z * dpr))
            mode = Qt.TransformationMode.FastTransformation if z * dpr >= 3 else Qt.TransformationMode.SmoothTransformation
            if abs(z * dpr - 1.0) < 1e-3:
                out = pm
            else:
                out = pm.scaled(tw, th, Qt.AspectRatioMode.IgnoreAspectRatio, mode)
            out.setDevicePixelRatio(dpr)
            self._cache, self._key = out, key
        return self._cache

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0F1626"))
        if self.src.isNull():
            p.setPen(QColor("#8C99AE"))
            p.setFont(theme.font(11))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "This image can't be shown.")
            return
        pm = self._scaled()
        dpr = pm.devicePixelRatio()
        w, h = pm.width() / dpr, pm.height() / dpr
        x = self.width() / 2 + self.off.x() - w / 2
        y = self.height() / 2 + self.off.y() - h / 2
        # soft shadow + rounded clip, so it matches the rest of the UI
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(x, y, w, h)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(8, 0, -1):
            p.setBrush(QColor(0, 0, 0, 14))
            p.drawRoundedRect(r.adjusted(-i, -i + 3, i, i + 3), 6 + i, 6 + i)
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        p.setClipPath(path)
        p.drawPixmap(QPointF(round(x), round(y)), pm)       # whole-pixel position: no resampling blur

    def wheelEvent(self, e):
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        self.set_zoom(self.current_zoom() * f, e.position())

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.off += e.position() - self._drag
            self._drag = e.position()
            self.update()

    def mouseReleaseEvent(self, e):
        self._drag = None
        self.unsetCursor()

    def mouseDoubleClickEvent(self, e):
        if self.fit_mode:
            if self.fit_zoom() < 1.0:
                self.set_zoom(1.0, e.position())
        else:
            self.fit()

    def resizeEvent(self, e):
        self._key = None if self.fit_mode else self._key
        super().resizeEvent(e)
        self.changed.emit()


class ImageViewer(QWidget):
    EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".ico"}

    def __init__(self, path: str):
        super().__init__()
        self.path = Path(path)
        self.window_title = self.path.name
        try:
            self.siblings = sorted([p for p in self.path.parent.iterdir() if p.suffix.lower() in self.EXT],
                                   key=lambda p: p.name.lower())
        except Exception:
            self.siblings = [self.path]
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("imgbar")
        bar.setFixedHeight(54)
        bar.setStyleSheet(f"#imgbar{{background:white;border-bottom:1px solid {theme.LINE};}}")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 0, 14, 0)
        bl.setSpacing(4)
        self.prev, self.next = Glyph("left", "Previous image"), Glyph("right", "Next image")
        self.info = QLabel("")
        self.info.setStyleSheet(f"color:{theme.MUTED};padding-left:8px;")
        rl, rr = Glyph("rotl", "Rotate left"), Glyph("rotr", "Rotate right")
        self.fit, self.one = Glyph("fit", "Fit to window"), Glyph("one", "Actual size")
        zo, zi = Glyph("minus", "Zoom out"), Glyph("plus", "Zoom in")
        self.zl = QLabel("")
        self.zl.setFixedWidth(54)
        self.zl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zl.setStyleSheet(f"color:{theme.INK};font-weight:600;")
        for w in (self.prev, self.next, self.info):
            bl.addWidget(w)
        bl.addStretch(1)
        for w in (rl, rr, self.fit, self.one, zo, self.zl, zi):
            bl.addWidget(w)
        v.addWidget(bar)
        self.canvas = _Canvas()
        v.addWidget(self.canvas, 1)
        self.prev.clicked.connect(lambda: self._step(-1))
        self.next.clicked.connect(lambda: self._step(1))
        rl.clicked.connect(lambda: self.canvas.rotate(-90))
        rr.clicked.connect(lambda: self.canvas.rotate(90))
        self.fit.clicked.connect(self.canvas.fit)
        self.one.clicked.connect(lambda: self.canvas.set_zoom(1.0))
        zo.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.current_zoom() / 1.25))
        zi.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.current_zoom() * 1.25))
        self.canvas.changed.connect(self._status)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._load(self.path)

    def _load(self, p: Path):
        self.path = p
        self.window_title = p.name
        pm = QPixmap(str(p))
        self.canvas.set_pixmap(pm)
        self.info.setText(f"{p.name}   ·   {pm.width()} × {pm.height()}" if not pm.isNull() else p.name)
        try:
            i = self.siblings.index(p)
        except ValueError:
            i = 0
        self.prev.setEnabled(i > 0)
        self.next.setEnabled(i < len(self.siblings) - 1)
        self._status()
        w = self.parent()
        while w is not None and not hasattr(w, "titlebar"):
            w = w.parent()
        if w is not None:
            try:
                w.title = p.name
                w.titlebar.refresh()
            except Exception:
                pass

    def _step(self, d):
        try:
            i = self.siblings.index(self.path) + d
        except ValueError:
            return
        if 0 <= i < len(self.siblings):
            self._load(self.siblings[i])

    def _status(self):
        self.zl.setText(f"{int(round(self.canvas.current_zoom() * 100))}%")

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Left:
            self._step(-1)
        elif k == Qt.Key.Key_Right:
            self._step(1)
        elif k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.canvas.set_zoom(self.canvas.current_zoom() * 1.25)
        elif k == Qt.Key.Key_Minus:
            self.canvas.set_zoom(self.canvas.current_zoom() / 1.25)
        elif k == Qt.Key.Key_0:
            self.canvas.fit()
        else:
            super().keyPressEvent(e)


def create(ctx, path=None, **kw):
    return PdfViewer(ctx, path)
