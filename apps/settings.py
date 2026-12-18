"""Settings: wallpaper, sounds & ringtones, appearance, network, region & keyboard, about."""
import shutil
import time
from pathlib import Path
from PyQt6.QtCore import Qt, QSize, QRectF, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QIcon, QPixmap
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit, QListWidget,
                             QListWidgetItem, QScrollArea, QFrame, QFileDialog, QStackedWidget, QCheckBox, QSlider,
                             QComboBox, QColorDialog, QGridLayout, QMessageBox, QButtonGroup)
from core import theme
from core.inapp import QFileDialog, QColorDialog, QComboBox, QMessageBox   # in-window UI instead of OS dialogs
from core.theme import USERDATA, MUTED, LINE, INK, NAVY, ACCENTS, OS_NAME, OS_VERSION, logo_pixmap
from core.fluid import PRESETS, preset_thumbnail
from core.sounds import available_tones, SOUND_DIR
from core.setup_wizard import REGIONS, KEYBOARDS, apply_keyboard, detect_cpu

AUDIO_FILTER = "Audio (*.mp3 *.wav *.ogg *.flac *.m4a)"


def card(title=None):
    f = QFrame()
    f.setStyleSheet(f"QFrame#card{{background:white;border:1px solid {LINE};border-radius:16px;}}")
    f.setObjectName("card")
    v = QVBoxLayout(f)
    v.setContentsMargins(20, 16, 20, 18)
    v.setSpacing(10)
    if title:
        t = QLabel(title)
        t.setFont(theme.font(11.5, 700))
        t.setStyleSheet("border:none;background:transparent;")
        v.addWidget(t)
    return f, v


def row(label, widget, hint=None):
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 2, 0, 2)
    col = QVBoxLayout()
    col.setSpacing(1)
    l = QLabel(label)
    l.setFont(theme.font(10.5, 600))
    l.setStyleSheet("border:none;background:transparent;")
    col.addWidget(l)
    if hint:
        s = QLabel(hint)
        s.setStyleSheet(f"color:{MUTED};border:none;background:transparent;")
        s.setWordWrap(True)
        col.addWidget(s)
    h.addLayout(col, 1)
    h.addWidget(widget)
    return w


def page(title):
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.Shape.NoFrame)
    body = QWidget()
    body.setStyleSheet(".QWidget{background:white;}")
    v = QVBoxLayout(body)
    v.setContentsMargins(28, 24, 28, 24)
    v.setSpacing(14)
    h = QLabel(title)
    h.setFont(theme.font(20, 800))
    h.setStyleSheet(f"color:{NAVY};")
    v.addWidget(h)
    sc.setWidget(body)
    return sc, v


class Swatch(QWidget):
    clicked = pyqtSignal()

    def __init__(self, color, selected):
        super().__init__()
        self.c, self.sel = QColor(color), selected
        self.setFixedSize(38, 38)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        self.clicked.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.sel:
            p.setPen(QPen(self.c, 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(2, 2, 34, 34))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.c)
        p.drawEllipse(QRectF(7, 7, 24, 24))


class ModeCard(QWidget):
    """Light / Dark / System choice with a little preview of what it looks like."""
    clicked = pyqtSignal()

    def __init__(self, mode, label, selected):
        super().__init__()
        self.mode, self.label, self.sel = mode, label, selected
        self.setFixedSize(150, 118)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        self.clicked.emit()

    def _mini(self, p, r, dark):
        from PyQt6.QtGui import QPainterPath
        bg, bar, line = (QColor("#1A2233"), QColor("#2C3852"), QColor("#3A4866")) if dark else \
                        (QColor("#FFFFFF"), QColor("#E3E8F0"), QColor("#C9D3E2"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, 8, 8)
        p.setBrush(bar)
        p.drawRoundedRect(QRectF(r.x() + 6, r.y() + 6, r.width() - 12, 8), 3, 3)
        p.setBrush(line)
        for i in range(3):
            p.drawRoundedRect(QRectF(r.x() + 6, r.y() + 22 + i * 11, (r.width() - 12) * (0.9 - i * 0.2), 5), 2.5, 2.5)
        p.setBrush(QColor(theme.DEFAULT_ACCENT))
        p.drawRoundedRect(QRectF(r.right() - 30, r.bottom() - 17, 24, 11), 5, 5)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(4, 4, 142, 80)
        from PyQt6.QtGui import QPainterPath
        if self.mode == "system":
            p.save()
            path = QPainterPath()
            path.addRoundedRect(r, 8, 8)
            p.setClipPath(path)
            half = QRectF(r.x(), r.y(), r.width() / 2, r.height())
            p.setClipRect(half)
            p.setClipPath(path, Qt.ClipOperation.IntersectClip)
            self._mini(p, r, False)
            p.setClipRect(QRectF(r.center().x(), r.y(), r.width() / 2, r.height()))
            p.setClipPath(path, Qt.ClipOperation.IntersectClip)
            self._mini(p, r, True)
            p.restore()
        else:
            self._mini(p, r, self.mode == "dark")
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(theme.DEFAULT_ACCENT) if self.sel else QColor(theme.pal.line), 3 if self.sel else 1.2))
        p.drawRoundedRect(r.adjusted(-1.5, -1.5, 1.5, 1.5), 10, 10)
        p.setPen(QColor(theme.pal.ink))
        f = theme.font(10, 700 if self.sel else 500)
        p.setFont(f)
        p.drawText(QRectF(0, 90, 150, 24), Qt.AlignmentFlag.AlignCenter, self.label)


