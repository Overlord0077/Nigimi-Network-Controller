"""Что занимает место на диске: размеры папок, самые большие файлы и удаление в корзину.

По ссылкам не ходим, папку запущенной игры не открываем, системное и сами игры удалять не даём.
"""

from __future__ import annotations

import ctypes
import heapq
import os
import shutil
import threading
import time
from collections.abc import Callable, Iterable
from ctypes import wintypes as w
from dataclasses import dataclass, field

from ..core import log
from . import winapi

LOG = log.get("files")
MB = 1024 ** 2
SMALL = 5 * MB  # папки меньше этого по отдельности не показываем
BIG = 100 * MB  # с этого размера файл считается большим
MOST = 300
LINK = 0x400  # ссылка или точка соединения
CLOUD = 0x400000 | 0x1000 | 0x40000  # файл лежит в облаке, на диске его нет
LAZY = 1500  # папок в секунду: медленнее этого программа не считает, а ждёт диск


@dataclass(slots=True)
class Folder:
    """Папка вместе со всем, что внутри. rest: файлы и мелкие папки, отдельно не названные."""

    name: str
    size: int = 0
    files: int = 0
    rest: int = 0
    folders: list["Folder"] = field(default_factory=list)


class _Step:
    """Папка в работе. left: сколько ещё не посчитано, считая её саму."""

    __slots__ = ("folder", "path", "parent", "left")

    def __init__(self, folder: Folder, path: str, parent: "_Step | None") -> None:
        self.folder, self.path, self.parent, self.left = folder, path, parent, 1


@dataclass(frozen=True)
class Drive:
    letter: str
    label: str
    total: int
    free: int


def drives() -> list[Drive]:
    """Диски внутри компьютера. Флешки и сетевые папки сюда не входят."""
    out = []
    mask = winapi.kernel32.GetLogicalDrives()
    for number in range(26):
        letter = chr(65 + number)
        if not mask >> number & 1 or winapi.kernel32.GetDriveTypeW(ctypes.c_wchar_p(f"{letter}:\\")) != 3:
            continue
        try:
            space = shutil.disk_usage(f"{letter}:\\")
        except OSError:
            continue
        label = ctypes.create_unicode_buffer(261)
        winapi.kernel32.GetVolumeInformationW(ctypes.c_wchar_p(f"{letter}:\\"), label, 261, None, None, None, None, 0)
        out.append(Drive(letter, label.value, space.total, space.free))
    return out


def _inside(path: str, folder: str) -> bool:
    return bool(folder) and (path + "\\").startswith(folder.rstrip("\\") + "\\")


class Map:
    """Карта диска: дерево папок с размерами и список самых больших файлов."""

    def __init__(self, root: str, skip: Iterable[str] = ()) -> None:
        self.root = root
        self.tree = Folder(root)
        self.seen = 0  # байт уже посчитано
        self.files = 0
        self.skipped = False
        self._skip = {path.lower().rstrip("\\") for path in skip if path}
        self._big: list[tuple[int, str]] = []
        self._turn = threading.Condition()
        self._queue: list[_Step] = []
        self._busy = 0
        self._opened = 0
        self._error: Exception | None = None

    def build(self, stopped: Callable[[], bool] = lambda: False, progress: Callable[[], None] = lambda: None) -> bool:
        """Обходит весь диск. False, если попросили остановиться."""
        self._queue = [_Step(self.tree, self.root, None)]
        began, workers = time.monotonic(), [self._hire(stopped)]
        while any(worker.is_alive() for worker in workers):
            workers[0].join(0.1)
            progress()
            spent = time.monotonic() - began
            # быстрый диск один поток обходит быстрее толпы, а медленный можно спрашивать о нескольких папках сразу
            if len(workers) == 1 and spent > 0.5 and self._opened < LAZY * spent:
                workers += [self._hire(stopped) for _ in range(5)]
        if self._error:
            raise self._error
        return not stopped()

    def _hire(self, stopped: Callable[[], bool]) -> threading.Thread:
        worker = threading.Thread(target=self._work, args=(stopped,), name="files", daemon=True)
        worker.start()
        return worker

    def _work(self, stopped: Callable[[], bool]) -> None:
        turn = self._turn
        while True:
            with turn:
                while not self._queue and self._busy:
                    turn.wait()
                if not self._queue or stopped():
                    self._queue.clear()
                    turn.notify_all()
                    return
                step = self._queue.pop()  # последняя добавленная: так в очереди копится меньше всего
                self._busy += 1
            inside, big = [], []
            try:
                inside = self._open(step, big)
            except Exception as exc:  # noqa: BLE001
                self._error = exc
            with turn:
                self._busy -= 1
                self._opened += 1
                self._queue += inside
                step.left += len(inside)
                self.seen += step.folder.size
                self.files += step.folder.files
                for size, path in big:
                    self._note(size, path)
                self._finish(step)
                if inside or not self._busy:
                    turn.notify_all()

    @staticmethod
    def _finish(step: "_Step | None") -> None:
        """Папка готова, когда готовы все вложенные. Тогда её размер уходит в папку выше."""
        while step:
            step.left -= 1
            if step.left:
                return
            folder = step.folder
            folder.folders.sort(key=lambda f: -f.size)
            step = step.parent
            if step:
                above = step.folder
                above.size += folder.size
                above.files += folder.files
                if folder.size >= SMALL:
                    above.folders.append(folder)
                else:
                    above.rest += folder.size

    def _open(self, step: _Step, big: list[tuple[int, str]]) -> list[_Step]:
        """Считает файлы одной папки. Возвращает вложенные папки, до них очередь дойдёт позже."""
        folder, inside = step.folder, []
        if step.path.lower().rstrip("\\") in self._skip:
            self.skipped = True
            return inside
        try:
            entries = os.scandir(step.path)
        except OSError:
            return inside
        with entries:
            for entry in entries:
                try:
                    info = entry.stat(follow_symlinks=False)
                    attributes = getattr(info, "st_file_attributes", 0)
                    if attributes & LINK and not attributes & CLOUD or entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        inside.append(_Step(Folder(entry.name), entry.path, step))
                        continue
                except OSError:
                    continue
                size = 0 if attributes & CLOUD else info.st_size
                folder.size += size
                folder.rest += size
                folder.files += 1
                if size >= BIG:
                    big.append((size, entry.path))
        return inside

    def _note(self, size: int, path: str) -> None:
        if len(self._big) < MOST:
            heapq.heappush(self._big, (size, path))
        else:
            heapq.heappushpop(self._big, (size, path))

    def big(self, inside: str = "") -> list[tuple[int, str]]:
        """Большие файлы, самые тяжёлые первыми."""
        low = inside.lower().rstrip("\\")
        return sorted(((size, path) for size, path in self._big if not low or _inside(path.lower(), low)), reverse=True)

    def find(self, path: str) -> Folder | None:
        folder = self.tree
        for name in path[len(self.root):].strip("\\").split("\\"):
            if name:
                folder = next((f for f in folder.folders if f.name.lower() == name.lower()), None)
                if folder is None:
                    return None
        return folder

    def forget(self, path: str) -> None:
        """Файл или папку удалили: вычитаем размер из всех папок выше, чтобы не считать диск заново."""
        size = next((s for s, p in self._big if p.lower() == path.lower()), None)
        gone = self.find(path) if size is None else None
        if gone:
            size = gone.size
        if not size:
            return
        low = path.lower()
        self._big = [(s, p) for s, p in self._big if not _inside(p.lower(), low)]
        heapq.heapify(self._big)
        folder = self.tree
        names = path[len(self.root):].strip("\\").split("\\")
        for number, name in enumerate(names):
            folder.size -= size
            after = next((f for f in folder.folders if f.name.lower() == name.lower()), None)
            if number == len(names) - 1 and after is not None and after is gone:
                folder.folders.remove(after)
            elif after is None:
                folder.rest = max(0, folder.rest - size)
                return
            else:
                folder = after


