"""Знак Нигими: буква N, у которой диагональ стала молнией, внутри магического кольца.

Рисуется формулами, поэтому одинаково чёткий и в трее (16 точек), и на рабочем столе (256).
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
                           QRadialGradient)
from PySide6.QtQuick import QQuickImageProvider

CYAN, VIOLET = "#1fe0ff", "#8b5cff"


def _poly(points) -> QPainterPath:
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
    path.closeSubpath()
    return path


def _letter() -> QPainterPath:
    """N в квадрате 100 на 100: две стойки со срезанными углами и молния между ними."""
    left = _poly([(10, 14), (27, 4), (27, 96), (10, 86)])
    right = _poly([(73, 4), (90, 14), (90, 86), (73, 96)])
    bolt = _poly([(30, 6), (47, 6), (61, 40), (51, 43), (70, 94), (53, 94), (39, 60), (49, 57)])
    return left.united(right).united(bolt)


LETTER = _letter()


def _glow(painter: QPainter, path: QPainterPath, tone: QColor, unit: float, power: float) -> None:
    """Сияние из многих тонких слоёв: чем дальше от линии, тем слабее, без видимых ступенек."""
    reach, layers, before = 17.0, 34, 0.0
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for layer in range(layers):
        distance = reach * (1 - layer / layers)
        light = min(0.94, 0.62 * power * math.exp(-((distance / 6.2) ** 1.25)))
        depth = -math.log(1 - light)
        color = QColor(tone)
        color.setAlphaF(1 - math.exp(before - depth))
        before = depth
        painter.setPen(QPen(color, 2 * distance * unit, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(path)


def _mix(a: QColor, b: QColor, k: float) -> QColor:
    return QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * k, a.greenF() + (b.greenF() - a.greenF()) * k,
                           a.blueF() + (b.blueF() - a.blueF()) * k)


def full(side: int, a: str = CYAN, b: str = VIOLET, plate: bool = True) -> QImage:
    """Большой знак: тёмная плашка, кольцо с засечками, светящаяся буква."""
    image = QImage(side, side, QImage.Format.Format_RGBA64_Premultiplied)  # 16 бит на цвет: сияние без полос
    image.fill(Qt.GlobalColor.transparent)
    first, second = QColor(a), QColor(b)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(side / 256, side / 256)
    center = QPointF(128, 128)

    if plate:
        back = QRadialGradient(QPointF(128, 104), 170)
        back.setColorAt(0, _mix(QColor("#0b0e1a"), second, 0.20))
        back.setColorAt(0.62, QColor("#090b14"))
        back.setColorAt(1, QColor("#05060b"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(back)
        painter.drawRoundedRect(QRectF(6, 6, 244, 244), 58, 58)
        edge = QLinearGradient(20, 10, 236, 246)
        rim = QColor(first), QColor(second)
        for tone in rim:
            tone.setAlphaF(0.55)
        edge.setColorAt(0, rim[0])
        edge.setColorAt(1, rim[1])
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QBrush(edge), 2.5))
        painter.drawRoundedRect(QRectF(7.5, 7.5, 241, 241), 57, 57)

    sweep = QLinearGradient(40, 36, 216, 220)
    sweep.setColorAt(0, first)
    sweep.setColorAt(1, second)

    # кольцо из четырёх дуг и засечки, как на магическом круге в самой программе
    ring = QPainterPath()
    radius = 97.0
    box = QRectF(128 - radius, 128 - radius, radius * 2, radius * 2)
    for start in (12, 102, 192, 282):
        ring.arcMoveTo(box, start)
        ring.arcTo(box, start, 66)
    _glow(painter, ring, _mix(first, second, 0.4), 0.8, 0.8)
    painter.setPen(QPen(QBrush(sweep), 5.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawPath(ring)
    for step in range(4):
        angle = math.radians(step * 90)
        spot = QPointF(128 + math.cos(angle) * radius, 128 + math.sin(angle) * radius)
        painter.setPen(Qt.PenStyle.NoPen)
        halo = QRadialGradient(spot, 13)
        for place, light in ((0.0, 0.75), (0.4, 0.42), (0.7, 0.12), (1.0, 0.0)):
            tone = _mix(first, second, 0.3)
            tone.setAlphaF(light)
            halo.setColorAt(place, tone)
        painter.setBrush(halo)
        painter.drawEllipse(spot, 13, 13)
        painter.setBrush(QBrush(sweep))
        painter.drawEllipse(spot, 5, 5)

    painter.save()
    painter.translate(center.x() - 58, center.y() - 58)
    painter.scale(1.16, 1.16)
    _glow(painter, LETTER, _mix(first, second, 0.35), 0.9, 1.25)
    ink = QLinearGradient(8, 4, 92, 96)
    ink.setColorAt(0, _mix(first, QColor("#ffffff"), 0.42))
    ink.setColorAt(0.5, first)
    ink.setColorAt(1, _mix(second, QColor("#ffffff"), 0.12))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ink)
    painter.drawPath(LETTER)
    painter.restore()
    painter.end()
    return image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


def tiny(side: int, tone: str, active: bool = False) -> QImage:
    """Мини-значок для трея: только буква, крупно. active добавляет подложку-ореол."""
    scale = 4  # рисуем крупнее и уменьшаем: на 16 точках так чище
    big = side * scale
    image = QImage(big, big, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    color = QColor(tone)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(big / 100, big / 100)
    if active:
        plate = QColor(color)
        plate.setAlphaF(0.26)
        painter.setPen(QPen(color, 5))
        painter.setBrush(plate)
        painter.drawRoundedRect(QRectF(2.5, 2.5, 95, 95), 24, 24)
        painter.translate(19, 19)
        painter.scale(0.62, 0.62)
    outline = QColor("#05060b")
    outline.setAlphaF(0.55)
    painter.setPen(QPen(outline, 0 if active else 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin))
    ink = QLinearGradient(8, 4, 92, 96)
    ink.setColorAt(0, _mix(color, QColor("#ffffff"), 0.45))
    ink.setColorAt(1, color)
    if not active:
        painter.drawPath(LETTER)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ink)
    painter.drawPath(LETTER)
    painter.end()
    return image.scaled(side, side, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


class MarkImages(QQuickImageProvider):
    """image://mark/<цвет>/<цвет>"""

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)

    def requestImage(self, ident: str, size: QSize, wanted: QSize) -> QImage:
        a, _, b = ident.partition("/")
        return full(max(wanted.width(), 32), f"#{a[-6:]}", f"#{b[-6:]}", plate=False)
