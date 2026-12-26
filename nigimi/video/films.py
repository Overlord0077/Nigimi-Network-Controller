"""Снятые видео: папка, имена файлов, длина и картинка для списка."""

from __future__ import annotations

import ctypes
import os
import re
import struct
import time
from dataclasses import dataclass
from pathlib import Path

from ..sound import com
from ..system import winapi

VIDEOS = "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}"
KIND = ".mp4"
MOST = 500  # длиннее список не листают
STAMP = re.compile(r" ?\d{4}-\d\d-\d\d \d\d-\d\d-\d\d(?= \(\d+\)$|$)")


@dataclass(frozen=True)
class Film:
    path: str
    size: int
    when: float  # когда снято

    @property
    def name(self) -> str:
        """Имя без даты, которую мы дописали сами: в списке она стоит отдельно."""
        stem = Path(self.path).stem
        return STAMP.sub("", stem).strip() or stem


def folder(chosen: str) -> Path:
    """Папка, которую выбрал человек, а если не выбирал, «Видео\\Nigimi»."""
    return Path(chosen) if chosen else Path(winapi.known_folder(VIDEOS) or Path.home() / "Videos") / "Nigimi"


def named(title: str, mark: str = "", now: float | None = None) -> str:
    """Имя файла: «GTA V 2026-12-26 21-47-03.mp4». mark: слово впереди, например «Откат»."""
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", title)
    clean = re.sub(r"\s+", " ", clean).strip(" .")[:60].rstrip(" .")
    return " ".join(part for part in (mark, clean, time.strftime("%Y-%m-%d %H-%M-%S", time.localtime(now))) if part) + KIND


def fresh(place: Path, title: str, mark: str = "") -> Path:
    """Путь для нового видео. Папку создаёт сама, занятое имя обходит."""
    place.mkdir(parents=True, exist_ok=True)
    path = place / named(title, mark)
    for n in range(2, 100):
        if not path.exists():
            break
        path = path.with_name(f"{named(title, mark).removesuffix(KIND)} ({n}){KIND}")
    return path


def every(place: Path, busy: str = "") -> list[Film]:
    """Видео в папке, новые первыми. busy: этот файл ещё пишется, его не показываем."""
    found = []
    try:
        with os.scandir(place) as entries:
            for entry in entries:
                if entry.name.lower().endswith(KIND) and entry.path.lower() != busy.lower() and entry.is_file():
                    info = entry.stat()
                    if info.st_size:
                        found.append(Film(entry.path, info.st_size, info.st_mtime))
    except OSError:
        return []  # папки ещё нет: ничего не сняли
    return sorted(found, key=lambda film: -film.when)[:MOST]


def length(path: str) -> float:
    """Сколько секунд длится видео. 0: неизвестно, запись оборвалась на полуслове."""
    try:
        with open(path, "rb") as file:
            size = os.fstat(file.fileno()).st_size
            box = _box(file, 0, size, b"moov")
            box = box and _box(file, *box, b"mvhd")
            if not box:
                return 0.0
            file.seek(box[0])
            data = file.read(32)
    except OSError:
        return 0.0
    if len(data) < 32:
        return 0.0
    scale, duration = struct.unpack_from(">IQ", data, 20) if data[0] == 1 else struct.unpack_from(">II", data, 12)
    return duration / scale if scale else 0.0


def _box(file, at: int, end: int, wanted: bytes) -> tuple[int, int] | None:
    """Где внутри файла лежит последний блок с таким именем: в начале может быть черновой."""
    found = None
    while at + 8 <= end:
        file.seek(at)
        head = file.read(16)
        if len(head) < 8:
            break
        size, name, skip = struct.unpack(">I", head[:4])[0], head[4:8], 8
        if size == 1 and len(head) == 16:
            size, skip = struct.unpack(">Q", head[8:])[0], 16
        elif size == 0:
            size = end - at
        if size < skip:
            break
        if name == wanted:
            found = at + skip, at + size
        at += size
    return found


# --- картинка ------------------------------------------------------------------------------------

class _SIZE(ctypes.Structure):
    _fields_ = [("wide", ctypes.c_long), ("tall", ctypes.c_long)]


class _Factory(com.Thing):
    """IShellItemImageFactory: отсюда картинки берёт сам проводник."""

    IID = "{BCC18B79-BA16-442F-80C4-8A59C30C463B}"
    draw = com.Method(3, _SIZE, ctypes.c_int, ctypes.c_void_p)


def picture(path: str, wide: int, tall: int):
    """Кадр из видео, как в проводнике. None: Windows его не сделала."""
    from PySide6.QtGui import QImage

    bigger, only_picture = 0x1, 0x8  # можно крупнее, а просто значок не нужен
    with com.apartment():
        item, handle = ctypes.c_void_p(), ctypes.c_void_p()
        if winapi.shell32.SHCreateItemFromParsingName(ctypes.c_wchar_p(path), None, ctypes.byref(winapi.GUID.of(_Factory.IID)),
                                                      ctypes.byref(item)):
            return None
        with _Factory(item.value) as factory:
            try:
                factory.draw(_SIZE(wide, tall), bigger | only_picture, ctypes.byref(handle))
            except OSError:
                return None
        try:
            image = QImage.fromHBITMAP(handle.value)
            return None if image.isNull() else image.convertToFormat(QImage.Format.Format_RGB32)
        finally:
            ctypes.windll.gdi32.DeleteObject(handle)
