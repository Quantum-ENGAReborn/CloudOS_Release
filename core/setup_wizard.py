"""First-boot setup: region -> keyboard -> CPU check -> network bridge -> app install -> done."""
import os
import platform
import shutil
import subprocess
import time
from PyQt6.QtCore import (Qt, QTimer, QThread, pyqtSignal, QPropertyAnimation, QEasingCurve, QRectF, QPointF,
                          QVariantAnimation, QParallelAnimationGroup, QPoint)
from PyQt6.QtGui import QColor, QPainter, QPen, QPainterPath, QLinearGradient, QRegion, QPixmap
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit, QListWidget,
                             QListWidgetItem, QStackedWidget, QGraphicsOpacityEffect, QProgressBar, QFrame,
                             QButtonGroup, QRadioButton)
from . import theme
from .theme import font, NAVY, MUTED, INK, LINE, logo_pixmap, OS_NAME
from .fluid import FluidBackground
from .icons import tile_pixmap
from .netbridge import local_ip

# name, tz, locale, default keyboard code
REGIONS = [
    ("Egypt", "Africa/Cairo", "ar_EG", "ara"), ("United States", "America/New_York", "en_US", "us"),
    ("United Kingdom", "Europe/London", "en_GB", "gb"), ("Canada", "America/Toronto", "en_CA", "us"),
    ("Australia", "Australia/Sydney", "en_AU", "us"), ("Germany", "Europe/Berlin", "de_DE", "de"),
    ("France", "Europe/Paris", "fr_FR", "fr"), ("Spain", "Europe/Madrid", "es_ES", "es"),
    ("Italy", "Europe/Rome", "it_IT", "it"), ("Netherlands", "Europe/Amsterdam", "nl_NL", "us"),
    ("Portugal", "Europe/Lisbon", "pt_PT", "pt"), ("Brazil", "America/Sao_Paulo", "pt_BR", "br"),
    ("Mexico", "America/Mexico_City", "es_MX", "latam"), ("Argentina", "America/Argentina/Buenos_Aires", "es_AR", "latam"),
    ("Saudi Arabia", "Asia/Riyadh", "ar_SA", "ara"), ("United Arab Emirates", "Asia/Dubai", "ar_AE", "ara"),
    ("Jordan", "Asia/Amman", "ar_JO", "ara"), ("Morocco", "Africa/Casablanca", "ar_MA", "ara"),
    ("Algeria", "Africa/Algiers", "ar_DZ", "ara"), ("Tunisia", "Africa/Tunis", "ar_TN", "ara"),
    ("Lebanon", "Asia/Beirut", "ar_LB", "ara"), ("Iraq", "Asia/Baghdad", "ar_IQ", "ara"),
    ("Kuwait", "Asia/Kuwait", "ar_KW", "ara"), ("Qatar", "Asia/Qatar", "ar_QA", "ara"),
    ("Turkey", "Europe/Istanbul", "tr_TR", "tr"), ("Russia", "Europe/Moscow", "ru_RU", "ru"),
    ("Ukraine", "Europe/Kyiv", "uk_UA", "ua"), ("Poland", "Europe/Warsaw", "pl_PL", "pl"),
    ("Sweden", "Europe/Stockholm", "sv_SE", "se"), ("Norway", "Europe/Oslo", "nb_NO", "no"),
    ("Denmark", "Europe/Copenhagen", "da_DK", "dk"), ("Finland", "Europe/Helsinki", "fi_FI", "fi"),
    ("Greece", "Europe/Athens", "el_GR", "gr"), ("Ireland", "Europe/Dublin", "en_IE", "ie"),
    ("Switzerland", "Europe/Zurich", "de_CH", "ch"), ("India", "Asia/Kolkata", "en_IN", "us"),
    ("Pakistan", "Asia/Karachi", "ur_PK", "us"), ("China", "Asia/Shanghai", "zh_CN", "cn"),
    ("Japan", "Asia/Tokyo", "ja_JP", "jp"), ("South Korea", "Asia/Seoul", "ko_KR", "kr"),
    ("Singapore", "Asia/Singapore", "en_SG", "us"), ("Indonesia", "Asia/Jakarta", "id_ID", "us"),
    ("Philippines", "Asia/Manila", "en_PH", "us"), ("South Africa", "Africa/Johannesburg", "en_ZA", "us"),
    ("Nigeria", "Africa/Lagos", "en_NG", "us"), ("Kenya", "Africa/Nairobi", "en_KE", "us"),
    ("New Zealand", "Pacific/Auckland", "en_NZ", "us"), ("Israel", "Asia/Jerusalem", "he_IL", "il"),
]

