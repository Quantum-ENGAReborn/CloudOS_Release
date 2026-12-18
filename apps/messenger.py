"""Messages: chat with every CloudOS device on the network. Text, photos, voice calls, history."""
import base64
import json
import time
import uuid
from pathlib import Path
from PyQt6.QtCore import Qt, QSize, QTimer, QRectF, pyqtSignal, QByteArray, QBuffer, QIODevice
from PyQt6.QtGui import QColor, QPainter, QPixmap, QImage, QFontMetrics, QLinearGradient
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit, QListWidget,
                             QListWidgetItem, QScrollArea, QFrame, QFileDialog, QStackedWidget, QInputDialog,
                             QMessageBox, QSizePolicy)
from core import theme
from core.inapp import QFileDialog, QInputDialog, QMessageBox   # in-window UI instead of OS dialogs
from core.theme import USERDATA, MUTED, LINE, INK

HIST = USERDATA / ".messages"
IMG_DIR = USERDATA / "Pictures" / "Received"
MAX_IMG_DIM = 1600


class History:
    """Per-peer JSON history on disk so chats survive restarts."""

    def __init__(self):
        HIST.mkdir(parents=True, exist_ok=True)

    def path(self, pid):
        return HIST / f"{''.join(c for c in pid if c.isalnum())}.json"

    def load(self, pid):
        try:
            return json.loads(self.path(pid).read_text())
        except Exception:
            return {"name": "", "msgs": [], "unread": 0}

    def save(self, pid, data):
        try:
            self.path(pid).write_text(json.dumps(data))
        except Exception:
            pass

    def all_ids(self):
        return [p.stem for p in HIST.glob("*.json")]


def avatar(name: str, size=40) -> QPixmap:
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    palette = [("#4FA3FF", "#2F6BFF"), ("#FF7A9C", "#E5326A"), ("#52D68A", "#1FA463"), ("#B07BFF", "#6A3FE0"),
               ("#FFC857", "#F2A01C"), ("#35D0E6", "#1A8FE3")]
    a, b = palette[sum(map(ord, name or "?")) % len(palette)]
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor(a))
    g.setColorAt(1, QColor(b))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(QRectF(0, 0, size, size))
    p.setPen(QColor("white"))
    f = theme.font(size * 0.34, 800)
    p.setFont(f)
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, (name or "?")[:1].upper())
    p.end()
    return pm


