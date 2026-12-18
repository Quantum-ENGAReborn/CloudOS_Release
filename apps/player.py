"""Media player for MP3 / MP4 / WAV / WEBM … (Qt Multimedia, FFmpeg backend)."""
import math
import random
import time
from pathlib import Path
from PyQt6.QtCore import Qt, QUrl, QTimer, QRectF, QPointF
from PyQt6.QtGui import QColor, QPainter, QLinearGradient, QPen
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QStackedWidget)
from core import theme
from core.icons import file_kind, tile_pixmap, draw_tile

MEDIA_EXT = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v"}


def fmt_time(ms: int) -> str:
    s = max(0, int(ms / 1000))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class AudioArt(QWidget):
    """Now-playing panel for audio: cover tile + ambient equaliser bars."""

    def __init__(self):
        super().__init__()
        self.title = ""
        self.playing = False
        self.seeds = [random.random() * 6 for _ in range(36)]
        self._t = QTimer(self)
        self._t.setInterval(33)
        self._t.timeout.connect(self.update)
        self._t.start()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        g = QLinearGradient(0, 0, W, H)
        g.setColorAt(0, QColor("#0B1B3F"))
        g.setColorAt(1, QColor("#2A1B5E"))
        p.fillRect(self.rect(), g)
        s = min(W, H) * 0.34
        draw_tile(p, "audio", QRectF((W - s) / 2, H * 0.14, s, s), 0.2)
        p.setPen(QColor("white"))
        p.setFont(theme.font(15, 700))
        p.drawText(QRectF(20, H * 0.14 + s + 16, W - 40, 34), Qt.AlignmentFlag.AlignCenter, self.title)
        n = len(self.seeds)
        bw = min(14.0, (W - 120) / n * 0.62)
        gap = bw * 0.6
        total = n * bw + (n - 1) * gap
        x0 = (W - total) / 2
        base = H - 40
        t = time.time()
        for i, sd in enumerate(self.seeds):
            lvl = (0.35 + 0.65 * abs(math.sin(t * (1.6 + sd * 0.2) + sd))) if self.playing else 0.08
            h = 10 + lvl * H * 0.16
            c = QColor("#7FB0FF")
            c.setAlpha(int(110 + 120 * lvl))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x0 + i * (bw + gap), base - h, bw, h), bw / 2, bw / 2)