KEYBOARDS = [
    ("English (US)", "us"), ("English (UK)", "gb"), ("Arabic", "ara"), ("French (AZERTY)", "fr"),
    ("German (QWERTZ)", "de"), ("Spanish", "es"), ("Latin American", "latam"), ("Italian", "it"),
    ("Portuguese", "pt"), ("Portuguese (Brazil)", "br"), ("Turkish", "tr"), ("Russian", "ru"),
    ("Ukrainian", "ua"), ("Polish", "pl"), ("Swedish", "se"), ("Norwegian", "no"), ("Danish", "dk"),
    ("Finnish", "fi"), ("Greek", "gr"), ("Swiss", "ch"), ("Hebrew", "il"), ("Japanese", "jp"),
    ("Korean", "kr"), ("Chinese", "cn"), ("Dvorak", "dvorak"), ("Colemak", "us -variant colemak"),
]


def detect_tz_region() -> str:
    tz = ""
    try:
        tz = open("/etc/timezone").read().strip()
    except Exception:
        try:
            tz = os.path.realpath("/etc/localtime").split("zoneinfo/")[-1]
        except Exception:
            pass
    for r in REGIONS:
        if r[1] == tz:
            return r[0]
    off = -time.timezone // 3600
    return "Egypt" if off == 2 else "United States"


# ----------------------------------------------------------------------------- CPU detection
def detect_cpu() -> dict:
    name = ""
    try:
        import cpuinfo
        name = cpuinfo.get_cpu_info().get("brand_raw", "")
    except Exception:
        pass
    if not name:
        try:
            for line in open("/proc/cpuinfo"):
                if line.lower().startswith(("model name", "hardware", "cpu model")):
                    name = line.split(":", 1)[1].strip()
                    break
        except Exception:
            pass
    if not name:
        name = platform.processor() or platform.machine() or "Unknown processor"
    try:
        import psutil
        cores = psutil.cpu_count(logical=False) or psutil.cpu_count()
        threads = psutil.cpu_count()
        freq = psutil.cpu_freq()
        mhz = int(freq.max or freq.current) if freq else 0
    except Exception:
        cores = threads = os.cpu_count() or 1
        mhz = 0
    return {"name": " ".join(name.split()), "cores": cores, "threads": threads, "mhz": mhz, "arch": platform.machine()}


class CpuWorker(QThread):
    done = pyqtSignal(dict)

    def run(self):
        self.done.emit(detect_cpu())


