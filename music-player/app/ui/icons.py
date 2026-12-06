"""用 QPainter 现画的矢量图标，避免依赖任何图标资源文件。"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
)

_SS = 4  # 超采样倍数，保证高分屏清晰
_CACHE: dict[tuple, QIcon] = {}

DEFAULT_COLOR = "#E9EAEE"


def _canvas(size: int):
    pm = QPixmap(size * _SS, size * _SS)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(_SS, _SS)
    return pm, p


def _finish(p: QPainter, pm: QPixmap) -> QIcon:
    p.end()
    pm.setDevicePixelRatio(_SS)
    return QIcon(pm)


def _fill(p: QPainter, color: str) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))


def _stroke(p: QPainter, color: str, width: float = 1.6) -> None:
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)


def _play(p, s, c):
    _fill(p, c)
    p.drawPolygon(QPolygonF([
        QPointF(s * 0.34, s * 0.24), QPointF(s * 0.76, s * 0.50), QPointF(s * 0.34, s * 0.76),
    ]))


def _pause(p, s, c):
    _fill(p, c)
    p.drawRoundedRect(QRectF(s * 0.30, s * 0.25, s * 0.13, s * 0.50), s * 0.05, s * 0.05)
    p.drawRoundedRect(QRectF(s * 0.57, s * 0.25, s * 0.13, s * 0.50), s * 0.05, s * 0.05)


def _prev(p, s, c):
    _fill(p, c)
    p.drawRoundedRect(QRectF(s * 0.24, s * 0.27, s * 0.09, s * 0.46), s * 0.03, s * 0.03)
    p.drawPolygon(QPolygonF([
        QPointF(s * 0.76, s * 0.26), QPointF(s * 0.76, s * 0.74), QPointF(s * 0.35, s * 0.50),
    ]))


def _next(p, s, c):
    _fill(p, c)
    p.drawRoundedRect(QRectF(s * 0.67, s * 0.27, s * 0.09, s * 0.46), s * 0.03, s * 0.03)
    p.drawPolygon(QPolygonF([
        QPointF(s * 0.24, s * 0.26), QPointF(s * 0.24, s * 0.74), QPointF(s * 0.65, s * 0.50),
    ]))


def _speaker(p, s, c):
    _fill(p, c)
    path = QPainterPath()
    path.moveTo(s * 0.16, s * 0.40)
    path.lineTo(s * 0.30, s * 0.40)
    path.lineTo(s * 0.44, s * 0.26)
    path.lineTo(s * 0.44, s * 0.74)
    path.lineTo(s * 0.30, s * 0.60)
    path.lineTo(s * 0.16, s * 0.60)
    path.closeSubpath()
    p.drawPath(path)


def _volume(p, s, c):
    _speaker(p, s, c)
    _stroke(p, c, max(1.0, s * 0.07))
    p.drawArc(QRectF(s * 0.42, s * 0.32, s * 0.26, s * 0.36), -60 * 16, 120 * 16)


def _mute(p, s, c):
    _speaker(p, s, c)
    _stroke(p, c, max(1.0, s * 0.07))
    p.drawLine(QPointF(s * 0.60, s * 0.38), QPointF(s * 0.80, s * 0.62))
    p.drawLine(QPointF(s * 0.80, s * 0.38), QPointF(s * 0.60, s * 0.62))


def _loop(p, s, c):
    _stroke(p, c, max(1.2, s * 0.08))
    path = QPainterPath()
    path.addRoundedRect(QRectF(s * 0.20, s * 0.30, s * 0.60, s * 0.40), s * 0.18, s * 0.18)
    p.drawPath(path)
    _fill(p, c)
    p.drawPolygon(QPolygonF([
        QPointF(s * 0.64, s * 0.22), QPointF(s * 0.64, s * 0.38), QPointF(s * 0.80, s * 0.30),
    ]))


def _loop_single(p, s, c):
    _loop(p, s, c)
    _stroke(p, c, max(1.0, s * 0.07))
    font = QFont("Arial")
    font.setPixelSize(int(s * 0.34))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor(c))
    p.drawText(QRectF(s * 0.34, s * 0.30, s * 0.32, s * 0.40),
               int(Qt.AlignmentFlag.AlignCenter), "1")


def _shuffle(p, s, c):
    _stroke(p, c, max(1.2, s * 0.08))
    p.drawLine(QPointF(s * 0.22, s * 0.34), QPointF(s * 0.40, s * 0.34))
    p.drawLine(QPointF(s * 0.40, s * 0.34), QPointF(s * 0.62, s * 0.66))
    p.drawLine(QPointF(s * 0.62, s * 0.66), QPointF(s * 0.76, s * 0.66))
    p.drawLine(QPointF(s * 0.22, s * 0.66), QPointF(s * 0.40, s * 0.66))
    p.drawLine(QPointF(s * 0.40, s * 0.66), QPointF(s * 0.62, s * 0.34))
    p.drawLine(QPointF(s * 0.62, s * 0.34), QPointF(s * 0.76, s * 0.34))
    _fill(p, c)
    p.drawPolygon(QPolygonF([
        QPointF(s * 0.70, s * 0.25), QPointF(s * 0.70, s * 0.43), QPointF(s * 0.86, s * 0.34),
    ]))
    p.drawPolygon(QPolygonF([
        QPointF(s * 0.70, s * 0.57), QPointF(s * 0.70, s * 0.75), QPointF(s * 0.86, s * 0.66),
    ]))


def _download(p, s, c):
    _stroke(p, c, max(1.2, s * 0.08))
    p.drawLine(QPointF(s * 0.50, s * 0.20), QPointF(s * 0.50, s * 0.56))
    _fill(p, c)
    p.drawPolygon(QPolygonF([
        QPointF(s * 0.34, s * 0.50), QPointF(s * 0.66, s * 0.50), QPointF(s * 0.50, s * 0.70),
    ]))
    _stroke(p, c, max(1.2, s * 0.08))
    path = QPainterPath()
    path.moveTo(s * 0.22, s * 0.64)
    path.lineTo(s * 0.22, s * 0.80)
    path.lineTo(s * 0.78, s * 0.80)
    path.lineTo(s * 0.78, s * 0.64)
    p.drawPath(path)


def _heart(p, s, c):
    _fill(p, c)
    path = QPainterPath()
    path.moveTo(s * 0.50, s * 0.80)
    path.cubicTo(s * 0.12, s * 0.56, s * 0.14, s * 0.22, s * 0.36, s * 0.24)
    path.cubicTo(s * 0.44, s * 0.25, s * 0.50, s * 0.34, s * 0.50, s * 0.38)
    path.cubicTo(s * 0.50, s * 0.34, s * 0.56, s * 0.25, s * 0.64, s * 0.24)
    path.cubicTo(s * 0.86, s * 0.22, s * 0.88, s * 0.56, s * 0.50, s * 0.80)
    p.drawPath(path)


def _lyric(p, s, c):
    _stroke(p, c, max(1.2, s * 0.08))
    p.drawLine(QPointF(s * 0.22, s * 0.32), QPointF(s * 0.78, s * 0.32))
    p.drawLine(QPointF(s * 0.22, s * 0.50), QPointF(s * 0.62, s * 0.50))
    p.drawLine(QPointF(s * 0.22, s * 0.68), QPointF(s * 0.72, s * 0.68))


def _list(p, s, c):
    _stroke(p, c, max(1.2, s * 0.08))
    for y in (0.30, 0.50, 0.70):
        p.drawLine(QPointF(s * 0.36, s * y), QPointF(s * 0.80, s * y))
    _fill(p, c)
    for y in (0.30, 0.50, 0.70):
        p.drawEllipse(QPointF(s * 0.24, s * y), s * 0.05, s * 0.05)


def _folder(p, s, c):
    _stroke(p, c, max(1.2, s * 0.08))
    path = QPainterPath()
    path.moveTo(s * 0.16, s * 0.76)
    path.lineTo(s * 0.16, s * 0.28)
    path.lineTo(s * 0.42, s * 0.28)
    path.lineTo(s * 0.50, s * 0.38)
    path.lineTo(s * 0.84, s * 0.38)
    path.lineTo(s * 0.84, s * 0.76)
    path.closeSubpath()
    p.drawPath(path)


def _search(p, s, c):
    _stroke(p, c, max(1.2, s * 0.08))
    p.drawEllipse(QRectF(s * 0.20, s * 0.20, s * 0.44, s * 0.44))
    p.drawLine(QPointF(s * 0.62, s * 0.62), QPointF(s * 0.82, s * 0.82))


def _settings(p, s, c):
    _stroke(p, c, max(1.2, s * 0.08))
    for y, x in ((0.30, 0.64), (0.50, 0.38), (0.70, 0.58)):
        p.drawLine(QPointF(s * 0.18, s * y), QPointF(s * 0.82, s * y))
        _fill(p, c)
        p.drawEllipse(QPointF(s * x, s * y), s * 0.075, s * 0.075)
        _stroke(p, c, max(1.2, s * 0.08))


def _note(p, s, c):
    _fill(p, c)
    p.drawEllipse(QRectF(s * 0.26, s * 0.60, s * 0.26, s * 0.20))
    path = QPainterPath()
    path.moveTo(s * 0.52, s * 0.68)
    path.lineTo(s * 0.52, s * 0.22)
    path.lineTo(s * 0.74, s * 0.30)
    path.lineTo(s * 0.74, s * 0.44)
    path.lineTo(s * 0.56, s * 0.38)
    path.lineTo(s * 0.56, s * 0.68)
    path.closeSubpath()
    p.drawPath(path)


def _plus(p, s, c):
    _stroke(p, c, max(1.4, s * 0.09))
    p.drawLine(QPointF(s * 0.5, s * 0.24), QPointF(s * 0.5, s * 0.76))
    p.drawLine(QPointF(s * 0.24, s * 0.5), QPointF(s * 0.76, s * 0.5))


def _refresh(p, s, c):
    _stroke(p, c, max(1.2, s * 0.08))
    p.drawArc(QRectF(s * 0.22, s * 0.22, s * 0.56, s * 0.56), 40 * 16, 280 * 16)
    _fill(p, c)
    p.drawPolygon(QPolygonF([
        QPointF(s * 0.62, s * 0.16), QPointF(s * 0.84, s * 0.26), QPointF(s * 0.64, s * 0.38),
    ]))


_DRAWERS = {
    "play": _play, "pause": _pause, "prev": _prev, "next": _next,
    "volume": _volume, "mute": _mute, "loop": _loop, "loop_single": _loop_single,
    "shuffle": _shuffle, "download": _download, "heart": _heart, "lyric": _lyric,
    "list": _list, "folder": _folder, "search": _search, "settings": _settings,
    "note": _note, "plus": _plus, "refresh": _refresh,
}


def icon(name: str, color: str = DEFAULT_COLOR, size: int = 18) -> QIcon:
    key = (name, color, size)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    drawer = _DRAWERS.get(name)
    if drawer is None:
        return QIcon()
    pm, p = _canvas(size)
    drawer(p, size, color)
    result = _finish(p, pm)
    _CACHE[key] = result
    return result


def placeholder_cover(size: int = 200, accent: str = "#EC4141", bg: str = "#262932") -> QPixmap:
    """没有封面时的占位图。"""
    pm = QPixmap(size * _SS, size * _SS)
    pm.fill(QColor(bg))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(_SS, _SS)
    p.translate(size * 0.30, size * 0.30)
    p.scale(0.40, 0.40)
    _note(p, size, accent)
    p.end()
    pm.setDevicePixelRatio(_SS)
    return pm
