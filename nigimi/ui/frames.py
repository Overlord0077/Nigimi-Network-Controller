"""Картинки для страницы «Запись»: то, что сейчас видит камера, и кадры снятых видео."""

from __future__ import annotations

import threading
from urllib.parse import unquote

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QImage, QPainter
from PySide6.QtQuick import QQuickImageProvider

from ..core import log
from ..system import winapi
from ..video import films

LOG = log.get("frames")
CORNER = 0.05  # скругление углов, доля от высоты картинки


def _blank(size: QSize = QSize(1, 1)) -> QImage:
    image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    return image


def rounded(picture: QImage, wanted: QSize, fill: bool = False) -> QImage:
    """Подгоняет картинку под место на странице и скругляет углы. fill: занять всё место, лишнее по краям отрезать."""
    if not wanted.isValid() or wanted.isEmpty():
        wanted = picture.size()
    way = Qt.AspectRatioMode.KeepAspectRatioByExpanding if fill else Qt.AspectRatioMode.KeepAspectRatio
    small = picture.scaled(wanted, way, Qt.TransformationMode.SmoothTransformation)
    out = _blank(wanted if fill else small.size())
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(small))
    painter.setBrushOrigin((out.width() - small.width()) // 2, (out.height() - small.height()) // 2)
    corner = out.height() * CORNER
    painter.drawRoundedRect(QRectF(out.rect()), corner, corner)
    painter.end()
    return out


class Shots(QQuickImageProvider):
    """image://shot/<что>/<номер>: последняя картинка от камеры. Номер нужен, только чтобы её перечитали."""

    def __init__(self, album) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._album = album

    def requestImage(self, ident: str, size: QSize, wanted: QSize) -> QImage:
        picture = self._album.pictures.get(ident.rpartition("/")[0])
        return rounded(picture, wanted) if picture else _blank()


class FilmShots(QQuickImageProvider):
    """image://film/<когда снято>/<путь к видео>: его первый кадр. Windows делает такую картинку не сразу и помнит её сама."""

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._ready: dict[tuple, QImage] = {}
        self._lock = threading.Lock()

    def requestImage(self, ident: str, size: QSize, wanted: QSize) -> QImage:
        if wanted.isEmpty():
            return _blank()  # карточка ещё без размера, сейчас спросит снова
        key = ident, wanted.width(), wanted.height()
        with self._lock:
            image = self._ready.get(key)
        if image is None:
            picture = self._draw(unquote(ident.partition("/")[2]), wanted)
            image = rounded(picture, wanted, fill=True) if picture else _blank()
            with self._lock:
                if len(self._ready) > 200:
                    self._ready.clear()
                self._ready[key] = image
        return image

    @staticmethod
    def _draw(path: str, wanted: QSize) -> QImage | None:
        if not winapi.WINDOWS:
            return None
        try:
            return films.picture(path, max(wanted.width(), 64), max(wanted.height(), 36))
        except OSError as error:
            LOG.info("Нет картинки у %s: %s", path, error)
            return None
