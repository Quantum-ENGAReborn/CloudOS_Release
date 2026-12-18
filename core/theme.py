"""CloudOS design tokens, fonts, global stylesheet and logo helpers."""
import re
from pathlib import Path
from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPixmap

OS_NAME = "CloudOS"
OS_VERSION = "1.4"          # the LATEST version of this build. Bump it when you ship an update.
UPDATE_DELAY_TIME = 18       # seconds the update screen takes to install an update

# ---- online updates (core/github_update.py) -------------------------------------------------------------------------
# CloudOS reads OS_VERSION from core/theme.py in this GitHub repository. When it is newer than the OS_VERSION above, the
# .py files of UPDATE_FOLDERS are downloaded, checked, and swapped in (the old ones are backed up to userdata/backups/).
GITHUB_REPO = "Quantum-ENGAReborn/CloudOS_Release"   # <- "owner/repository" that holds your CloudOS source
GITHUB_BRANCH = "main"
UPDATE_FOLDERS = ("core",)                     # folders (relative to main.py) whose .py files get replaced


def latest_version(timeout=6.0):
    """The newest OS_VERSION published on GitHub (read from core/theme.py in the repo), or None when offline or
    GITHUB_REPO is not set up."""
    from . import github_update
    return github_update.remote_version(timeout)
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
USERDATA = ROOT / "userdata"

NAVY = "#012652"          # sampled from the logo
INK = "#0B1B33"
MUTED = "#6B7A90"
LINE = "#E3E8F0"
SURFACE = "#FFFFFF"
SURFACE_2 = "#F4F7FB"
DEFAULT_ACCENT = "#2F6BFF"

ACCENTS = {
    "Blue": "#2F6BFF",
    "Cyan": "#10B5D8",
    "Violet": "#7B5CFF",
    "Pink": "#F0508C",
    "Orange": "#F28A2E",
    "Green": "#22B07D",
}

FONT_FAMILIES = ["Inter", "SF Pro Display", "Segoe UI", "Helvetica Neue", "Noto Sans", "DejaVu Sans"]


def font(size=10, weight=QFont.Weight.Normal) -> QFont:
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPointSizeF(size)
    f.setWeight(weight)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


_LOGO_CACHE = {}


def _cropped_logo() -> QPixmap:
    """logo.png has wide transparent margins; crop to the visible glyph so sizes are honest."""
    if "src" not in _LOGO_CACHE:
        from PIL import Image
        from PyQt6.QtGui import QImage
        im = Image.open(ASSETS / "logo.png").convert("RGBA")
        box = im.getchannel("A").getbbox() or (0, 0, im.width, im.height)
        pad = 2
        box = (max(0, box[0] - pad), max(0, box[1] - pad), min(im.width, box[2] + pad), min(im.height, box[3] + pad))
        im = im.crop(box)
        qi = QImage(im.tobytes("raw", "RGBA"), im.width, im.height, QImage.Format.Format_RGBA8888).copy()
        _LOGO_CACHE["src"] = QPixmap.fromImage(qi)
    return _LOGO_CACHE["src"]


