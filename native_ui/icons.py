"""One outline icon set, drawn with QPainter (no image files, no SVG module, crisp at any size)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def _pen(color: QColor, w: float) -> QPen:
    return QPen(color, w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


def _draw(name: str, p: QPainter, s: float, color: QColor) -> None:
    """Draw icon `name` in a square of side `s` with the painter's origin at its top-left."""
    u = s / 24.0
    p.setPen(_pen(color, 1.7 * u))
    p.setBrush(Qt.NoBrush)
    r = lambda x, y, w, h: QRectF(x * u, y * u, w * u, h * u)  # noqa: E731
    pt = lambda x, y: QPointF(x * u, y * u)  # noqa: E731
    if name == "dashboard":
        for x, y in ((3.5, 3.5), (13.5, 3.5), (3.5, 13.5), (13.5, 13.5)):
            p.drawRoundedRect(r(x, y, 7, 7), 1.6 * u, 1.6 * u)
    elif name == "requests":  # inbox tray
        path = QPainterPath(pt(3.5, 13))
        path.lineTo(pt(6.5, 4.5)); path.lineTo(pt(17.5, 4.5)); path.lineTo(pt(20.5, 13))
        path.lineTo(pt(20.5, 19.5)); path.lineTo(pt(3.5, 19.5)); path.closeSubpath()
        p.drawPath(path)
        p.drawPolyline([pt(3.5, 13), pt(9, 13), pt(10, 15.5), pt(14, 15.5), pt(15, 13), pt(20.5, 13)])
    elif name == "calendar":
        p.drawRoundedRect(r(3.5, 5, 17, 15.5), 2.2 * u, 2.2 * u)
        p.drawLine(pt(3.5, 10), pt(20.5, 10))
        p.drawLine(pt(8, 3), pt(8, 7)); p.drawLine(pt(16, 3), pt(16, 7))
    elif name == "check":
        p.drawRoundedRect(r(3.5, 3.5, 17, 17), 3 * u, 3 * u)
        p.drawPolyline([pt(8, 12.2), pt(11, 15.2), pt(16.2, 9)])
    elif name == "people":
        p.drawEllipse(pt(9, 8), 3.4 * u, 3.4 * u)
        path = QPainterPath(pt(2.8, 20)); path.cubicTo(pt(3.4, 14.5), pt(14.6, 14.5), pt(15.2, 20)); p.drawPath(path)
        p.drawEllipse(pt(17, 9), 2.6 * u, 2.6 * u)
        path = QPainterPath(pt(17.5, 14.2)); path.cubicTo(pt(20, 14.4), pt(21.2, 16.6), pt(21.4, 19.2)); p.drawPath(path)
    elif name == "report":
        p.drawRoundedRect(r(5, 3, 14, 18), 2 * u, 2 * u)
        p.drawLine(pt(8.5, 9), pt(15.5, 9)); p.drawLine(pt(8.5, 13), pt(15.5, 13)); p.drawLine(pt(8.5, 17), pt(12.5, 17))
    elif name == "gear":
        p.drawEllipse(pt(12, 12), 3.2 * u, 3.2 * u)
        p.drawEllipse(pt(12, 12), 7.2 * u, 7.2 * u)
        import math
        for k in range(8):
            a = math.radians(k * 45)
            p.drawLine(pt(12 + 7.2 * math.cos(a), 12 + 7.2 * math.sin(a)), pt(12 + 9.4 * math.cos(a), 12 + 9.4 * math.sin(a)))
    elif name == "search":
        p.drawEllipse(pt(10.5, 10.5), 6.2 * u, 6.2 * u)
        p.drawLine(pt(15.2, 15.2), pt(20.5, 20.5))
    elif name == "globe":
        p.drawEllipse(pt(12, 12), 8.5 * u, 8.5 * u)
        p.drawEllipse(pt(12, 12), 3.8 * u, 8.5 * u)
        p.drawLine(pt(3.5, 12), pt(20.5, 12))
    elif name == "bell":
        path = QPainterPath(pt(5.5, 17)); path.lineTo(pt(18.5, 17)); path.cubicTo(pt(16.8, 15.5), pt(17, 13), pt(17, 11))
        path.cubicTo(pt(17, 7.5), pt(14.8, 5.5), pt(12, 5.5)); path.cubicTo(pt(9.2, 5.5), pt(7, 7.5), pt(7, 11))
        path.cubicTo(pt(7, 13), pt(7.2, 15.5), pt(5.5, 17)); p.drawPath(path)
        p.drawLine(pt(10.3, 20), pt(13.7, 20))
    elif name == "coin":
        p.drawEllipse(pt(12, 12), 8.5 * u, 8.5 * u)
        p.drawPolyline([pt(14.8, 9), pt(11, 9), pt(9.6, 10.4), pt(11, 12), pt(13, 12), pt(14.4, 13.6), pt(13, 15), pt(9.2, 15)])
        p.drawLine(pt(12, 7), pt(12, 9)); p.drawLine(pt(12, 15), pt(12, 17))
    elif name == "clock":
        p.drawEllipse(pt(12, 12), 8.5 * u, 8.5 * u)
        p.drawPolyline([pt(12, 7), pt(12, 12), pt(15.5, 14)])
    elif name == "alert":
        path = QPainterPath(pt(12, 4)); path.lineTo(pt(21, 19.5)); path.lineTo(pt(3, 19.5)); path.closeSubpath(); p.drawPath(path)
        p.drawLine(pt(12, 10), pt(12, 14.5)); p.drawPoint(pt(12, 17))
    elif name == "cancel":
        p.drawEllipse(pt(12, 12), 8.5 * u, 8.5 * u)
        p.drawLine(pt(8.8, 8.8), pt(15.2, 15.2)); p.drawLine(pt(15.2, 8.8), pt(8.8, 15.2))
    elif name == "lock":
        p.drawRoundedRect(r(5, 11, 14, 9), 2, 2)
        p.drawArc(r(8, 4, 8, 8), 0, 180 * 16)
        p.drawLine(pt(8, 8), pt(8, 11))
        p.drawLine(pt(16, 8), pt(16, 11))
        p.drawPoint(pt(12, 15))
    elif name in ("back", "forward"):          # an arrow; "forward" is the mirror image (Back in Arabic)
        a, b = (19, 5) if name == "back" else (5, 19)
        p.drawLine(pt(a, 12), pt(b, 12))
        p.drawLine(pt(b, 12), pt((b + 6) if name == "back" else (b - 6), 6))
        p.drawLine(pt(b, 12), pt((b + 6) if name == "back" else (b - 6), 18))
    elif name == "menu":
        for y in (7, 12, 17):
            p.drawLine(pt(4.5, y), pt(19.5, y))
    elif name == "chart":
        p.drawLine(pt(4, 20), pt(20, 20))
        for x, h in ((6, 6), (11, 10), (16, 14)):
            p.drawRoundedRect(r(x - 1.5, 20 - h, 3, h), 0.8 * u, 0.8 * u)
    elif name == "user":
        p.drawEllipse(pt(12, 8.5), 3.8 * u, 3.8 * u)
        path = QPainterPath(pt(4.5, 20)); path.cubicTo(pt(5.2, 13.5), pt(18.8, 13.5), pt(19.5, 20)); p.drawPath(path)
    else:  # unknown names draw a plain circle so a typo is visible, never a crash
        p.drawEllipse(pt(12, 12), 7 * u, 7 * u)


NAMES = ("back", "forward", "lock", "menu", "cancel", "dashboard", "requests", "calendar", "check", "people", "report", "gear", "search", "globe", "bell",
         "coin", "clock", "alert", "chart", "user")


def pixmap(name: str, size: int = 20, color: str = "#D6E6F2", dpr: float = 2.0) -> QPixmap:
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    _draw(name, p, size, QColor(color))
    p.end()
    return pm


def icon(name: str, size: int = 20, color: str = "#D6E6F2") -> QIcon:
    return QIcon(pixmap(name, size, color))