# ----------------------------------------------------------------------------- small widgets
class Spinner(QWidget):
    """Tiny state widget: 'wait' (empty ring) / 'busy' (spinning arc) / 'done' (check) / 'fail' (!)."""

    def __init__(self, size=26, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.state = "wait"
        self._a = 0
        self._t = QTimer(self)
        self._t.setInterval(16)
        self._t.timeout.connect(self._step)

    def set_state(self, s):
        self.state = s
        if s == "busy":
            self._t.start()
        else:
            self._t.stop()
        self.update()

    def _step(self):
        self._a = (self._a + 7) % 360
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        if self.state == "wait":
            p.setPen(QPen(QColor("#D5DDEA"), 2))
            p.drawEllipse(r)
        elif self.state == "busy":
            p.setPen(QPen(QColor("#E3EAF5"), 2.4))
            p.drawEllipse(r)
            p.setPen(QPen(QColor(theme.DEFAULT_ACCENT), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(r, -self._a * 16, -100 * 16)
        elif self.state in ("done", "fail"):
            col = QColor("#22B07D") if self.state == "done" else QColor("#F28A2E")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(r)
            p.setPen(QPen(QColor("white"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            c = r.center()
            if self.state == "done":
                path = QPainterPath(QPointF(c.x() - r.width() * .22, c.y() + 0.02 * r.height()))
                path.lineTo(c.x() - r.width() * .05, c.y() + r.height() * .18)
                path.lineTo(c.x() + r.width() * .24, c.y() - r.height() * .16)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)
            else:
                p.drawLine(QPointF(c.x(), c.y() - r.height() * .22), QPointF(c.x(), c.y() + r.height() * .04))
                p.drawPoint(QPointF(c.x(), c.y() + r.height() * .2))


class CheckDraw(QWidget):
    """Big animated checkmark for the final page."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(120, 120)
        self.t = 0.0
        self.anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=900)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(self._v)

    def play(self):
        self.anim.stop()
        self.anim.start()

    def _v(self, v):
        self.t = v
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(8, 8, 104, 104)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor("#34D399"))
        g.setColorAt(1, QColor("#10B981"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        s = 0.6 + 0.4 * min(1.0, self.t * 1.6)
        p.translate(60, 60)
        p.scale(s, s)
        p.translate(-60, -60)
        p.drawEllipse(r)
        pts = [QPointF(34, 62), QPointF(53, 80), QPointF(88, 42)]
        prog = max(0.0, (self.t - 0.35) / 0.65) * 2
        p.setPen(QPen(QColor("white"), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        a = min(1.0, prog)
        p.drawLine(pts[0], pts[0] + (pts[1] - pts[0]) * a)
        if prog > 1:
            b = prog - 1
            p.drawLine(pts[1], pts[1] + (pts[2] - pts[1]) * b)


def h1(text):
    l = QLabel(text)
    l.setFont(theme.font(23, 800))
    l.setStyleSheet(f"color:{NAVY};")
    l.setWordWrap(True)
    return l


def sub(text):
    l = QLabel(text)
    l.setFont(theme.font(11))
    l.setStyleSheet(f"color:{MUTED};")
    l.setWordWrap(True)
    return l


# ----------------------------------------------------------------------------- pages
class Page(QWidget):
    validity = pyqtSignal()
    primary_text = "Continue"
    show_back = True

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(10)

    def can_continue(self):
        return True

    def on_enter(self):
        pass

    def on_leave(self):
        pass


class WelcomePage(Page):
    primary_text = "Get started"
    show_back = False

    def __init__(self, ctx):
        super().__init__(ctx)
        self.lay.addStretch(1)
        lg = QLabel()
        lg.setPixmap(logo_pixmap(150))
        lg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lay.addWidget(lg)
        t = h1(f"Welcome to {OS_NAME}")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t.setFont(theme.font(28, 800))
        self.lay.addWidget(t)
        s = sub("Let's get your computer ready. It only takes a minute.")
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lay.addWidget(s)
        self.lay.addStretch(1)


class RegionPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.lay.addWidget(h1("Where are you?"))
        self.lay.addWidget(sub("Your region sets the time zone and language defaults."))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search countries and regions")
        self.search.textChanged.connect(self._filter)
        self.lay.addWidget(self.search)
        self.list = QListWidget()
        self.list.setFont(theme.font(11))
        for name, tz, loc, kb in REGIONS:
            it = QListWidgetItem(f"{name}")
            it.setData(Qt.ItemDataRole.UserRole, (name, tz, loc, kb))
            it.setToolTip(tz)
            self.list.addItem(it)
        self.list.currentItemChanged.connect(lambda *_: self.validity.emit())
        self.lay.addWidget(self.list, 1)
        want = detect_tz_region()
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole)[0] == want:
                self.list.setCurrentRow(i)

    def _filter(self, text):
        for i in range(self.list.count()):
            self.list.item(i).setHidden(text.lower() not in self.list.item(i).text().lower())

    def can_continue(self):
        return self.list.currentItem() is not None

    def selected(self):
        return self.list.currentItem().data(Qt.ItemDataRole.UserRole)

    def on_leave(self):
        if self.can_continue():
            n, tz, loc, kb = self.selected()
            self.ctx.cfg.set("region", {"name": n, "tz": tz, "locale": loc})


class KeyboardPage(Page):
    def __init__(self, ctx, region_page):
        super().__init__(ctx)
        self.region_page = region_page
        self.lay.addWidget(h1("Choose your keyboard"))
        self.lay.addWidget(sub("Pick the layout that matches your keys. You can change it later in Settings."))
        self.list = QListWidget()
        self.list.setFont(theme.font(11))
        for name, code in KEYBOARDS:
            it = QListWidgetItem(name)
            it.setData(Qt.ItemDataRole.UserRole, (name, code))
            self.list.addItem(it)
        self.list.currentItemChanged.connect(lambda *_: self.validity.emit())
        self.lay.addWidget(self.list, 1)
        self.test = QLineEdit()
        self.test.setPlaceholderText("Type here to test your keyboard")
        self.lay.addWidget(self.test)

    def on_enter(self):
        try:
            code = self.region_page.selected()[3]
        except Exception:
            code = "us"
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole)[1] == code:
                self.list.setCurrentRow(i)
                self.list.scrollToItem(self.list.item(i), QListWidget.ScrollHint.PositionAtCenter)
                return
        self.list.setCurrentRow(0)

    def can_continue(self):
        return self.list.currentItem() is not None

    def on_leave(self):
        if not self.can_continue():
            return
        name, code = self.list.currentItem().data(Qt.ItemDataRole.UserRole)
        self.ctx.cfg.set("keyboard", {"name": name, "code": code})
        apply_keyboard(code)


def apply_keyboard(code: str):
    """Best effort: apply the layout to the host X session if we are running on one."""
    if os.environ.get("DISPLAY") and shutil.which("setxkbmap") and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
        try:
            subprocess.Popen(["setxkbmap", *code.split()], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass


class CpuPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.info = None
        self.lay.addWidget(h1("Is this your processor?"))
        self.lay.addWidget(sub("CloudOS looked at your hardware. Tell us if it got it right."))
        self.lay.addSpacing(8)
        self.card = QFrame()
        self.card.setStyleSheet(".QFrame{background:#F4F7FB;border:1px solid #E3E8F0;border-radius:18px;}")
        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(24, 20, 24, 20)
        self.cap = QLabel("DETECTED PROCESSOR")
        self.cap.setFont(theme.font(8.5, 700))
        self.cap.setStyleSheet(f"color:{MUTED};border:none;background:transparent;letter-spacing:1px;")
        self.name = QLabel("Detecting…")
        self.name.setFont(theme.font(16, 700))
        self.name.setWordWrap(True)
        self.name.setStyleSheet(f"color:{NAVY};border:none;background:transparent;")
        self.spec = QLabel("")
        self.spec.setFont(theme.font(10.5))
        self.spec.setStyleSheet(f"color:{MUTED};border:none;background:transparent;")
        cl.addWidget(self.cap)
        cl.addWidget(self.name)
        cl.addWidget(self.spec)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Type your processor name")
        self.edit.setStyleSheet("background:white;")
        self.edit.hide()
        self.edit.textChanged.connect(lambda *_: self.validity.emit())
        cl.addWidget(self.edit)
        self.lay.addWidget(self.card)
        self.lay.addSpacing(6)
        self.yes = QRadioButton("Yes, that's correct")
        self.no = QRadioButton("No, let me enter it myself")
        for rb in (self.yes, self.no):
            rb.setFont(theme.font(11.5, 600))
            rb.setEnabled(False)
            rb.toggled.connect(self._toggled)
            self.lay.addWidget(rb)
        self.lay.addStretch(1)
        self.worker = None
        self._dots = QTimer(self)
        self._dots.setInterval(350)
        self._dots.timeout.connect(self._anim_dots)
        self._d = 0

    def _anim_dots(self):
        self._d = (self._d + 1) % 4
        self.name.setText("Detecting" + "." * self._d)

    def on_enter(self):
        if self.info or self.worker:
            return
        self._dots.start()
        self.worker = CpuWorker()
        self.worker.done.connect(self._got)
        self.worker.start()

    def _got(self, info):
        self._dots.stop()
        self.info = info
        self.name.setText(info["name"])
        bits = [f"{info['cores']} cores", f"{info['threads']} threads"]
        if info["mhz"]:
            bits.append(f"up to {info['mhz'] / 1000:.1f} GHz")
        bits.append(info["arch"])
        self.spec.setText("  ·  ".join(bits))
        for rb in (self.yes, self.no):
            rb.setEnabled(True)
        self.edit.setText(info["name"])
        self.validity.emit()

    def _toggled(self):
        self.edit.setVisible(self.no.isChecked())
        self.validity.emit()

    def can_continue(self):
        if self.yes.isChecked():
            return True
        if self.no.isChecked():
            return bool(self.edit.text().strip())
        return False

    def on_leave(self):
        if not self.can_continue():
            return
        name = self.info["name"] if self.yes.isChecked() else self.edit.text().strip()
        self.ctx.cfg.set("cpu", {"name": name, "confirmed": True})


class StepRow(QWidget):
    def __init__(self, text):
        super().__init__()
        l = QHBoxLayout(self)
        l.setContentsMargins(4, 4, 4, 4)
        l.setSpacing(14)
        self.sp = Spinner(26)
        self.lbl = QLabel(text)
        self.lbl.setFont(theme.font(11.5, 600))
        self.detail = QLabel("")
        self.detail.setFont(theme.font(10.5))
        self.detail.setStyleSheet(f"color:{MUTED};")
        l.addWidget(self.sp)
        l.addWidget(self.lbl)
        l.addStretch(1)
        l.addWidget(self.detail)


class NetworkPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.ok = False
        self.lay.addWidget(h1("Connecting to your network"))
        self.lay.addWidget(sub("CloudOS builds a network bridge so it can find other CloudOS devices and talk to them directly."))
        self.lay.addSpacing(10)
        self.rows = [StepRow("Detecting network interface"), StepRow("Opening the CloudOS bridge"),
                     StepRow("Announcing this device"), StepRow("Looking for other devices")]
        for r in self.rows:
            self.lay.addWidget(r)
        self.lay.addSpacing(8)
        self.result = QLabel("")
        self.result.setFont(theme.font(11))
        self.result.setWordWrap(True)
        self.result.setStyleSheet(f"background:#F4F7FB;border:1px solid {LINE};border-radius:14px;padding:14px 18px;color:{INK};")
        self.result.hide()
        self.lay.addWidget(self.result)
        self.lay.addStretch(1)
        self._started = False

    def on_enter(self):
        if self._started:
            return
        self._started = True
        self.ctx.net.peers_changed.connect(self._peer_update)
        self._step(0)

    def _peer_update(self):
        if self._started and self.rows[3].sp.state == "busy":
            self.rows[3].detail.setText(f"{len(self.ctx.net.peers)} found")

    def _step(self, i):
        if i >= len(self.rows):
            return self._finish()
        r = self.rows[i]
        r.sp.set_state("busy")
        net = self.ctx.net
        delay = 700
        if i == 0:
            ip = local_ip()
            r.detail.setText(ip)
        elif i == 1:
            self.ok = net.start()
            r.detail.setText(f"port {net.port}" if self.ok else "failed")
            if not self.ok:
                r.sp.set_state("fail")
                return self._finish()
        elif i == 2:
            net._broadcast()
            net.scan_subnet()
            r.detail.setText("broadcast sent")
        elif i == 3:
            delay = 2300
        QTimer.singleShot(delay, lambda: (r.sp.set_state("done"), self._step(i + 1)))

    def _finish(self):
        net = self.ctx.net
        n = len(net.peers)
        if net.running:
            msg = (f"<b>Bridge active</b> &nbsp;·&nbsp; {net.ip}:{net.port}<br>"
                   f"{n} other CloudOS device{'s' if n != 1 else ''} found. "
                   f"{'' if n else 'New devices will appear in Messages as soon as they come online.'}")
        else:
            msg = "<b>Offline mode.</b> The bridge couldn't start; CloudOS will retry in the background."
        self.result.setText(msg)
        self.result.show()
        self.ok = True
        self.validity.emit()

    def can_continue(self):
        return self.ok


APPS_TO_INSTALL = [
    ("files", "Files", "Folders, MP3 / MP4 player, PDF preview"),
    ("browser", "Browser", "Search the web and watch videos"),
    ("messages", "Messages", "Chat, share images and call"),
    ("opa", "OPA Runtime", "Run .opa apps written in Lua"),
    ("editor", "Notepad", "Edit text and run .opa scripts"),
    ("settings", "Settings", "Wallpaper, ringtones and more"),
]


class InstallPage(Page):
    primary_text = "Finish"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.done = False
        self.lay.addWidget(h1("Installing your apps"))
        self.lay.addWidget(sub("Setting up the essentials. This won't take long."))
        self.lay.addSpacing(6)
        self.rows = []
        for aid, name, desc in APPS_TO_INSTALL:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 2, 0, 2)
            h.setSpacing(12)
            ic = QLabel()
            ic.setPixmap(tile_pixmap(aid, 36))
            ic.setFixedSize(36, 36)
            col = QVBoxLayout()
            col.setSpacing(2)
            n = QLabel(name)
            n.setFont(theme.font(11, 700))
            d = QLabel(desc)
            d.setFont(theme.font(9.5))
            d.setStyleSheet(f"color:{MUTED};")
            col.addWidget(n)
            col.addWidget(d)
            bar = QProgressBar()
            bar.setFixedWidth(110)
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            sp = Spinner(24)
            h.addWidget(ic)
            h.addLayout(col, 1)
            h.addWidget(bar)
            h.addWidget(sp)
            self.lay.addWidget(row)
            self.rows.append((aid, bar, sp))
        self.lay.addStretch(1)
        self.total = QProgressBar()
        self.total.setRange(0, 100)
        self.lay.addWidget(self.total)
        self._started = False

    def on_enter(self):
        if self._started:
            return
        self._started = True
        from .samples import install_samples
        from .sounds import ensure_sounds
        QTimer.singleShot(150, lambda: self._install(0, install_samples, ensure_sounds))

    def _install(self, i, install_samples, ensure_sounds):
        if i >= len(self.rows):
            self.done = True
            self.ctx.cfg.set("installed_apps", [a[0] for a in APPS_TO_INSTALL])
            self.validity.emit()
            return
        aid, bar, sp = self.rows[i]
        sp.set_state("busy")
        if i == 0:
            install_samples()
        if i == 3:
            ensure_sounds()
        anim = QPropertyAnimation(bar, b"value", self)
        anim.setDuration(650)
        anim.setStartValue(0)
        anim.setEndValue(100)
        anim.setEasingCurve(QEasingCurve.Type.InOutQuad)

        def fin():
            sp.set_state("done")
            self.total.setValue(int((i + 1) / len(self.rows) * 100))
            self._install(i + 1, install_samples, ensure_sounds)

        anim.finished.connect(fin)
        anim.start()

    def can_continue(self):
        return self.done


class DonePage(Page):
    primary_text = f"Start {OS_NAME}"
    show_back = False

    def __init__(self, ctx):
        super().__init__(ctx)
        self.lay.addStretch(1)
        self.check = CheckDraw()
        self.lay.addWidget(self.check, 0, Qt.AlignmentFlag.AlignCenter)
        t = h1("You're all set")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t.setFont(theme.font(28, 800))
        self.lay.addWidget(t)
        self.summary = sub("")
        self.summary.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lay.addWidget(self.summary)
        self.lay.addStretch(1)

    def on_enter(self):
        c = self.ctx.cfg
        self.summary.setText(f"{c['region']['name']}  ·  {c['keyboard']['name']}  ·  {c['cpu']['name'] or 'CPU'}\n"
                             f"Your apps are installed and the network bridge is running.")
        QTimer.singleShot(250, self.check.play)


# ----------------------------------------------------------------------------- wizard shell
class SetupWizard(QWidget):
    finished = pyqtSignal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.bg = FluidBackground("Aurora", self)
        self.card = QFrame(self)
        self.card.setObjectName("card")
        region = RegionPage(ctx)
        self.pages = [WelcomePage(ctx), region, KeyboardPage(ctx, region), CpuPage(ctx), NetworkPage(ctx),
                      InstallPage(ctx), DonePage(ctx)]
        self.idx = 0
        self._anim = None

        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(44, 30, 44, 28)
        cl.setSpacing(0)
        head = QHBoxLayout()
        self.mark = QLabel()
        self.mark.setPixmap(logo_pixmap(34))
        head.addWidget(self.mark)
        head.addStretch(1)
        self.dots = QLabel()
        self.dots.setFont(theme.font(9, 700))
        self.dots.setStyleSheet(f"color:{MUTED};")
        head.addWidget(self.dots)
        cl.addLayout(head)
        cl.addSpacing(8)
        self.stack = QStackedWidget()
        for pg in self.pages:
            self.stack.addWidget(pg)
            pg.validity.connect(self._refresh_buttons)
        cl.addWidget(self.stack, 1)
        cl.addSpacing(14)
        foot = QHBoxLayout()
        self.back = QPushButton("Back")
        self.back.setProperty("flat", True)
        self.back.clicked.connect(lambda: self.go(self.idx - 1))
        self.next = QPushButton("Continue")
        self.next.setProperty("primary", True)
        self.next.setMinimumWidth(150)
        self.next.setMinimumHeight(44)
        self.next.setFont(theme.font(11, 700))
        self.next.clicked.connect(self._next)
        foot.addWidget(self.back)
        foot.addStretch(1)
        foot.addWidget(self.next)
        cl.addLayout(foot)
        self._show(0, animate=False)

    def resizeEvent(self, e):
        self.bg.setGeometry(self.rect())
        w = min(840, self.width() - 60)
        h = min(600, self.height() - 60)
        self.card.setGeometry((self.width() - w) // 2, (self.height() - h) // 2, w, h)
        self.card.setStyleSheet("#card{background:white;border-radius:30px;}")
        self._make_shadow(w, h)
        self.bg.exposed_fn = self._exposed

    def _exposed(self):
        return QRegion(self.rect()).subtracted(QRegion(self.card.geometry().adjusted(18, 18, -18, -18)))

    def _make_shadow(self, w, h):
        """One cached soft shadow under the card (it used to be 14 rounded rects redrawn on every frame)."""
        pad = 40
        pm = QPixmap(w + 2 * pad, h + 2 * pad)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(pad, pad, w, h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 10, 40, 5))
        for i in range(14, 0, -1):
            p.drawRoundedRect(r.adjusted(-i * 1.8, -i * 1.2 + 14, i * 1.8, i * 2.2 + 14), 30 + i, 30 + i)
        p.end()
        if not hasattr(self, "_shadow"):
            self._shadow = QLabel(self)
            self._shadow.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._shadow.setPixmap(pm)
        self._shadow.setGeometry(self.card.x() - pad, self.card.y() - pad, pm.width(), pm.height())
        self._shadow.show()
        self.bg.lower()
        self._shadow.stackUnder(self.card)

    def _refresh_buttons(self):
        pg = self.pages[self.idx]
        self.next.setText(pg.primary_text)
        self.next.setEnabled(pg.can_continue())
        self.back.setVisible(pg.show_back and self.idx > 0)
        self.dots.setText("  ".join("●" if i == self.idx else "○" for i in range(len(self.pages))))

    def _next(self):
        pg = self.pages[self.idx]
        if not pg.can_continue():
            return
        pg.on_leave()
        if self.idx == len(self.pages) - 1:
            self.ctx.cfg.set("setup_done", True)
            self.finished.emit()
        else:
            self.go(self.idx + 1)

    def go(self, i):
        if 0 <= i < len(self.pages) and i != self.idx:
            self._show(i, animate=True)

    def _show(self, i, animate=True):
        old = self.pages[self.idx]
        self.idx = i
        new = self.pages[i]
        if not animate:
            self.stack.setCurrentWidget(new)
            new.on_enter()
            self._refresh_buttons()
            return
        # fade the old page out, then slide+fade the new page in
        eff = QGraphicsOpacityEffect(old)
        old.setGraphicsEffect(eff)
        out = QPropertyAnimation(eff, b"opacity", self)
        out.setDuration(130)
        out.setStartValue(1.0)
        out.setEndValue(0.0)

        def swap():
            old.setGraphicsEffect(None)
            self.stack.setCurrentWidget(new)
            e2 = QGraphicsOpacityEffect(new)
            new.setGraphicsEffect(e2)
            fade = QPropertyAnimation(e2, b"opacity", self)
            fade.setDuration(340)
            fade.setStartValue(0.0)
            fade.setEndValue(1.0)
            fade.setEasingCurve(QEasingCurve.Type.OutCubic)
            slide = QPropertyAnimation(new, b"pos", self)
            slide.setDuration(380)
            base = new.pos()
            slide.setStartValue(QPoint(base.x() + 36, base.y()))
            slide.setEndValue(base)
            slide.setEasingCurve(QEasingCurve.Type.OutCubic)
            grp = QParallelAnimationGroup(self)
            grp.addAnimation(fade)
            grp.addAnimation(slide)
            grp.finished.connect(lambda: new.setGraphicsEffect(None))
            self._anim = grp
            grp.start()
            new.on_enter()
            self._refresh_buttons()

        out.finished.connect(swap)
        self._anim = out
        out.start()
