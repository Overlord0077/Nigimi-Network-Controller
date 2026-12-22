"""Картинки для интерфейса: линейные иконки любого цвета и значки программ."""

from __future__ import annotations

import ctypes
import sys
import threading
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtSvg import QSvgRenderer

FOLDER = Path(__file__).resolve().parent / "icons"


@lru_cache(maxsize=256)
def _source(name: str) -> str:
    path = FOLDER / f"{name}.svg"
    if not path.is_file():
        path = FOLDER / "circle.svg"
    return path.read_text(encoding="utf-8")


def render(name: str, color: str, size: int, weight: float = 1.75) -> QImage:
    """Рисует иконку нужного цвета. color: rrggbb или aarrggbb."""
    ink = QColor(f"#{color}")
    svg = _source(name).replace("currentColor", ink.name()).replace('stroke-width="2"', f'stroke-width="{weight}"')
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setOpacity(ink.alphaF())
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return image


class LineIcons(QQuickImageProvider):
    """image://ic/<имя>/<цвет>/<толщина линии>"""

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)

    def requestImage(self, ident: str, size: QSize, wanted: QSize) -> QImage:
        name, _, rest = ident.partition("/")
        color, _, weight = rest.partition("/")
        side = max(wanted.width(), wanted.height(), 8)
        return render(name, color or "ffffff", side, float(weight or 1.75))


def exe_image(path: str, side: int) -> QImage | None:
    """Значок из exe-файла."""
    if sys.platform != "win32" or not path:
        return None
    user32 = ctypes.windll.user32
    handle, ident = ctypes.c_void_p(), ctypes.c_uint()
    count = user32.PrivateExtractIconsW(ctypes.c_wchar_p(path), 0, side, side, ctypes.byref(handle),
                                        ctypes.byref(ident), 1, 0)
    if count in (0, 0xFFFFFFFF) or not handle.value:
        return None
    try:
        image = QImage.fromHICON(handle.value)
        return None if image.isNull() else image
    finally:
        user32.DestroyIcon(handle)


class AppIcons(QQuickImageProvider):
    """image://exe/<путь к программе>. Если значка нет, рисует первую букву имени."""

    PALETTE = ("#1fe0ff", "#8b5cff", "#ff2f8e", "#35ffa4", "#ffc24b", "#ff7a59")

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._cache: dict[tuple[str, int], QImage] = {}
        self._lock = threading.Lock()

    def requestImage(self, ident: str, size: QSize, wanted: QSize) -> QImage:
        side = max(wanted.width(), wanted.height(), 16)
        path = unquote(ident)
        key = (path.lower(), side)
        with self._lock:
            ready = self._cache.get(key)
        if ready is None:
            ready = exe_image(path, side) or self._letter(path, side)
            with self._lock:
                if len(self._cache) > 400:
                    self._cache.clear()
                self._cache[key] = ready
        return ready

    def _letter(self, path: str, side: int) -> QImage:
        name = path.replace("\\", "/").rsplit("/", 1)[-1] or "?"
        tone = QColor(self.PALETTE[sum(map(ord, name.lower())) % len(self.PALETTE)])
        image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        back = QColor(tone)
        back.setAlphaF(0.16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(back)
        painter.drawRoundedRect(QRectF(0, 0, side, side), side * 0.28, side * 0.28)
        font = painter.font()
        font.setFamily("Tektur")
        font.setPixelSize(int(side * 0.56))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(tone)
        painter.drawText(QRectF(0, 0, side, side), Qt.AlignmentFlag.AlignCenter, name[0].upper())
        painter.end()
        return image