# --- что можно удалять ---------------------------------------------------------------------------------------------

SYSTEM_NAMES = {"windows", "program files", "program files (x86)", "programdata", "users", "recovery", "boot",
                "$recycle.bin", "system volume information", "perflogs", "$windows.~bt", "$winreagent",
                "documents and settings", "efi", "msocache", "config.msi", "windows.old", "onedrivetemp"}
SYSTEM_FILES = {"pagefile.sys", "hiberfil.sys", "swapfile.sys", "bootmgr", "bootnxt", "dumpstack.log.tmp"}
OWN = {"desktop", "documents", "downloads", "videos", "music", "pictures", "appdata", "onedrive", "saved games"}


def guard(path: str, games: Iterable[str], profile: str) -> str:
    """Почему это удалять нельзя: system, game, home. Пустая строка, если можно."""
    low = os.path.normpath(path).lower()
    parts = low.split("\\")
    if len(parts) < 2 or not parts[1]:
        return "system"  # сам диск
    if len(parts) == 2 and parts[1] in SYSTEM_FILES:
        return "system"
    if parts[1] in SYSTEM_NAMES and parts[1] != "users":
        return "system"
    for folder in games:
        folder = folder.lower()
        if folder and (_inside(low, folder) or _inside(folder, low)):
            return "game"
    home = os.path.normpath(profile).lower() if profile else ""
    if parts[1] == "users":
        if not home or not _inside(low, home):
            return "system"  # папки других людей
        inner = low[len(home):].strip("\\").split("\\")
        if not inner[0] or (len(inner) == 1 and (inner[0] in OWN or inner[0].startswith("ntuser"))):
            return "home"
        if inner[0] == "appdata":
            return "home"  # там настройки программ, для мусора есть очистка
    return ""


class _OPERATION(ctypes.Structure):
    _fields_ = [("window", w.HWND), ("what", ctypes.c_uint), ("source", ctypes.c_wchar_p), ("target", ctypes.c_wchar_p),
                ("flags", ctypes.c_ushort), ("aborted", w.BOOL), ("names", ctypes.c_void_p), ("title", ctypes.c_wchar_p)]


def recycle(path: str) -> bool:
    """В корзину. Если не помещается, Windows сама спросит, удалить ли насовсем. False: человек передумал."""
    keep_undo, no_questions, warn_forever = 0x40, 0x10, 0x4000
    job = _OPERATION(what=3, source=path + "\0", flags=keep_undo | no_questions | warn_forever)
    code = winapi.shell32.SHFileOperationW(ctypes.byref(job))
    if job.aborted:
        return False
    if code:
        raise OSError(f"не удалилось, код {code}")
    return not os.path.exists(path)