class PlayerApp(QWidget):
    def __init__(self, ctx, path):
        super().__init__()
        self.ctx = ctx
        self.window_title = Path(path).name
        self.playlist = []
        self.idx = 0
        self._seeking = False
        self.audio_out = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio_out)
        self._own_vol = 0.8
        self._apply_vol()
        ctx.cfg.changed.connect(lambda k: self._apply_vol() if k in ("master_volume", "muted") else None)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.stack = QStackedWidget()
        self.art = AudioArt()
        self.video = QVideoWidget()
        self.video.setStyleSheet("background:black;")
        self.player.setVideoOutput(self.video)
        self.stack.addWidget(self.art)
        self.stack.addWidget(self.video)
        v.addWidget(self.stack, 1)
        self.err = QLabel("")
        self.err.setStyleSheet("color:#D6204A;padding:4px 16px;")
        self.err.hide()
        v.addWidget(self.err)

        bar = QWidget()
        bar.setStyleSheet(f".QWidget{{background:white;border-top:1px solid {theme.LINE};}}")
        bv = QVBoxLayout(bar)
        bv.setContentsMargins(18, 10, 18, 12)
        bv.setSpacing(6)
        row = QHBoxLayout()
        self.t_cur = QLabel("0:00")
        self.t_end = QLabel("0:00")
        for t in (self.t_cur, self.t_end):
            t.setStyleSheet(f"color:{theme.MUTED};border:none;")
            t.setMinimumWidth(42)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 0)
        row.addWidget(self.t_cur)
        row.addWidget(self.slider, 1)
        row.addWidget(self.t_end)
        bv.addLayout(row)
        ctl = QHBoxLayout()
        ctl.setSpacing(8)
        self.b_prev, self.b_play, self.b_next = QPushButton("⏮"), QPushButton("▶"), QPushButton("⏭")
        self.b_play.setProperty("primary", True)
        for b in (self.b_prev, self.b_play, self.b_next):
            b.setFixedSize(46, 40)
            b.setProperty('compact', True)
        self.title = QLabel(Path(path).name)
        self.title.setStyleSheet("border:none;font-weight:600;")
        self.vol = QSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(80)
        self.vol.setFixedWidth(110)
        self.b_full = QPushButton("⛶")
        self.b_full.setFixedSize(40, 40)
        self.b_full.setProperty('compact', True)
        self.b_full.setProperty("flat", True)
        ctl.addWidget(self.b_prev)
        ctl.addWidget(self.b_play)
        ctl.addWidget(self.b_next)
        ctl.addSpacing(10)
        ctl.addWidget(self.title, 1)
        sp = QLabel("🔈")
        sp.setStyleSheet("border:none;")
        ctl.addWidget(sp)
        ctl.addWidget(self.vol)
        ctl.addWidget(self.b_full)
        bv.addLayout(ctl)
        v.addWidget(bar)

        self.b_play.clicked.connect(self.toggle)
        self.b_prev.clicked.connect(lambda: self.step(-1))
        self.b_next.clicked.connect(lambda: self.step(1))
        self.vol.valueChanged.connect(lambda x: (setattr(self, "_own_vol", x / 100), self._apply_vol()))
        self.b_full.clicked.connect(self.fullscreen)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.slider.sliderReleased.connect(self._seek_done)
        self.slider.valueChanged.connect(lambda x: self.t_cur.setText(fmt_time(x)) if self._seeking else None)
        self.player.positionChanged.connect(self._pos)
        self.player.durationChanged.connect(self._dur)
        self.player.playbackStateChanged.connect(self._state)
        self.player.mediaStatusChanged.connect(self._status)
        self.player.errorOccurred.connect(self._error)
        self.player.hasVideoChanged.connect(lambda has: self.stack.setCurrentWidget(self.video if has else self.art))
        self.set_path(path)

    # ---------------------------------------------------------------- playlist
    def set_path(self, path):
        p = Path(path)
        kind = file_kind(p.name, False)
        try:
            self.playlist = sorted((f for f in p.parent.iterdir() if f.suffix.lower() in MEDIA_EXT and file_kind(f.name, False) == kind),
                                   key=lambda f: f.name.lower())
        except OSError:
            self.playlist = [p]
        self.idx = self.playlist.index(p) if p in self.playlist else 0
        if not self.playlist:
            self.playlist = [p]
        self._load()

    handle_args = lambda self, path=None, **kw: path and self.set_path(path)

    def _load(self):
        p = self.playlist[self.idx]
        self.err.hide()
        self.title.setText(p.name)
        self.art.title = p.stem
        self.window_title = p.name
        w = self.window()
        if hasattr(w, "set_title"):
            w.set_title(p.name)
        self.stack.setCurrentWidget(self.video if file_kind(p.name, False) == "video" else self.art)
        self.player.setSource(QUrl.fromLocalFile(str(p)))
        self.player.play()

    def step(self, d):
        if len(self.playlist) > 1:
            self.idx = (self.idx + d) % len(self.playlist)
            self._load()

    # ---------------------------------------------------------------- slots
    def _apply_vol(self):
        c = self.ctx.cfg
        self.audio_out.setVolume(0.0 if c["muted"] else self._own_vol * c["master_volume"] / 100)

    def toggle(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _state(self, s):
        playing = s == QMediaPlayer.PlaybackState.PlayingState
        self.b_play.setText("❚❚" if playing else "▶")
        self.art.playing = playing

    def _status(self, s):
        if s == QMediaPlayer.MediaStatus.EndOfMedia:
            if len(self.playlist) > 1:
                self.step(1)

    def _error(self, err, msg):
        self.err.setText(f"Can't play this file: {msg or 'unsupported format'}")
        self.err.show()

    def _pos(self, ms):
        if not self._seeking:
            self.slider.setValue(ms)
            self.t_cur.setText(fmt_time(ms))

    def _dur(self, ms):
        self.slider.setRange(0, ms)
        self.t_end.setText(fmt_time(ms))

    def _seek_done(self):
        self._seeking = False
        self.player.setPosition(self.slider.value())

    def fullscreen(self):
        w = self.window()
        if hasattr(w, "set_fullscreen"):
            w.set_fullscreen(not w.is_full)

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Space:
            self.toggle()
        elif k == Qt.Key.Key_Right:
            self.player.setPosition(self.player.position() + 5000)
        elif k == Qt.Key.Key_Left:
            self.player.setPosition(max(0, self.player.position() - 5000))
        elif k == Qt.Key.Key_Escape:
            w = self.window()
            if hasattr(w, "is_full") and w.is_full:
                w.set_fullscreen(False)
        else:
            super().keyPressEvent(e)

    def on_window_close(self):
        self.player.stop()
        self.player.setSource(QUrl())


def create(ctx, path=None, **kw):
    return PlayerApp(ctx, path)
