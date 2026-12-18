"""Synthesised ringtones + playback. No audio files are bundled; tones are generated on first run."""
import array
import math
import wave
from pathlib import Path
from PyQt6.QtCore import QObject, QUrl
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from .theme import USERDATA

SOUND_DIR = USERDATA / "Music" / "Ringtones"
SR = 44100

# note name -> Hz
N = {"C4": 261.63, "D4": 293.66, "E4": 329.63, "F4": 349.23, "G4": 392.00, "A4": 440.00, "B4": 493.88,
     "C5": 523.25, "D5": 587.33, "E5": 659.25, "G5": 783.99, "A5": 880.00, "C6": 1046.5}


def _tone(buf, start, freq, dur, vol=0.5, kind="sine", decay=4.0):
    n = int(dur * SR)
    s0 = int(start * SR)
    need = s0 + n
    if len(buf) < need:
        buf.extend([0.0] * (need - len(buf)))
    for i in range(n):
        t = i / SR
        env = min(1.0, i / (0.006 * SR)) * math.exp(-decay * t / max(dur, 0.01))
        if kind == "sine":
            v = math.sin(2 * math.pi * freq * t)
        elif kind == "bell":
            v = math.sin(2 * math.pi * freq * t) + 0.45 * math.sin(2 * math.pi * freq * 2.76 * t) * math.exp(-5 * t)
        elif kind == "marimba":
            v = math.sin(2 * math.pi * freq * t) + 0.3 * math.sin(2 * math.pi * freq * 4 * t) * math.exp(-12 * t)
        else:  # square-ish digital
            v = 1.0 if math.sin(2 * math.pi * freq * t) > 0 else -1.0
            v *= 0.45
        buf[s0 + i] += v * env * vol


def _write(path: Path, buf, total):
    if len(buf) < int(total * SR):
        buf.extend([0.0] * (int(total * SR) - len(buf)))
    peak = max(1e-6, max(abs(x) for x in buf))
    scale = min(1.0, 0.85 / peak)
    data = array.array("h", (int(max(-1, min(1, x * scale)) * 32767) for x in buf))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())


def _melody(path, notes, total, kind="sine", decay=4.0, vol=0.5):
    buf = []
    for start, note, dur in notes:
        _tone(buf, start, N[note], dur, vol, kind, decay)
    _write(path, buf, total)


BUILTIN = {
    "Aurora":  lambda p: _melody(p, [(0.0, "C5", .5), (0.18, "E5", .5), (0.36, "G5", .5), (0.54, "C6", .9), (1.6, "G5", .5), (1.78, "E5", .6)], 3.0, "bell", 3.0, .45),
    "Pulse":   lambda p: _melody(p, [(0.0, "A5", .16), (0.22, "A5", .16), (1.2, "A5", .16), (1.42, "A5", .16)], 2.4, "sine", 6.0, .55),
    "Chime":   lambda p: _melody(p, [(0.0, "E5", .7), (0.2, "A5", 1.0)], 1.5, "bell", 4.0, .5),
    "Marimba": lambda p: _melody(p, [(0.0, "C5", .35), (0.15, "G4", .35), (0.30, "E5", .35), (0.45, "C5", .5), (1.5, "D5", .35), (1.65, "A4", .4)], 2.6, "marimba", 5.0, .6),
    "Digital": lambda p: _melody(p, [(0.0, "A4", .1), (0.12, "C5", .1), (0.24, "E5", .1), (0.36, "A5", .2), (1.2, "A4", .1), (1.32, "C5", .1), (1.44, "E5", .1), (1.56, "A5", .2)], 2.3, "digital", 3.0, .35),
    "Ringback": lambda p: _melody(p, [(0.0, "A4", .9), (0.0, "E5", .9)], 4.0, "sine", 0.6, .3),
}


def ensure_sounds():
    SOUND_DIR.mkdir(parents=True, exist_ok=True)
    for name, fn in BUILTIN.items():
        p = SOUND_DIR / f"{name}.wav"
        if not p.exists():
            try:
                fn(p)
            except Exception:
                pass


def available_tones(cfg) -> dict[str, str]:
    ensure_sounds()
    out = {n: str(SOUND_DIR / f"{n}.wav") for n in BUILTIN if n != "Ringback"}
    for c in cfg["custom_ringtones"]:
        if Path(c["path"]).exists():
            out[c["name"]] = c["path"]
    return out


class SoundPlayer(QObject):
    """One QMediaPlayer; play a file once or loop it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.out = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.out)

    def play(self, path: str, loop=False, volume=0.8):
        self.out.setVolume(max(0.0, min(1.0, volume)))
        self.player.setLoops(QMediaPlayer.Loops.Infinite if loop else QMediaPlayer.Loops.Once)
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()

    def stop(self):
        self.player.stop()

    @property
    def playing(self):
        return self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState


class SoundCenter(QObject):
    """System sound service: ringtone (looping), ringback and the message tone."""

    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.ring = SoundPlayer(self)
        self.fx = SoundPlayer(self)
        ensure_sounds()

    def _vol(self, v):
        return 0.0 if self.cfg["muted"] else v * self.cfg["master_volume"] / 100

    def _path(self, name):
        return available_tones(self.cfg).get(name) or str(SOUND_DIR / "Aurora.wav")

    def start_ringtone(self):
        self.ring.play(self._path(self.cfg["ringtone"]), loop=True, volume=self._vol(self.cfg["ringtone_volume"] / 100))

    def start_ringback(self):
        self.ring.play(str(SOUND_DIR / "Ringback.wav"), loop=True, volume=self._vol(0.5))

    def stop_ring(self):
        self.ring.stop()

    def message_tone(self):
        self.fx.play(self._path(self.cfg["message_tone"]), volume=self._vol(self.cfg["ringtone_volume"] / 100))

    def preview(self, name):
        self.fx.play(self._path(name), volume=self._vol(self.cfg["ringtone_volume"] / 100))

    def stop_preview(self):
        self.fx.stop()