class Thumb(QWidget):
    clicked = pyqtSignal()

    def __init__(self, pm: QPixmap, label, selected):
        super().__init__()
        self.pm, self.label, self.sel = pm, label, selected
        self.setFixedSize(170, 128)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        self.clicked.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(3, 3, 164, 96)
        from PyQt6.QtGui import QPainterPath
        path = QPainterPath()
        path.addRoundedRect(r, 14, 14)
        p.setClipPath(path)
        p.drawPixmap(r.toRect(), self.pm)
        p.setClipping(False)
        if self.sel:
            p.setPen(QPen(QColor(theme.DEFAULT_ACCENT), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 14, 14)
        p.setPen(QColor(theme.pal.ink))
        p.setFont(theme.font(10, 600))
        p.drawText(QRectF(0, 102, 170, 24), Qt.AlignmentFlag.AlignCenter, self.label)


class SettingsApp(QWidget):
    PAGES = ["Wallpaper", "Sounds & Ringtones", "Appearance", "Network", "Region & Keyboard", "About"]

    def __init__(self, ctx, **kw):
        super().__init__()
        self.ctx = ctx
        self.cfg = ctx.cfg
        self.window_title = "Settings"
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        side = QFrame()
        side.setFixedWidth(216)
        side.setStyleSheet(f".QFrame{{background:{theme.SURFACE_2};border-right:1px solid {LINE};}}")
        sv = QVBoxLayout(side)
        sv.setContentsMargins(10, 14, 10, 10)
        self.nav = QListWidget()
        self.nav.setStyleSheet("QListWidget{background:transparent;border:none;}")
        icons = {"Wallpaper": "image", "Sounds & Ringtones": "audio", "Appearance": "editor", "Network": "browser",
                 "Region & Keyboard": "files", "About": "settings"}
        from core.icons import tile_pixmap
        for n in self.PAGES:
            it = QListWidgetItem(QIcon(tile_pixmap(icons[n], 24)), n)
            it.setSizeHint(QSize(0, 40))
            self.nav.addItem(it)
        self.nav.setIconSize(QSize(24, 24))
        sv.addWidget(self.nav)
        root.addWidget(side)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.builders = [self.p_wallpaper, self.p_sounds, self.p_appearance, self.p_network, self.p_region, self.p_about]
        for b in self.builders:
            self.stack.addWidget(QWidget())
        self.nav.currentRowChanged.connect(self._go)
        self.nav.setCurrentRow(0)

    def _go(self, i):
        old = self.stack.widget(i)
        new = self.builders[i]()
        self.stack.removeWidget(old)
        old.deleteLater()
        self.stack.insertWidget(i, new)
        self.stack.setCurrentIndex(i)

    def _rebuild(self):
        self._go(self.nav.currentRow())

    def handle_args(self, page=None, **kw):
        if page in self.PAGES:
            self.nav.setCurrentRow(self.PAGES.index(page))

    # ------------------------------------------------------------ wallpaper
    def p_wallpaper(self):
        sc, v = page("Wallpaper")
        wp = self.cfg["wallpaper"]
        c, cv = card("Animated fluid")
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, name in enumerate(PRESETS):
            t = Thumb(preset_thumbnail(name, 164, 96), name, wp["mode"] == "preset" and wp["preset"] == name)
            t.clicked.connect(lambda n=name: self._set_wp(mode="preset", preset=n))
            grid.addWidget(t, i // 3, i % 3)
        cv.addLayout(grid)
        anim = QCheckBox("Animate the wallpaper")
        anim.setChecked(wp.get("animated", True))
        anim.toggled.connect(lambda x: self.cfg.update_nested("wallpaper", animated=x))
        cv.addWidget(row("Animation", anim, "Turn off to save battery on slower computers."))
        v.addWidget(c)

        c2, c2v = card("Your own picture or colour")
        cur = QLabel(Path(wp["image"]).name if wp["mode"] == "image" and wp["image"] else "No picture selected")
        cur.setStyleSheet(f"color:{MUTED};border:none;")
        b = QPushButton("Choose picture…")
        b.clicked.connect(self._pick_image)
        c2v.addWidget(row("Picture", b, None))
        c2v.addWidget(cur)
        b2 = QPushButton("Pick colour…")
        b2.clicked.connect(self._pick_color)
        c2v.addWidget(row("Solid colour", b2, "A soft gradient built from the colour you choose."))
        v.addWidget(c2)
        v.addStretch(1)
        return sc

    def _set_wp(self, **kw):
        self.cfg.update_nested("wallpaper", **kw)
        self._rebuild()

    def _pick_image(self):
        f, _ = QFileDialog.getOpenFileName(self, "Choose wallpaper", str(USERDATA / "Pictures"), "Images (*.png *.jpg *.jpeg *.bmp *.webp)")
        if f:
            dest = USERDATA / "Pictures" / "Wallpapers"
            dest.mkdir(parents=True, exist_ok=True)
            out = dest / Path(f).name
            if Path(f).resolve() != out.resolve():
                shutil.copy2(f, out)
            self._set_wp(mode="image", image=str(out))

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(self.cfg["wallpaper"].get("color", "#012652")), self, "Wallpaper colour")
        if c.isValid():
            self._set_wp(mode="color", color=c.name())

    # ------------------------------------------------------------ sounds
    def p_sounds(self):
        sc, v = page("Sounds & Ringtones")
        tones = available_tones(self.cfg)

        def combo(key, label, hint):
            cb = QComboBox()
            cb.setMinimumWidth(190)
            cb.addItems(list(tones))
            cb.setCurrentText(self.cfg[key])
            cb.currentTextChanged.connect(lambda t, k=key: (self.cfg.set(k, t), self.ctx.sounds.preview(t)))
            return row(label, cb, hint)

        c, cv = card("Calls and messages")
        cv.addWidget(combo("ringtone", "Ringtone", "Plays when someone calls you. Changing it plays a preview."))
        cv.addWidget(combo("message_tone", "Message tone", "Plays when a new message arrives."))
        vol = QSlider(Qt.Orientation.Horizontal)
        vol.setRange(0, 100)
        vol.setValue(self.cfg["ringtone_volume"])
        vol.setMinimumWidth(190)
        vol.valueChanged.connect(lambda x: self.cfg.set("ringtone_volume", x))
        cv.addWidget(row("Volume", vol))
        pr = QHBoxLayout()
        for text, fn in (("▶  Preview ringtone", lambda: self.ctx.sounds.preview(self.cfg["ringtone"])),
                         ("▶  Preview message tone", lambda: self.ctx.sounds.preview(self.cfg["message_tone"])),
                         ("■  Stop", self.ctx.sounds.stop_preview)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            pr.addWidget(b)
        pr.addStretch(1)
        cv.addLayout(pr)
        v.addWidget(c)

        c2, c2v = card("Your own ringtones")
        lst = QLabel("\n".join("• " + r["name"] for r in self.cfg["custom_ringtones"]) or "No custom ringtones yet. Import an MP3 or WAV.")
        lst.setStyleSheet(f"color:{MUTED};border:none;")
        c2v.addWidget(lst)
        hb = QHBoxLayout()
        add = QPushButton("Import ringtone…")
        add.setProperty("primary", True)
        add.clicked.connect(self._import_tone)
        hb.addWidget(add)
        if self.cfg["custom_ringtones"]:
            rm = QPushButton("Remove all")
            rm.setProperty("danger", True)
            rm.clicked.connect(self._clear_tones)
            hb.addWidget(rm)
        hb.addStretch(1)
        c2v.addLayout(hb)
        v.addWidget(c2)
        v.addStretch(1)
        return sc

    def _import_tone(self):
        f, _ = QFileDialog.getOpenFileName(self, "Import ringtone", str(USERDATA / "Music"), AUDIO_FILTER)
        if not f:
            return
        src = Path(f)
        dest = SOUND_DIR / "Custom"
        dest.mkdir(parents=True, exist_ok=True)
        out = dest / src.name
        shutil.copy2(src, out)
        items = [r for r in self.cfg["custom_ringtones"] if r["name"] != src.stem]
        items.append({"name": src.stem, "path": str(out)})
        self.cfg.set("custom_ringtones", items)
        self.cfg.set("ringtone", src.stem)
        self.ctx.sounds.preview(src.stem)
        self._rebuild()

    def _clear_tones(self):
        for k in ("ringtone", "message_tone"):
            if self.cfg[k] in [r["name"] for r in self.cfg["custom_ringtones"]]:
                self.cfg.set(k, "Aurora" if k == "ringtone" else "Chime")
        self.cfg.set("custom_ringtones", [])
        self._rebuild()

    # ------------------------------------------------------------ appearance
    def p_appearance(self):
        sc, v = page("Appearance")
        cm, cmv = card("Theme")
        mh = QHBoxLayout()
        mh.setSpacing(14)
        for mode, label in (("light", "Light"), ("dark", "Dark"), ("system", "System")):
            m = ModeCard(mode, label, self.cfg["theme_mode"] == mode)
            m.clicked.connect(lambda x=mode: (self.cfg.set("theme_mode", x), QTimer.singleShot(0, self._rebuild)))
            mh.addWidget(m)
        mh.addStretch(1)
        cmv.addLayout(mh)
        v.addWidget(cm)
        c, cv = card("Accent colour")
        h = QHBoxLayout()
        for name, hexv in ACCENTS.items():
            s = Swatch(hexv, self.cfg["accent"].lower() == hexv.lower())
            s.setToolTip(name)
            s.clicked.connect(lambda x=hexv: (self.cfg.set("accent", x), self._rebuild()))
            h.addWidget(s)
        h.addStretch(1)
        cv.addLayout(h)
        v.addWidget(c)
        c2, c2v = card("Desktop")
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(40, 72)
        sl.setValue(self.cfg["dock_size"])
        sl.setMinimumWidth(190)
        sl.sliderReleased.connect(lambda: self.cfg.set("dock_size", sl.value()))
        c2v.addWidget(row("Taskbar icon size", sl))
        cb = QCheckBox()
        cb.setChecked(self.cfg["clock_24h"])
        cb.toggled.connect(lambda x: self.cfg.set("clock_24h", x))
        c2v.addWidget(row("24-hour clock", cb))
        v.addWidget(c2)
        v.addStretch(1)
        return sc

    # ------------------------------------------------------------ network
    def p_network(self):
        sc, v = page("Network")
        net = self.ctx.net
        c, cv = card("This device")
        name = QLineEdit(self.cfg["username"])
        name.setMinimumWidth(200)
        name.setMaxLength(24)
        name.editingFinished.connect(lambda: name.text().strip() and self.cfg.set("username", name.text().strip()))
        cv.addWidget(row("Device name", name, "Other CloudOS users see this name in Messages."))
        vis = QCheckBox()
        vis.setChecked(self.cfg["visible_on_network"])
        vis.toggled.connect(lambda x: self.cfg.set("visible_on_network", x))
        cv.addWidget(row("Visible on the network", vis, "When off, others can't find you automatically."))
        v.addWidget(c)
        c2, c2v = card("Network bridge")
        status = QLabel(f"{'● Active' if net.running else '○ Stopped'}   ·   {net.ip}:{net.port}")
        status.setStyleSheet(f"color:{'#1FA463' if net.running else '#F28A2E'};font-weight:600;border:none;")
        c2v.addWidget(status)
        peers = net.peers.values()
        t = QLabel("\n".join(f"• {p['name']}   {p['ip']}" for p in peers) or "No other devices found right now.")
        t.setStyleSheet(f"color:{MUTED};border:none;")
        c2v.addWidget(t)
        b = QPushButton("Rescan network")
        b.clicked.connect(lambda: (net._broadcast(), net.scan_subnet()))
        b2 = QPushButton("Restart bridge")
        b2.clicked.connect(lambda: (net.stop(), net.start(), self._rebuild()))
        hb = QHBoxLayout()
        hb.addWidget(b)
        hb.addWidget(b2)
        hb.addStretch(1)
        c2v.addLayout(hb)
        v.addWidget(c2)
        v.addStretch(1)
        return sc

    # ------------------------------------------------------------ region & keyboard
    def p_region(self):
        sc, v = page("Region & Keyboard")
        c, cv = card("Region")
        rb = QComboBox()
        rb.setMinimumWidth(220)
        rb.addItems([r[0] for r in REGIONS])
        rb.setCurrentText(self.cfg["region"]["name"])

        def set_region(n):
            r = next(x for x in REGIONS if x[0] == n)
            self.cfg.set("region", {"name": r[0], "tz": r[1], "locale": r[2]})
        rb.currentTextChanged.connect(set_region)
        cv.addWidget(row("Country or region", rb))
        v.addWidget(c)
        c2, c2v = card("Keyboard")
        kb = QComboBox()
        kb.setMinimumWidth(220)
        kb.addItems([k[0] for k in KEYBOARDS])
        kb.setCurrentText(self.cfg["keyboard"]["name"])

        def set_kb(n):
            code = next(x[1] for x in KEYBOARDS if x[0] == n)
            self.cfg.set("keyboard", {"name": n, "code": code})
            apply_keyboard(code)
        kb.currentTextChanged.connect(set_kb)
        c2v.addWidget(row("Layout", kb))
        test = QLineEdit()
        test.setPlaceholderText("Type here to test")
        c2v.addWidget(test)
        v.addWidget(c2)
        v.addStretch(1)
        return sc

    # ------------------------------------------------------------ about
    def p_about(self):
        sc, v = page("About")
        c, cv = card()
        h = QHBoxLayout()
        lg = QLabel()
        lg.setPixmap(logo_pixmap(72))
        lg.setStyleSheet("border:none;")
        col = QVBoxLayout()
        n = QLabel(OS_NAME)
        n.setFont(theme.font(18, 800))
        n.setStyleSheet(f"color:{NAVY};border:none;")
        ver = QLabel(f"Version {OS_VERSION}")
        ver.setStyleSheet(f"color:{MUTED};border:none;")
        col.addWidget(n)
        col.addWidget(ver)
        h.addWidget(lg)
        h.addLayout(col, 1)
        wn = QPushButton("What's new")
        wn.setProperty("flat", True)
        wn.clicked.connect(lambda: __import__("core.update_screen", fromlist=["x"]).show_changelog(self))
        h.addWidget(wn)
        cv.addLayout(h)
        from core import github_update
        ur = QHBoxLayout()
        self.upd_label = QLabel("")
        self.upd_label.setStyleSheet(f"color:{MUTED};border:none;")
        self.upd_label.setWordWrap(True)
        self.upd_btn = QPushButton("Check for updates")
        self.upd_btn.setProperty("flat", True)
        ur.addWidget(self.upd_label, 1)
        ur.addWidget(self.upd_btn)
        cv.addLayout(ur)
        upd = github_update.updater()

        def _set(t, busy=None):
            try:
                self.upd_label.setText(t)
                if busy is not None:
                    self.upd_btn.setEnabled(not busy)
            except RuntimeError:
                pass                                   # page was rebuilt
        for sig, fn in ((upd.status, lambda t: _set(t, True)),
                        (upd.up_to_date, lambda v: _set(f"CloudOS {v} is the latest version.", False)),
                        (upd.installed, lambda v: _set(f"Version {v} downloaded. Restart CloudOS to finish.", False)),
                        (upd.failed, lambda t: _set(t, False))):
            sig.connect(fn)
        self.upd_btn.clicked.connect(lambda: upd.check())
        auto = QCheckBox("Check for updates automatically at startup")
        auto.setChecked(bool(self.cfg["auto_update"]))
        auto.toggled.connect(lambda on: self.cfg.set("auto_update", bool(on)))
        cv.addWidget(auto)
        v.addWidget(c)
        c2, c2v = card("Your computer")
        cpu = self.cfg["cpu"]["name"] or "Unknown"
        info = detect_cpu()
        rows = [("Processor", cpu), ("Cores / threads", f"{info['cores']} / {info['threads']}"),
                ("Architecture", info["arch"]), ("Device name", self.cfg["username"]),
                ("Region", self.cfg["region"]["name"]), ("Last boot time", f"{self.cfg['last_boot_seconds']:.1f} seconds"),
                ("Uptime", f"{int((time.time() - self.ctx.started) // 60)} min")]
        for k, val in rows:
            l = QLabel(val)
            l.setStyleSheet(f"color:{MUTED};border:none;")
            l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            c2v.addWidget(row(k, l))
        v.addWidget(c2)
        c3, c3v = card("Reset")
        b = QPushButton("Run first-time setup again")
        b.clicked.connect(self._rerun_setup)
        c3v.addWidget(row("Setup", b, "Restarts CloudOS and shows the welcome setup. Your files are kept."))
        v.addWidget(c3)
        v.addStretch(1)
        return sc

    def _rerun_setup(self):
        if QMessageBox.question(self, "Run setup again", "CloudOS will restart and show the setup. Your files are kept.") == QMessageBox.StandardButton.Yes:
            self.cfg.set("setup_done", False)
            self.ctx.desktop.power("restart")


def create(ctx, **kw):
    return SettingsApp(ctx)