def logo_pixmap(size: int, color: str | None = None) -> QPixmap:
    """The CloudOS logo (cropped to its glyph), optionally re-tinted (e.g. white for dark bars)."""
    dpr = 2
    src = _cropped_logo()
    pm = src.scaled(size * dpr, size * dpr, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    pm.setDevicePixelRatio(dpr)
    if color:
        p = QPainter(pm)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.fillRect(pm.rect(), QColor(color))
        p.end()
    return pm



# ----------------------------------------------------------------------------------------------- light / dark
# token: (light, dark). `pal` always answers for the current mode (see apply_mode()).
_TOKENS = {
    "surface": ("#FFFFFF", "#1A2233"), "surface2": ("#F4F7FB", "#212B3F"), "canvas": ("#E9EEF6", "#121826"),
    "ink": ("#0B1B33", "#E8EEF8"), "muted": ("#6B7A90", "#93A1B8"), "line": ("#E3E8F0", "#2C3852"),
    "navy": ("#012652", "#012652"), "title": ("#012652", "#CFE0FF"),
    "hover": ("#E9EFF8", "#2A364E"), "pressed": ("#DDE6F3", "#33425F"), "soft": ("#E6EEFF", "#2A3A5C"),
    "dis_text": ("#A4B0C2", "#5E6C85"), "dis_bg": ("#F4F6FA", "#1E273A"),
    "handle": ("#C9D3E2", "#3A4866"), "handle_h": ("#AFBCD1", "#4A5A7C"), "groove": ("#DCE4F0", "#2B364D"),
    "switch_off": ("#CBD5E4", "#3A4866"), "danger_bg": ("#FFECEF", "#3A1F28"), "danger_line": ("#FFD3DA", "#5A2A36"),
    "danger_text": ("#D6204A", "#FF6B88"), "rim": ("#0C1E46", "#000000"), "faint": ("#A3AFC3", "#5E6C85"),
}
DARK = False


class _Pal:
    """pal.ink, pal.surface ... -> the colour (hex string) for the current mode."""

    def __getattr__(self, name):
        try:
            return _TOKENS[name][1 if DARK else 0]
        except KeyError:
            raise AttributeError(name)


pal = _Pal()

# light -> dark replacements for colours written inside inline widget stylesheets (applied per property type)
_TEXT = {"#0b1b33": "#E8EEF8", "#012652": "#CFE0FF", "#6b7a90": "#93A1B8", "#5d6b84": "#A5B3CA", "#4b5b78": "#B4C1D6",
         "#3b4a66": "#C3CEE0", "#a4b0c2": "#5E6C85", "#a3afc3": "#5E6C85", "#d6204a": "#FF6B88", "#0e1420": "#E8EEF8"}
_BG = {"#ffffff": "#1A2233", "white": "#1A2233", "#f4f7fb": "#212B3F", "#f4f6fa": "#1E273A", "#f1f4fa": "#232D42",
       "#f1f4f9": "#232D42", "#f0f4fa": "#232D42", "#eef2f8": "#232D42", "#fbfcfe": "#232D42", "#e9eff8": "#2A364E",
       "#eaf0fb": "#2A364E", "#e6edf8": "#2A364E", "#eef3ff": "#2A364E", "#eaf1ff": "#2A364E", "#e6eeff": "#2A3A5C",
       "#ddE6f3": "#33425F", "#dde6f3": "#33425F", "#dce6f7": "#33425F", "#dde5f2": "#33425F", "#d8e1f0": "#33425F",
       "#dce4f0": "#2B364D", "#e9eef6": "#121826", "#e3eaf5": "#2B364D", "#e3e8f0": "#2C3852", "#cbd5e4": "#3A4866",
       "#c9d3e2": "#3A4866", "#ffecef": "#3A1F28", "#f6f0ff": "#2A2340", "#eaf1ff ": "#2A364E"}
_LINE = {"#e3e8f0": "#2C3852", "#d8e1f0": "#33425F", "#d3dbe8": "#33425F", "#dde5f2": "#33425F", "#e3eaf5": "#2B364D",
         "#ffd3da": "#5A2A36", "white": "#1A2233", "#c9d3e2": "#3A4866", "#ffffff": "#1A2233"}
_PROP = re.compile(r"([A-Za-z-]+)(\s*:\s*)([^;{}]+)")
_COL = re.compile(r"#[0-9A-Fa-f]{6}\b|\bwhite\b")


def convert_qss(qss: str) -> str:
    """Re-colour an inline (light) widget stylesheet for dark mode."""
    def one(m):
        prop, sep, val = m.group(1), m.group(2), m.group(3)
        pl = prop.lower()
        if pl == "color":
            table = _TEXT
        elif pl.startswith("background"):
            table = _BG
        elif "border" in pl or "outline" in pl:
            table = _LINE
        else:
            return m.group(0)
        return prop + sep + _COL.sub(lambda c: table.get(c.group(0).lower(), c.group(0)), val)
    return _PROP.sub(one, qss)


def resolve_mode(mode: str) -> bool:
    if mode == "dark":
        return True
    if mode == "system":
        try:
            from PyQt6.QtGui import QGuiApplication
            return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        except Exception:
            return False
    return False


def _palette():
    from PyQt6.QtGui import QPalette
    p = QPalette()
    role = QPalette.ColorRole
    for r, tok in ((role.Window, "surface"), (role.WindowText, "ink"), (role.Base, "surface"), (role.AlternateBase, "surface2"),
                   (role.Text, "ink"), (role.Button, "surface2"), (role.ButtonText, "ink"), (role.ToolTipBase, "navy"),
                   (role.ToolTipText, "surface")):
        p.setColor(r, QColor(getattr(pal, tok)))
    p.setColor(role.ToolTipText, QColor("white"))
    p.setColor(role.PlaceholderText, QColor(pal.muted))
    return p


def _sync_widget(w):
    ss = w.styleSheet()
    conv = w.property("_qss_conv")
    if DARK:
        if not ss or (conv is not None and ss == conv):
            return
        new = convert_qss(ss)
        if new != ss:
            w.setProperty("_qss_orig", ss)
            w.setProperty("_qss_conv", new)
            w.setStyleSheet(new)
    elif conv is not None and ss == conv:
        orig = w.property("_qss_orig")
        w.setProperty("_qss_conv", None)
        w.setProperty("_qss_orig", None)
        if orig is not None:
            w.setStyleSheet(orig)


_FILTER = None


def apply_mode(app, accent: str, mode: str):
    """Switch the whole UI between light and dark (live): palette, global stylesheet and every inline stylesheet."""
    global DARK, _FILTER
    from PyQt6.QtCore import QObject, QEvent
    from PyQt6.QtWidgets import QWidget
    DARK = resolve_mode(mode)
    if _FILTER is None:
        class F(QObject):
            def eventFilter(s, obj, ev):
                if ev.type() in (QEvent.Type.StyleChange, QEvent.Type.Polish) and isinstance(obj, QWidget):
                    _sync_widget(obj)
                return False
        _FILTER = F()
        app.installEventFilter(_FILTER)
    app.setPalette(_palette())
    app.setStyleSheet(stylesheet(accent))
    for w in app.allWidgets():
        _sync_widget(w)
        w.update()


def stylesheet(accent: str = DEFAULT_ACCENT) -> str:
    t = pal
    a = QColor(accent)
    a_hover = a.darker(112).name()
    a_soft = QColor(a.red(), a.green(), a.blue(), 28).name(QColor.NameFormat.HexArgb)
    return f"""
* {{ outline: 0; }}
QWidget {{ color: {t.ink}; }}
QLabel {{ background: transparent; }}
QToolTip {{ background: {t.navy}; color: white; border: none; padding: 6px 10px; border-radius: 8px; }}

QPushButton {{
    background: {t.surface2}; border: 1px solid {t.line}; border-radius: 12px;
    padding: 8px 18px; font-weight: 600; color: {t.ink};
}}
QPushButton:hover {{ background: {t.hover}; }}
QPushButton:pressed {{ background: {t.pressed}; }}
QPushButton:disabled {{ color: {t.dis_text}; background: {t.dis_bg}; }}
QPushButton[primary="true"] {{ background: {accent}; border: 1px solid {accent}; color: white; }}
QPushButton[primary="true"]:hover {{ background: {a_hover}; }}
QPushButton[primary="true"]:disabled {{ background: #B9C6E4; border-color: #B9C6E4; color: white; }}
QPushButton[flat="true"] {{ background: transparent; border: none; padding: 6px 10px; }}
QPushButton[flat="true"]:hover {{ background: {t.surface2}; }}
QPushButton[compact="true"] {{ padding: 0; }}
QPushButton[danger="true"] {{ background: {t.danger_bg}; border-color: {t.danger_line}; color: {t.danger_text}; }}

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox {{
    background: {t.surface}; border: 1px solid {t.line}; border-radius: 12px; padding: 8px 12px;
    selection-background-color: {accent}; selection-color: white;
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{ border: 1.5px solid {accent}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{ background: {t.surface}; border: 1px solid {t.line}; border-radius: 10px; padding: 4px; selection-background-color: {a_soft}; selection-color: {t.ink}; }}

QListWidget {{ background: transparent; border: none; }}
QListWidget::item {{ padding: 9px 12px; border-radius: 10px; margin: 1px 0; }}
QListWidget::item:hover {{ background: {t.surface2}; }}
QListWidget::item:selected {{ background: {a_soft}; color: {t.ink}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t.handle}; border-radius: 3px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: {t.handle_h}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t.handle}; border-radius: 3px; min-width: 36px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}

QSlider::groove:horizontal {{ height: 6px; background: {t.groove}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {t.surface}; border: 2px solid {accent}; width: 14px; height: 14px; margin: -6px 0; border-radius: 9px; }}

QProgressBar {{ background: {t.groove}; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 4px; }}

QCheckBox {{ spacing: 10px; }}
QCheckBox::indicator {{ width: 38px; height: 22px; border-radius: 11px; background: {t.switch_off}; }}
QCheckBox::indicator:checked {{ background: {accent}; }}

QMenu {{ background: {t.surface}; border: 1px solid {t.line}; border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 8px 22px 8px 14px; border-radius: 8px; }}
QMenu::item:selected {{ background: {a_soft}; color: {t.ink}; }}
QMenu::separator {{ height: 1px; background: {t.line}; margin: 6px 8px; }}

QTabBar {{ background: transparent; }}
QSplitter::handle {{ background: {t.line}; width: 1px; }}
"""


def install_fonts():
    for p in ASSETS.glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(p))
