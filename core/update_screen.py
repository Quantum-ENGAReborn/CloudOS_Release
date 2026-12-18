"""Update experience, styled like the Setup Wizard:

  1. a notification slides in: "System update - CloudOS V. x is being installed"
  2. the update runs (progress card)
  3. "Welcome to CloudOS V. x" with the developers' changelog
"""
from PyQt6.QtCore import Qt, QTimer, QRectF, QPoint, QPropertyAnimation, QEasingCurve, pyqtSignal, QRect
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap, QRegion, QFontMetrics
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QStackedWidget, QScrollArea)
from . import theme, updater
from .theme import font, NAVY, MUTED, INK, LINE, OS_NAME, logo_pixmap
from .fluid import FluidBackground
from .icons import draw_tile


def notes_widget(entries):
    """entries: [(version, {date,title,notes})] -> a widget listing them. Used here and in Settings > About."""
    w = QWidget()
    w.setObjectName("clnotes")
    w.setStyleSheet("#clnotes{background:transparent;}")
    v = QVBoxLayout(w)
    v.setContentsMargins(4, 0, 12, 0)
    v.setSpacing(6)
    for ver, e in entries:
        h = QLabel(f"Version {ver}  ·  {e.get('title', '')}")
        h.setFont(font(12, 750))
        h.setStyleSheet(f"color:{NAVY};")
        h.setWordWrap(True)
        v.addSpacing(8)
        v.addWidget(h)
        d = QLabel(e.get("date", ""))
        d.setStyleSheet(f"color:{MUTED};")
        v.addWidget(d)
        for n in e.get("notes", []):
            l = QLabel(f"•  {n}")
            l.setWordWrap(True)
            l.setFont(font(10.5))
            l.setStyleSheet(f"color:{INK};")
            v.addWidget(l)
    v.addStretch(1)
    return w


def scrolled(widget):
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.Shape.NoFrame)
    sc.setStyleSheet("QScrollArea{background:transparent;border:none;}")
    sc.viewport().setAutoFillBackground(False)
    sc.setWidget(widget)
    return sc


def show_changelog(parent, versions=None):
    """Modal in-window changelog (Settings > About)."""
    from .inapp import _Card
    from .changelog import CHANGELOG
    entries = sorted(CHANGELOG.items(), key=lambda x: updater.parse(x[0]), reverse=True)
    d = _Card(parent, "What's new in CloudOS", width=580, fixed_h=520)
    d.v.addWidget(scrolled(notes_widget(entries)), 1)
    d.buttons([("Close", None, "primary")])
    d.run()


class _Bar(QWidget):
    def __init__(self):
        super().__init__()
        self.value = 0.0
        self.setFixedHeight(8)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#E3EAF5"))
        p.drawRoundedRect(r, 4, 4)
        p.setBrush(QColor("#2F6BFF"))
        p.drawRoundedRect(QRectF(0, 0, max(8.0, r.width() * self.value), r.height()), 4, 4)


class _Notice(QWidget):
    """Notification card (same look as the desktop toasts)."""

    def __init__(self, parent, title, text):
        super().__init__(parent)
        self.title, self.text = title, text
        self.setFixedSize(380, 74)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 36), 1))
        p.setBrush(QColor(9, 20, 48, 240))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 18, 18)
        draw_tile(p, "settings", QRectF(14, 17, 40, 40))
        p.setPen(QColor("white"))
        p.setFont(font(10.5, 700))
        p.drawText(QRect(66, 14, 300, 22), Qt.AlignmentFlag.AlignVCenter, self.title)
        p.setPen(QColor(255, 255, 255, 190))
        p.setFont(font(9.5))
        p.drawText(QRect(66, 38, 300, 22), Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(font(9.5)).elidedText(self.text, Qt.TextElideMode.ElideRight, 296))


