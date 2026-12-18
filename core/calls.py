"""Voice calls between CloudOS devices: signalling over the network bridge + 16 kHz mono PCM audio."""
import time
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

try:
    from PyQt6.QtMultimedia import QAudioFormat, QAudioSink, QAudioSource, QMediaDevices
    HAVE_AUDIO = True
except Exception:   # pragma: no cover
    HAVE_AUDIO = False

CALL_TIMEOUT = 40  # seconds of ringing before giving up


class AudioEngine(QObject):
    """Microphone -> callback, and PCM bytes -> speaker. Degrades gracefully if no devices exist."""
    mic_data = pyqtSignal(bytes)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.source = self.sink = self.in_dev = self.out_dev = None
        self.has_mic = self.has_speaker = False

    def start(self):
        if not HAVE_AUDIO:
            return
        fmt = QAudioFormat()
        fmt.setSampleRate(16000)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        try:
            mic = QMediaDevices.defaultAudioInput()
            if not mic.isNull() and mic.isFormatSupported(fmt):
                self.source = QAudioSource(mic, fmt, self)
                self.in_dev = self.source.start()
                self.in_dev.readyRead.connect(self._read_mic)
                self.has_mic = True
        except Exception:
            self.has_mic = False
        try:
            spk = QMediaDevices.defaultAudioOutput()
            if not spk.isNull() and spk.isFormatSupported(fmt):
                self.sink = QAudioSink(spk, fmt, self)
                self.out_dev = self.sink.start()
                self.has_speaker = True
        except Exception:
            self.has_speaker = False

    def _read_mic(self):
        if self.in_dev:
            data = bytes(self.in_dev.readAll())
            if data:
                self.mic_data.emit(data)

    def play(self, pcm: bytes):
        if self.out_dev and self.sink and self.sink.bytesFree() >= len(pcm):
            self.out_dev.write(pcm)

    def stop(self):
        for s in (self.source, self.sink):
            if s:
                s.stop()
        self.source = self.sink = self.in_dev = self.out_dev = None
        self.has_mic = self.has_speaker = False


class CallManager(QObject):
    state_changed = pyqtSignal(str)      # idle | calling | ringing | active
    log = pyqtSignal(str, str, str)      # peer_id, kind ("missed"/"ended"/"declined"), text

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.state = "idle"
        self.peer_id = ""
        self.peer_name = ""
        self.started = 0.0
        self.muted = False
        self.audio = AudioEngine(self)
        self.audio.mic_data.connect(self._send_mic)
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(self._on_timeout)
        ctx.net.call_signal.connect(self._on_signal)
        ctx.net.audio.connect(self._on_audio)

    # --------------------------------------------------------------- public API
    def call(self, peer_id: str):
        if self.state != "idle" or peer_id not in self.ctx.net.peers:
            return False
        self._set(peer_id, "calling")
        self.ctx.net.send_call(peer_id, "invite")
        self.ctx.sounds.start_ringback()
        self._timeout.start(CALL_TIMEOUT * 1000)
        return True

    def accept(self):
        if self.state != "ringing":
            return
        self.ctx.net.send_call(self.peer_id, "accept")
        self._go_active()

    def decline(self):
        if self.state == "ringing":
            self.ctx.net.send_call(self.peer_id, "decline")
            self.log.emit(self.peer_id, "declined", "Declined call")
            self._end()

    def hangup(self):
        if self.state in ("calling", "active", "ringing"):
            was_active = self.state == "active"
            dur = int(time.time() - self.started) if was_active else 0
            self.ctx.net.send_call(self.peer_id, "end")
            self.log.emit(self.peer_id, "ended" if was_active else "cancelled",
                          f"Call ended · {dur // 60}:{dur % 60:02d}" if was_active else "Call cancelled")
            self._end()

    def set_muted(self, m: bool):
        self.muted = m

    @property
    def duration(self) -> int:
        return int(time.time() - self.started) if self.state == "active" else 0

    # --------------------------------------------------------------- internals
    def _set(self, pid, state):
        self.peer_id = pid
        self.peer_name = self.ctx.net.peers.get(pid, {}).get("name", self.peer_name or "Unknown")
        self.state = state
        self.state_changed.emit(state)

    def _go_active(self):
        self.ctx.sounds.stop_ring()
        self._timeout.stop()
        self.started = time.time()
        self.audio.start()
        self._set(self.peer_id, "active")

    def _end(self):
        self.ctx.sounds.stop_ring()
        self._timeout.stop()
        self.audio.stop()
        self.state = "idle"
        self.muted = False
        self.state_changed.emit("idle")

    def _on_timeout(self):
        if self.state == "calling":
            self.ctx.net.send_call(self.peer_id, "end")
            self.log.emit(self.peer_id, "missed", "No answer")
            self._end()
        elif self.state == "ringing":
            self.log.emit(self.peer_id, "missed", "Missed call")
            self._end()

    def _on_signal(self, m: dict):
        pid, op, name = m["from"], m.get("op"), m.get("name", "Unknown")
        if op == "invite":
            if self.state != "idle":
                self.ctx.net.send_call(pid, "decline")
                return
            self.peer_name = name
            self._set(pid, "ringing")
            self.ctx.sounds.start_ringtone()
            self._timeout.start(CALL_TIMEOUT * 1000)
        elif pid != self.peer_id:
            return
        elif op == "accept" and self.state == "calling":
            self._go_active()
        elif op == "decline" and self.state == "calling":
            self.log.emit(pid, "declined", f"{name} declined the call")
            self._end()
        elif op == "end":
            if self.state == "active":
                dur = self.duration
                self.log.emit(pid, "ended", f"Call ended · {dur // 60}:{dur % 60:02d}")
            elif self.state == "ringing":
                self.log.emit(pid, "missed", f"Missed call from {name}")
            self._end()

    def _send_mic(self, pcm: bytes):
        if self.state == "active" and not self.muted:
            self.ctx.net.send_audio(self.peer_id, pcm)

    def _on_audio(self, pid: str, pcm: bytes):
        if self.state == "active" and pid == self.peer_id:
            self.audio.play(pcm)
