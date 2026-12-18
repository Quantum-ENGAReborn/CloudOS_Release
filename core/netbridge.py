"""CloudOS network bridge.

* Discovery  - UDP broadcast + unicast sweep of the local /24 so every CloudOS device on the
               same network shows up (works even when routers filter broadcast).
* Transport  - one TCP listener per device. Frames are  [type:1][length:4][payload].
               type 0 = JSON envelope (text, images as base64, call signalling)
               type 1 = raw 16 kHz mono PCM voice
* Manual add - peers can also be added by IP:port, which does a TCP hello handshake.
"""
import base64
import json
import socket
import struct
import time
import uuid
from PyQt6.QtCore import QObject, QTimer, pyqtSignal, QByteArray
from PyQt6.QtNetwork import (QHostAddress, QNetworkInterface, QTcpServer, QTcpSocket, QUdpSocket, QAbstractSocket)

DISCOVERY_PORT = 47474
PEER_TIMEOUT = 9.0
MAX_FRAME = 64 * 1024 * 1024


def local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class NetBridge(QObject):
    peers_changed = pyqtSignal()
    envelope = pyqtSignal(dict)           # any decoded JSON message from a peer
    message = pyqtSignal(dict)            # chat text / image (subset of envelope)
    call_signal = pyqtSignal(dict)        # call invite/accept/decline/end
    audio = pyqtSignal(str, bytes)        # peer id, PCM chunk
    status_changed = pyqtSignal(str)

    def __init__(self, device_id: str, name: str, discovery_port: int = DISCOVERY_PORT, parent=None):
        super().__init__(parent)
        self.id = device_id
        self.name = name
        self.visible = True
        self.discovery_port = discovery_port
        self.peers: dict[str, dict] = {}
        self.ip = "127.0.0.1"
        self.port = 0
        self.running = False
        self._udp = None
        self._server = None
        self._out: dict[str, QTcpSocket] = {}       # peer id -> outgoing socket
        self._buffers: dict[QTcpSocket, bytearray] = {}
        self._socket_peer: dict[QTcpSocket, str] = {}
        self._beacon = QTimer(self)
        self._beacon.setInterval(2000)
        self._beacon.timeout.connect(self._broadcast)
        self._prune = QTimer(self)
        self._prune.setInterval(1500)
        self._prune.timeout.connect(self._prune_peers)
        self._sweep = QTimer(self)
        self._sweep.setInterval(25000)
        self._sweep.timeout.connect(self.scan_subnet)

    # ------------------------------------------------------------ lifecycle
    def start(self) -> bool:
        if self.running:
            return True
        self.ip = local_ip()
        self._server = QTcpServer(self)
        self._server.newConnection.connect(self._on_connection)
        if not self._server.listen(QHostAddress.SpecialAddress.Any, 0):
            self.status_changed.emit("error: cannot open bridge port")
            return False
        self.port = self._server.serverPort()
        self._udp = QUdpSocket(self)
        ok = self._udp.bind(QHostAddress.SpecialAddress.AnyIPv4, self.discovery_port,
                            QUdpSocket.BindFlag.ShareAddress | QUdpSocket.BindFlag.ReuseAddressHint)
        if ok:
            self._udp.readyRead.connect(self._read_udp)
        self.running = True
        self._beacon.start()
        self._prune.start()
        self._sweep.start()
        self._broadcast()
        QTimer.singleShot(400, self.scan_subnet)
        self.status_changed.emit("active")
        return True

    def stop(self):
        self._beacon.stop()
        self._prune.stop()
        self._sweep.stop()
        for s in list(self._out.values()):
            s.abort()
        self._out.clear()
        if self._server:
            self._server.close()
        if self._udp:
            self._udp.close()
        self.running = False
        self.peers.clear()
        self.peers_changed.emit()

    def set_name(self, name):
        self.name = name

    def set_visible(self, v: bool):
        self.visible = v

    # ------------------------------------------------------------ discovery
    def _beacon_payload(self) -> bytes:
        return json.dumps({"cloudos": 1, "id": self.id, "name": self.name, "port": self.port}).encode()

    def _broadcast(self):
        if not self._udp or not self.visible:
            return
        data = QByteArray(self._beacon_payload())
        targets = {QHostAddress(QHostAddress.SpecialAddress.Broadcast)}
        for iface in QNetworkInterface.allInterfaces():
            if not (iface.flags() & QNetworkInterface.InterfaceFlag.IsUp):
                continue
            for entry in iface.addressEntries():
                b = entry.broadcast()
                if not b.isNull():
                    targets.add(b)
        for t in targets:
            self._udp.writeDatagram(data, t, self.discovery_port)

    def scan_subnet(self):
        """Unicast the beacon to every host in our /24 so filtered-broadcast networks still work."""
        if not self._udp or not self.visible or self.ip.startswith("127."):
            return
        base = ".".join(self.ip.split(".")[:3])
        data = QByteArray(self._beacon_payload())
        for i in range(1, 255):
            ip = f"{base}.{i}"
            if ip != self.ip:
                self._udp.writeDatagram(data, QHostAddress(ip), self.discovery_port)

    def _read_udp(self):
        while self._udp and self._udp.hasPendingDatagrams():
            dg = self._udp.receiveDatagram()
            try:
                msg = json.loads(bytes(dg.data()).decode())
            except Exception:
                continue
            if msg.get("cloudos") != 1 or msg.get("id") == self.id:
                continue
            addr = dg.senderAddress()
            ip = addr.toString()
            if ip.startswith("::ffff:"):
                ip = ip[7:]
            self._register_peer(msg["id"], msg.get("name", "Unknown"), ip, int(msg.get("port", 0)))

    def _register_peer(self, pid, name, ip, port):
        new = pid not in self.peers
        old = self.peers.get(pid)
        self.peers[pid] = {"id": pid, "name": name, "ip": ip, "port": port, "seen": time.time()}
        if new or (old and (old["name"] != name or old["ip"] != ip or old["port"] != port)):
            self.peers_changed.emit()
        if new:
            self._hello(ip, port)

    def _prune_peers(self):
        now = time.time()
        dead = [k for k, v in self.peers.items() if now - v["seen"] > PEER_TIMEOUT and not v.get("manual")]
        for k in dead:
            self.peers.pop(k, None)
            s = self._out.pop(k, None)
            if s:
                s.abort()
        if dead:
            self.peers_changed.emit()

    def add_peer_manual(self, ip: str, port: int):
        """Connect straight to ip:port and exchange hellos (peer is kept even without beacons)."""
        self._hello(ip, port, manual=True)

    def _hello(self, ip: str, port: int, manual: bool = False):
        """TCP hello: makes discovery two-way even when UDP broadcast only travels one direction."""
        if not port:
            return
        s = QTcpSocket(self)
        self._wire(s)
        s.connected.connect(lambda: self._write_json(s, {"t": "hello", "from": self.id, "name": self.name,
                                                         "port": self.port, "manual": manual}))
        s.connectToHost(ip, port)

    # ------------------------------------------------------------ TCP plumbing
    def _on_connection(self):
        while self._server.hasPendingConnections():
            self._wire(self._server.nextPendingConnection())

    def _wire(self, s: QTcpSocket):
        self._buffers[s] = bytearray()
        s.readyRead.connect(lambda s=s: self._on_ready(s))
        s.disconnected.connect(lambda s=s: self._on_disc(s))

    def _on_disc(self, s):
        self._buffers.pop(s, None)
        pid = self._socket_peer.pop(s, None)
        if pid and self._out.get(pid) is s:
            self._out.pop(pid, None)
        try:
            s.deleteLater()
        except RuntimeError:      # already destroyed during shutdown
            pass

    def _on_ready(self, s: QTcpSocket):
        buf = self._buffers.get(s)
        if buf is None:
            return
        buf += bytes(s.readAll())
        while len(buf) >= 5:
            ftype, ln = struct.unpack(">BI", bytes(buf[:5]))
            if ln > MAX_FRAME:
                s.abort()
                return
            if len(buf) < 5 + ln:
                break
            payload = bytes(buf[5:5 + ln])
            del buf[:5 + ln]
            if ftype == 0:
                try:
                    self._handle_json(s, json.loads(payload.decode()))
                except Exception:
                    pass
            elif ftype == 1:
                pid = self._socket_peer.get(s)
                if pid:
                    self.audio.emit(pid, payload)

    def _handle_json(self, s: QTcpSocket, m: dict):
        pid = m.get("from")
        if not pid or pid == self.id:
            return
        peer_ip = s.peerAddress().toString()
        if peer_ip.startswith("::ffff:"):
            peer_ip = peer_ip[7:]
        self._socket_peer[s] = pid
        if m.get("t") == "hello":
            port = int(m.get("port", 0))
            if pid not in self.peers:
                self.peers[pid] = {"id": pid, "name": m.get("name", "?"), "ip": peer_ip, "port": port,
                                   "seen": time.time(), "manual": bool(m.get("manual"))}
                self.peers_changed.emit()
            else:
                self.peers[pid]["seen"] = time.time()
            if not m.get("reply"):
                self._write_json(s, {"t": "hello", "from": self.id, "name": self.name, "port": self.port, "reply": True})
            else:
                self._out[pid] = s
            return
        # learn / refresh sender
        if pid not in self.peers:
            self._register_peer(pid, m.get("name", "?"), peer_ip, int(m.get("port", 0)))
        else:
            self.peers[pid]["seen"] = time.time()
        self.envelope.emit(m)
        t = m.get("t")
        if t in ("msg", "img"):
            self.message.emit(m)
        elif t == "call":
            self.call_signal.emit(m)

    # ------------------------------------------------------------ sending
    def _write_frame(self, s: QTcpSocket, ftype: int, payload: bytes):
        s.write(struct.pack(">BI", ftype, len(payload)) + payload)

    def _write_json(self, s, obj):
        self._write_frame(s, 0, json.dumps(obj).encode())

    def _socket_for(self, pid: str) -> QTcpSocket | None:
        s = self._out.get(pid)
        if s and s.state() in (QAbstractSocket.SocketState.ConnectedState, QAbstractSocket.SocketState.ConnectingState):
            return s
        peer = self.peers.get(pid)
        if not peer or not peer["port"]:
            return None
        s = QTcpSocket(self)
        self._wire(s)
        self._socket_peer[s] = pid
        self._out[pid] = s
        s.connectToHost(peer["ip"], peer["port"])
        return s

    def send(self, pid: str, obj: dict) -> bool:
        s = self._socket_for(pid)
        if not s:
            return False
        obj = dict(obj, **{"from": self.id, "name": self.name, "port": self.port})
        self._write_json(s, obj)
        return True

    def send_audio(self, pid: str, pcm: bytes):
        s = self._out.get(pid)
        if s and s.state() == QAbstractSocket.SocketState.ConnectedState:
            self._write_frame(s, 1, pcm)

    # high level helpers --------------------------------------------------
    def send_text(self, pid: str, text: str, room: str = "") -> dict:
        m = {"t": "msg", "id": uuid.uuid4().hex, "ts": time.time(), "text": text, "room": room}
        self.send(pid, m)
        return m

    def send_image(self, pid: str, data: bytes, fmt: str, filename: str, room: str = "") -> dict:
        m = {"t": "img", "id": uuid.uuid4().hex, "ts": time.time(), "fmt": fmt, "filename": filename,
             "data": base64.b64encode(data).decode(), "room": room}
        self.send(pid, m)
        return m

    def send_call(self, pid: str, op: str):
        return self.send(pid, {"t": "call", "op": op, "ts": time.time()})