class UpdateScreen(QWidget):
    finished = pyqtSignal()

    def __init__(self, ctx, old, new, parent=None):
        super().__init__(parent)
        self.ctx, self.old, self.new = ctx, old, new
        self.steps = updater.steps(old, new)
        self.bg = FluidBackground("Aurora", self)
        self.card = QFrame(self)
        self.card.setObjectName("card")
        self.card.hide()
        self.shadow = QLabel(self)
        self.shadow.hide()

        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(44, 34, 44, 30)
        cl.setSpacing(0)
        self.stack = QStackedWidget()
        cl.addWidget(self.stack)

        # ---- page 1: installing
        p1 = QWidget()
        v1 = QVBoxLayout(p1)
        v1.addStretch(1)
        lg = QLabel()
        lg.setPixmap(logo_pixmap(96))
        lg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v1.addWidget(lg)
        v1.addSpacing(18)
        t = QLabel("Updating CloudOS")
        t.setFont(font(22, 800))
        t.setStyleSheet(f"color:{NAVY};")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v1.addWidget(t)
        s = QLabel(f"Version {old}  →  Version {new}")
        s.setStyleSheet(f"color:{MUTED};")
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v1.addWidget(s)
        v1.addSpacing(26)
        self.bar = _Bar()
        self.bar.setMaximumWidth(380)
        hb = QHBoxLayout()
        hb.addStretch(1)
        hb.addWidget(self.bar, 1)
        hb.addStretch(1)
        v1.addLayout(hb)
        v1.addSpacing(12)
        self.status = QLabel("")
        self.status.setStyleSheet(f"color:{MUTED};")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v1.addWidget(self.status)
        v1.addStretch(1)
        self.stack.addWidget(p1)

        # ---- page 2: welcome + changelog
        p2 = QWidget()
        v2 = QVBoxLayout(p2)
        v2.setSpacing(0)
        lg2 = QLabel()
        lg2.setPixmap(logo_pixmap(84))
        lg2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v2.addWidget(lg2)
        v2.addSpacing(10)
        w = QLabel(f"Welcome to {OS_NAME} V. {new}")
        w.setFont(font(22, 800))
        w.setStyleSheet(f"color:{NAVY};")
        w.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v2.addWidget(w)
        sub = QLabel("Here's what the developers changed")
        sub.setStyleSheet(f"color:{MUTED};")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v2.addWidget(sub)
        v2.addSpacing(10)
        entries = updater.notes_between(old, new)
        if not entries:
            from .changelog import CHANGELOG
            entries = [(new, CHANGELOG[new])] if new in CHANGELOG else []
        v2.addWidget(scrolled(notes_widget(entries)), 1)
        v2.addSpacing(10)
        self.go = QPushButton("Continue")
        self.go.setProperty("primary", True)
        self.go.setMinimumHeight(44)
        self.go.setMinimumWidth(170)
        self.go.setFont(font(11, 700))
        self.go.clicked.connect(self._done)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.go)
        v2.addLayout(row)
        self.stack.addWidget(p2)

        self.notice = _Notice(self, "System update", f"{OS_NAME} V. {new} is available - installing now…")
        self.notice.hide()
        self._i = 0
        QTimer.singleShot(250, self._notify)

    # ---------------------------------------------------------------- layout
    def resizeEvent(self, e):
        self.bg.setGeometry(self.rect())
        w, h = min(780, self.width() - 60), min(620, self.height() - 60)
        self.card.setGeometry((self.width() - w) // 2, (self.height() - h) // 2, w, h)
        self.card.setStyleSheet("#card{background:white;border-radius:30px;}")
        pad = 40
        pm = QPixmap(w + 2 * pad, h + 2 * pad)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 10, 40, 5))
        r = QRectF(pad, pad, w, h)
        for i in range(14, 0, -1):
            p.drawRoundedRect(r.adjusted(-i * 1.8, -i * 1.2 + 14, i * 1.8, i * 2.2 + 14), 30 + i, 30 + i)
        p.end()
        self.shadow.setPixmap(pm)
        self.shadow.setGeometry(self.card.x() - pad, self.card.y() - pad, pm.width(), pm.height())
        self.shadow.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.bg.lower()
        self.shadow.stackUnder(self.card)
        self.bg.exposed_fn = lambda: QRegion(self.rect()).subtracted(QRegion(self.card.geometry().adjusted(18, 18, -18, -18)))
        self.notice.move(self.width() - self.notice.width() - 20, 20)
        self.notice.raise_()

    # ---------------------------------------------------------------- phases
    def _notify(self):
        n = self.notice
        n.move(self.width() + 10, 20)
        n.show()
        n.raise_()
        a = QPropertyAnimation(n, b"pos", n)
        a.setDuration(360)
        a.setEndValue(QPoint(self.width() - n.width() - 20, 20))
        a.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._a = a
        a.start()
        try:
            self.ctx.sounds.message_tone()
        except Exception:
            pass
        QTimer.singleShot(2300, self._install)

    def _install(self):
        from PyQt6.QtCore import QElapsedTimer
        self.shadow.show()
        self.card.show()
        self.card.raise_()
        self.notice.raise_()
        self.total = updater.delay_seconds()          # UPDATE_DELAY_TIME in theme.py (seconds)
        self._clock = QElapsedTimer()
        self._clock.start()
        self._t = QTimer(self)
        self._t.setInterval(30)
        self._t.timeout.connect(self._tick)
        self._t.start()
        self._tick()

    def _tick(self):
        """The bar fills over exactly UPDATE_DELAY_TIME seconds; each step runs at its share of that time."""
        n = len(self.steps)
        el = self._clock.elapsed() / 1000.0
        frac = 1.0 if self.total <= 0 else min(1.0, el / self.total)
        while self._i < n and frac >= self._i / n:
            label, fn = self.steps[self._i]
            self.status.setText(label + "…")
            try:
                fn(self.ctx)
            except Exception:
                import traceback
                traceback.print_exc()
            self._i += 1
        self.bar.value = frac
        self.bar.update()
        if frac >= 1.0 and self._i >= n:
            self._t.stop()
            self.status.setText("Update complete")
            QTimer.singleShot(600, self._welcome)

    def _welcome(self):
        self.notice.hide()
        self.stack.setCurrentIndex(1)

    def _done(self):
        self.finished.emit()