class Bubble(QFrame):
    def __init__(self, m, mine, accent, on_image):
        super().__init__()
        self.setStyleSheet("background:transparent;")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)
        box = QFrame()
        box.setMaximumWidth(420)
        bg, fg = (accent, "white") if mine else ("#EEF2F8", INK)
        box.setStyleSheet(f".QFrame{{background:{bg};border-radius:18px;}}")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(12, 8, 12, 6)
        bl.setSpacing(3)
        kind = m.get("t")
        if kind == "img":
            lbl = QLabel()
            pm = QPixmap(m.get("path", ""))
            if not pm.isNull():
                lbl.setPixmap(pm.scaled(300, 260, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                lbl.setCursor(Qt.CursorShape.PointingHandCursor)
                lbl.mousePressEvent = lambda e, p=m.get("path"): on_image(p)
            else:
                lbl.setText("📷 Photo unavailable")
                lbl.setStyleSheet(f"color:{fg};")
            lbl.setStyleSheet("background:transparent;")
            bl.addWidget(lbl)
        elif kind == "event":
            pass
        else:
            t = QLabel(m.get("text", ""))
            t.setWordWrap(True)
            t.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            t.setFont(theme.font(11))
            t.setStyleSheet(f"color:{fg};background:transparent;")
            bl.addWidget(t)
        ts = QLabel(time.strftime("%H:%M", time.localtime(m.get("ts", time.time()))))
        ts.setFont(theme.font(8))
        ts.setAlignment(Qt.AlignmentFlag.AlignRight)
        ts.setStyleSheet(f"color:{'rgba(255,255,255,0.75)' if mine else MUTED};background:transparent;")
        bl.addWidget(ts)
        if mine:
            row.addStretch(1)
            row.addWidget(box)
        else:
            row.addWidget(box)
            row.addStretch(1)


class EventLine(QLabel):
    def __init__(self, text):
        super().__init__(text)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFont(theme.font(9, 600))
        self.setStyleSheet(f"color:{MUTED};background:transparent;padding:6px;")


class ChatView(QWidget):
    send_text = pyqtSignal(str)
    send_image = pyqtSignal(str)
    call = pyqtSignal()

    def __init__(self, accent, open_image):
        super().__init__()
        self.accent = accent
        self.open_image = open_image
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        head = QFrame()
        head.setStyleSheet(f".QFrame{{background:white;border-bottom:1px solid {LINE};}}")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(18, 10, 14, 10)
        self.av = QLabel()
        self.av.setStyleSheet("border:none;")
        col = QVBoxLayout()
        col.setSpacing(0)
        self.title = QLabel("")
        self.title.setFont(theme.font(12.5, 700))
        self.title.setStyleSheet("border:none;")
        self.sub = QLabel("")
        self.sub.setStyleSheet(f"color:{MUTED};border:none;")
        col.addWidget(self.title)
        col.addWidget(self.sub)
        hl.addWidget(self.av)
        hl.addLayout(col, 1)
        self.call_b = QPushButton("✆  Call")
        self.call_b.setProperty("primary", True)
        self.call_b.clicked.connect(self.call)
        hl.addWidget(self.call_b)
        v.addWidget(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet("QScrollArea{background:white;}")
        self.holder = QWidget()
        self.holder.setStyleSheet(".QWidget{background:white;}")
        self.col = QVBoxLayout(self.holder)
        self.col.setContentsMargins(20, 12, 20, 12)
        self.col.setSpacing(2)
        self.col.addStretch(1)
        self.scroll.setWidget(self.holder)
        v.addWidget(self.scroll, 1)
        comp = QFrame()
        comp.setStyleSheet(f".QFrame{{background:white;border-top:1px solid {LINE};}}")
        cl = QHBoxLayout(comp)
        cl.setContentsMargins(14, 10, 14, 12)
        self.photo = QPushButton("🖼")
        self.photo.setProperty("flat", True)
        self.photo.setFixedSize(42, 40)
        self.photo.setToolTip("Send a photo")
        self.input = QLineEdit()
        self.input.setPlaceholderText("Message")
        self.input.setStyleSheet("QLineEdit{border-radius:20px;padding:10px 18px;background:#F4F7FB;}QLineEdit:focus{background:white;}")
        self.send = QPushButton("Send")
        self.send.setProperty("primary", True)
        self.send.setMinimumHeight(40)
        cl.addWidget(self.photo)
        cl.addWidget(self.input, 1)
        cl.addWidget(self.send)
        v.addWidget(comp)
        self.send.clicked.connect(self._send)
        self.input.returnPressed.connect(self._send)
        self.photo.clicked.connect(self._pick)

    def set_peer(self, name, online, ip=""):
        self.title.setText(name)
        self.av.setPixmap(avatar(name, 40))
        self.sub.setText(f"● online · {ip}" if online else "offline")
        self.sub.setStyleSheet(f"color:{'#1FA463' if online else MUTED};border:none;")
        self.call_b.setEnabled(online)
        self.input.setEnabled(online)
        self.photo.setEnabled(online)
        self.send.setEnabled(online)
        self.input.setPlaceholderText("Message" if online else f"{name} is offline")

    def clear(self):
        while self.col.count() > 1:
            it = self.col.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    def add(self, m, mine):
        w = EventLine(m["text"]) if m.get("t") == "event" else Bubble(m, mine, self.accent, self.open_image)
        self.col.insertWidget(self.col.count() - 1, w)
        QTimer.singleShot(30, lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()))

    def _send(self):
        t = self.input.text().strip()
        if t:
            self.input.clear()
            self.send_text.emit(t)

    def _pick(self):
        f, _ = QFileDialog.getOpenFileName(self, "Send a photo", str(USERDATA / "Pictures"),
                                           "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)")
        if f:
            self.send_image.emit(f)


class MessagesApp(QWidget):
    def __init__(self, ctx, open_peer=None):
        super().__init__()
        self.ctx = ctx
        self.net = ctx.net
        self.window_title = "Messages"
        self.hist = History()
        self.cur = None
        self.cache = {}
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QFrame()
        side.setFixedWidth(280)
        side.setStyleSheet(f".QFrame{{background:{theme.SURFACE_2};border-right:1px solid {LINE};}}")
        sv = QVBoxLayout(side)
        sv.setContentsMargins(12, 14, 12, 12)
        sv.setSpacing(8)
        top = QHBoxLayout()
        h = QLabel("Messages")
        h.setFont(theme.font(15, 800))
        h.setStyleSheet("border:none;")
        self.scan_b = QPushButton("⟳")
        self.scan_b.setProperty("flat", True)
        self.scan_b.setFixedWidth(34)
        self.scan_b.setToolTip("Scan the network again")
        self.add_b = QPushButton("＋")
        self.add_b.setProperty("flat", True)
        self.add_b.setFixedWidth(34)
        self.add_b.setToolTip("Add a device by IP address")
        top.addWidget(h, 1)
        top.addWidget(self.scan_b)
        top.addWidget(self.add_b)
        sv.addLayout(top)
        self.me = QLabel("")
        self.me.setStyleSheet(f"color:{MUTED};border:none;")
        sv.addWidget(self.me)
        self.people = QListWidget()
        self.people.setIconSize(QSize(40, 40))
        self.people.setStyleSheet("QListWidget{background:transparent;border:none;}QListWidget::item{padding:8px 8px;border-radius:12px;}")
        sv.addWidget(self.people, 1)
        self.empty = QLabel("No devices found yet.\nOther CloudOS computers on this network appear here automatically.")
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet(f"color:{MUTED};border:none;padding:6px;")
        sv.addWidget(self.empty)
        root.addWidget(side)

        self.stack = QStackedWidget()
        ph = QLabel("Select a person to start chatting")
        ph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ph.setStyleSheet(f"color:{MUTED};background:white;font-size:14px;")
        self.chat = ChatView(ctx.cfg["accent"], self._open_image)
        self.stack.addWidget(ph)
        self.stack.addWidget(self.chat)
        root.addWidget(self.stack, 1)

        self.people.currentItemChanged.connect(self._pick)
        self.scan_b.clicked.connect(self._rescan)
        self.add_b.clicked.connect(self._add_manual)
        self.chat.send_text.connect(self._send_text)
        self.chat.send_image.connect(self._send_image)
        self.chat.call.connect(self._call)
        self.net.peers_changed.connect(self._refresh_people)
        self.net.message.connect(self._incoming)
        ctx.calls.state_changed.connect(lambda s: self._refresh_people())
        ctx.calls.log.connect(self._call_event)
        self._refresh_people()
        if open_peer:
            self.handle_args(open_peer=open_peer)

    def handle_args(self, open_peer=None, **kw):
        if open_peer:
            self._select(open_peer)

    # ------------------------------------------------------------ people list
    def _known(self):
        """Online peers + everyone we've chatted with before (shown as offline)."""
        out = {}
        for pid in self.hist.all_ids():
            d = self.hist.load(pid)
            if d.get("name"):
                out[pid] = {"id": pid, "name": d["name"], "online": False, "ip": "", "unread": d.get("unread", 0),
                            "last": (d["msgs"][-1] if d["msgs"] else None)}
        for pid, p in self.net.peers.items():
            d = self.hist.load(pid) if pid not in out else None
            e = out.get(pid) or {"id": pid, "unread": (d or {}).get("unread", 0),
                                 "last": ((d or {}).get("msgs") or [None])[-1]}
            e.update(name=p["name"], online=True, ip=p["ip"])
            out[pid] = e
        return sorted(out.values(), key=lambda e: (not e["online"], e["name"].lower()))

    def _refresh_people(self):
        sel = self.cur
        self.people.blockSignals(True)
        self.people.clear()
        people = self._known()
        for e in people:
            last = e.get("last")
            preview = ""
            if last:
                preview = "📷 Photo" if last.get("t") == "img" else last.get("text", "")
            sub = preview[:34] if preview else (e["ip"] if e["online"] else "offline")
            it = QListWidgetItem(QIcon_from(avatar(e["name"], 40)), f"{e['name']}{'   ●' if e['online'] else ''}"
                                 f"{'   (' + str(e['unread']) + ')' if e['unread'] else ''}\n{sub}")
            it.setData(Qt.ItemDataRole.UserRole, e["id"])
            self.people.addItem(it)
            if e["id"] == sel:
                self.people.setCurrentItem(it)
        self.people.blockSignals(False)
        n = sum(1 for e in people if e["online"])
        self.me.setText(f"You are {self.ctx.cfg['username']} · {self.net.ip}   ·   {n} online")
        self.empty.setVisible(not people)
        if sel:
            p = self.net.peers.get(sel)
            name = (p or {}).get("name") or self.hist.load(sel).get("name") or "Unknown"
            self.chat.set_peer(name, p is not None, (p or {}).get("ip", ""))

    def _rescan(self):
        self.net._broadcast()
        self.net.scan_subnet()
        self.ctx.desktop and self.ctx.desktop.toast("Messages", "Scanning the network…", "messages", ms=2500)

    def _add_manual(self):
        text, ok = QInputDialog.getText(self, "Add device", "Enter the other computer's address (ip:port shown in its Messages app):")
        if ok and ":" in text:
            ip, _, port = text.strip().rpartition(":")
            try:
                self.net.add_peer_manual(ip, int(port))
            except ValueError:
                QMessageBox.warning(self, "Add device", "Use the format 192.168.1.20:50123")

    # ------------------------------------------------------------ conversation
    def _pick(self, item, _prev=None):
        if item:
            self._select(item.data(Qt.ItemDataRole.UserRole))

    def _select(self, pid):
        self.cur = pid
        data = self.hist.load(pid)
        data["unread"] = 0
        if pid in self.net.peers:
            data["name"] = self.net.peers[pid]["name"]
        self.hist.save(pid, data)
        self.chat.clear()
        for m in data["msgs"]:
            self.chat.add(m, m.get("mine", False))
        self.stack.setCurrentWidget(self.chat)
        self._refresh_people()

    def _store(self, pid, m, mine, name=None):
        d = self.hist.load(pid)
        if name:
            d["name"] = name
        m = dict(m, mine=mine)
        d["msgs"].append(m)
        d["msgs"] = d["msgs"][-500:]
        if not mine and self.cur != pid:
            d["unread"] = d.get("unread", 0) + 1
        self.hist.save(pid, d)
        if self.cur == pid:
            self.chat.add(m, mine)
        return m

    def _send_text(self, text):
        if not self.cur:
            return
        m = self.net.send_text(self.cur, text)
        self._store(self.cur, {"t": "msg", "text": text, "ts": m["ts"], "id": m["id"]}, True)
        self._refresh_people()

    def _send_image(self, path):
        if not self.cur:
            return
        img = QImage(path)
        if img.isNull():
            return
        if max(img.width(), img.height()) > MAX_IMG_DIM:
            img = img.scaled(MAX_IMG_DIM, MAX_IMG_DIM, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "JPEG", 85) if not img.hasAlphaChannel() else img.save(buf, "PNG")
        fmt = "jpg" if not img.hasAlphaChannel() else "png"
        data = bytes(ba)
        m = self.net.send_image(self.cur, data, fmt, Path(path).name)
        IMG_DIR.mkdir(parents=True, exist_ok=True)
        out = IMG_DIR / f"sent_{m['id'][:8]}.{fmt}"
        out.write_bytes(data)
        self._store(self.cur, {"t": "img", "path": str(out), "ts": m["ts"], "id": m["id"]}, True)
        self._refresh_people()

    def _incoming(self, m):
        pid = m["from"]
        name = m.get("name", "Unknown")
        if m.get("t") == "img":
            try:
                IMG_DIR.mkdir(parents=True, exist_ok=True)
                ext = "".join(c for c in m.get("fmt", "jpg") if c.isalnum())[:4] or "jpg"
                out = IMG_DIR / f"{m['id'][:8]}.{ext}"
                out.write_bytes(base64.b64decode(m["data"]))
            except Exception:
                return
            rec = {"t": "img", "path": str(out), "ts": m.get("ts", time.time()), "id": m["id"]}
        else:
            rec = {"t": "msg", "text": str(m.get("text", "")), "ts": m.get("ts", time.time()), "id": m.get("id", uuid.uuid4().hex)}
        d = self.hist.load(pid)
        if any(x.get("id") == rec["id"] for x in d["msgs"]):
            return
        self._store(pid, rec, False, name)
        if self.cur == pid and self.isVisible():
            self.ctx.sounds.message_tone()
        self._refresh_people()

    def _call(self):
        if self.cur and not self.ctx.calls.call(self.cur):
            self.ctx.desktop and self.ctx.desktop.toast("Call", "Can't start a call right now", "messages")

    def _call_event(self, pid, kind, text):
        self._store(pid, {"t": "event", "text": ("✆ " + text), "ts": time.time()}, False)

    def _open_image(self, path):
        if self.ctx.desktop and path:
            self.ctx.desktop.open_path(path)


def QIcon_from(pm):
    from PyQt6.QtGui import QIcon
    return QIcon(pm)


def create(ctx, open_peer=None, **kw):
    return MessagesApp(ctx, open_peer)
