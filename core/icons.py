"""Vector icons drawn with QPainter, so CloudOS ships no icon files."""
import math
from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import (QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QBrush, QPolygonF, QFont)

# app tile palettes (top, bottom)
TILES = {
    "files":    ("#4FA3FF", "#2F6BFF"),
    "browser":  ("#35D0E6", "#1A8FE3"),
    "messages": ("#52D68A", "#1FA463"),
    "settings": ("#9AA7BD", "#5D6B84"),
    "player":   ("#FF7A9C", "#E5326A"),
    "pdf":      ("#FF8A6B", "#E0463A"),
    "opa":      ("#9D7BFF", "#5B3FE0"),
    "editor":   ("#FFC857", "#F2A01C"),
    "folder":   ("#5DB0FF", "#2F6BFF"),
    "audio":    ("#FF7A9C", "#E5326A"),
    "video":    ("#B07BFF", "#6A3FE0"),
    "image":    ("#3DD6B5", "#16A38A"),
    "text":     ("#B3BED2", "#7D8AA3"),
}


def _glyph(p: QPainter, kind: str, r: QRectF):
    """Draw a white glyph inside rect r."""
    w = QColor("white")
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(w)
    cx, cy, s = r.center().x(), r.center().y(), min(r.width(), r.height())
    u = s / 10.0

    if kind in ("files", "folder"):
        path = QPainterPath()
        x, y, ww, hh = cx - 4 * u, cy - 3 * u, 8 * u, 6.2 * u
        path.moveTo(x, y + 1 * u)
        path.quadTo(x, y, x + 1 * u, y)
        path.lineTo(x + 3 * u, y)
        path.lineTo(x + 4 * u, y + 1.2 * u)
        path.lineTo(x + ww - 1 * u, y + 1.2 * u)
        path.quadTo(x + ww, y + 1.2 * u, x + ww, y + 2.2 * u)
        path.lineTo(x + ww, y + hh - 1 * u)
        path.quadTo(x + ww, y + hh, x + ww - 1 * u, y + hh)
        path.lineTo(x + 1 * u, y + hh)
        path.quadTo(x, y + hh, x, y + hh - 1 * u)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "browser":
        pen = QPen(w, 0.8 * u)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        rr = 4.2 * u
        p.drawEllipse(QPointF(cx, cy), rr, rr)
        p.drawEllipse(QPointF(cx, cy), rr * 0.45, rr)
        p.drawLine(QPointF(cx - rr, cy), QPointF(cx + rr, cy))
        p.drawArc(QRectF(cx - rr, cy - rr * 0.55, 2 * rr, rr * 1.1), 0, 180 * 16)
        p.drawArc(QRectF(cx - rr, cy - rr * 0.55, 2 * rr, rr * 1.1), 180 * 16, 180 * 16)
    elif kind == "messages":
        path = QPainterPath()
        path.addRoundedRect(QRectF(cx - 4.2 * u, cy - 3.4 * u, 8.4 * u, 6 * u), 2 * u, 2 * u)
        tail = QPolygonF([QPointF(cx - 2.2 * u, cy + 2.4 * u), QPointF(cx - 3.6 * u, cy + 4.4 * u), QPointF(cx - 0.4 * u, cy + 2.6 * u)])
        path.addPolygon(tail)
        p.drawPath(path)
    elif kind == "settings":
        path = QPainterPath()
        teeth, ro, ri = 8, 4.4 * u, 3.5 * u
        for i in range(teeth * 2):
            a0 = math.pi * 2 * i / (teeth * 2)
            rad = ro if i % 2 == 0 else ri
            pt = QPointF(cx + math.cos(a0) * rad, cy + math.sin(a0) * rad)
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        path.closeSubpath()
        path.addEllipse(QPointF(cx, cy), 1.7 * u, 1.7 * u)
        p.drawPath(path)
    elif kind in ("player", "video"):
        poly = QPolygonF([QPointF(cx - 2.2 * u, cy - 3.2 * u), QPointF(cx - 2.2 * u, cy + 3.2 * u), QPointF(cx + 3.4 * u, cy)])
        p.drawPolygon(poly)
    elif kind == "audio":
        p.drawEllipse(QPointF(cx - 1.6 * u, cy + 2.4 * u), 1.9 * u, 1.5 * u)
        p.drawRect(QRectF(cx - 0.1 * u, cy - 3.6 * u, 0.9 * u, 6 * u))
        p.drawPolygon(QPolygonF([QPointF(cx + 0.8 * u, cy - 3.6 * u), QPointF(cx + 3.2 * u, cy - 2.2 * u), QPointF(cx + 0.8 * u, cy - 1.4 * u)]))
    elif kind in ("pdf", "text", "editor"):
        path = QPainterPath()
        x, y, ww, hh = cx - 3 * u, cy - 4 * u, 6 * u, 8 * u
        path.moveTo(x, y)
        path.lineTo(x + ww - 1.8 * u, y)
        path.lineTo(x + ww, y + 1.8 * u)
        path.lineTo(x + ww, y + hh)
        path.lineTo(x, y + hh)
        path.closeSubpath()
        p.drawPath(path)
        p.setPen(QPen(QColor(0, 0, 0, 70), 0.7 * u, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for i in range(3):
            p.drawLine(QPointF(x + 1.2 * u, y + (3.2 + i * 1.5) * u), QPointF(x + ww - 1.2 * u, y + (3.2 + i * 1.5) * u))
    elif kind == "opa":
        p.setPen(QPen(w))
        f = QFont()
        f.setBold(True)
        f.setPixelSize(max(6, int(4.6 * u)))
        p.setFont(f)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, "</>")
    elif kind == "image":
        p.drawEllipse(QPointF(cx + 1.6 * u, cy - 1.6 * u), 1 * u, 1 * u)
        path = QPainterPath()
        path.moveTo(cx - 4 * u, cy + 3.4 * u)
        path.lineTo(cx - 1.2 * u, cy - 0.6 * u)
        path.lineTo(cx + 0.8 * u, cy + 1.6 * u)
        path.lineTo(cx + 2 * u, cy + 0.4 * u)
        path.lineTo(cx + 4 * u, cy + 3.4 * u)
        path.closeSubpath()
        p.drawPath(path)


def draw_tile(p: QPainter, kind: str, rect: QRectF, radius_ratio: float = 0.26):
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    top, bot = TILES.get(kind, TILES["text"])
    g = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    g.setColorAt(0, QColor(top))
    g.setColorAt(1, QColor(bot))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    rad = rect.width() * radius_ratio
    p.drawRoundedRect(rect, rad, rad)
    # soft top highlight
    hl = QLinearGradient(rect.topLeft(), rect.center())
    hl.setColorAt(0, QColor(255, 255, 255, 60))
    hl.setColorAt(1, QColor(255, 255, 255, 0))
    p.setBrush(hl)
    p.drawRoundedRect(rect, rad, rad)
    _glyph(p, kind, rect)
    p.restore()


def tile_pixmap(kind: str, size: int = 48) -> QPixmap:
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    draw_tile(p, kind, QRectF(0, 0, size, size))
    p.end()
    return pm


def file_kind(name: str, is_dir: bool) -> str:
    if is_dir:
        return "folder"
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    if ext in ("mp3", "wav", "ogg", "flac", "m4a", "aac"):
        return "audio"
    if ext in ("mp4", "mkv", "webm", "mov", "avi", "m4v"):
        return "video"
    if ext == "pdf":
        return "pdf"
    if ext == "opa":
        return "opa"
    if ext in ("png", "jpg", "jpeg", "gif", "bmp", "webp"):
        return "image"
    return "text"
