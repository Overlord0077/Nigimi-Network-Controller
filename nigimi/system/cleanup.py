"""Очистка: сначала показывает, что нашла, и удаляет только после согласия.

Правила: по ссылкам и точкам соединения не ходим, чужие папки не трогаем, занятые файлы
пропускаем. Prefetch не чистим: с ним Windows запускает программы быстрее.
"""

from __future__ import annotations

import ctypes
import os
import stat
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from ..core import log
from . import games, winapi

LOG = log.get("cleanup")
DAY = 86400


def _env(name: str, default: str) -> Path:
    return Path(os.environ.get(name) or default)


@dataclass(frozen=True)
class Place:
    """Папка, из которой можно удалять. pattern: какие файлы, age: не моложе скольких секунд."""

    root: Path
    age: float = 0
    pattern: str = "*"
    deep: bool = True


@dataclass(frozen=True)
class Item:
    """busy: пока работает одна из этих программ, её кэш не трогаем."""

    key: str
    icon: str
    places: tuple[Place, ...] = ()
    checked: bool = True
    confirm: bool = False
    busy: tuple[str, ...] = ()


def _browsers(local: Path, roaming: Path) -> tuple[Place, ...]:
    """Кэш браузеров: только картинки и файлы сайтов. Пароли, история и вкладки лежат отдельно."""
    out = []
    for folder in ("Google/Chrome", "Microsoft/Edge", "BraveSoftware/Brave-Browser", "Yandex/YandexBrowser", "Vivaldi"):
        data = local / folder / "User Data"
        for profile in (data / "Default", *sorted(data.glob("Profile *"))):
            out += [Place(profile / name) for name in ("Cache", "Code Cache", "GPUCache")]
    for opera in ("Opera Software/Opera Stable", "Opera Software/Opera GX Stable"):
        out += [Place(base / opera / name) for base in (local, roaming) for name in ("Cache", "Code Cache", "GPUCache")]
    out += [Place(profile / "cache2") for profile in sorted((local / "Mozilla/Firefox/Profiles").glob("*"))]
    return tuple(out)


BROWSERS = ("chrome.exe", "msedge.exe", "brave.exe", "browser.exe", "vivaldi.exe", "opera.exe", "firefox.exe")
CHATS = ("discord.exe", "discordptb.exe", "discordcanary.exe", "ms-teams.exe", "slack.exe")


def items() -> tuple[Item, ...]:
    local = _env("LOCALAPPDATA", r"C:\Users\Default\AppData\Local")
    windows = _env("SystemRoot", r"C:\Windows")
    data = _env("PROGRAMDATA", r"C:\ProgramData")
    temp = _env("TEMP", str(local / "Temp"))
    roaming = _env("APPDATA", r"C:\Users\Default\AppData\Roaming")
    steam = Path(games.steam_root() or r"C:\Program Files (x86)\Steam")
    return (
        Item("temp", "folder", (Place(temp, DAY), Place(local / "Temp", DAY), Place(windows / "Temp", DAY))),
        Item("updates", "cloud-download", (Place(windows / "SoftwareDistribution" / "Download", 3 * DAY),)),
        Item("crash", "bug", (
            Place(local / "CrashDumps"), Place(data / "Microsoft" / "Windows" / "WER" / "ReportArchive"),
            Place(data / "Microsoft" / "Windows" / "WER" / "ReportQueue"), Place(windows / "Minidump", DAY),
            Place(windows / "LiveKernelReports", DAY, "*.dmp"), Place(windows, DAY, "MEMORY.DMP", deep=False))),
        Item("logs", "file-text", (
            Place(windows / "Logs" / "CBS", 7 * DAY), Place(windows / "Logs" / "DISM", 7 * DAY),
            Place(windows / "Logs" / "WindowsUpdate", 7 * DAY))),
        Item("thumbs", "image", (
            Place(local / "Microsoft" / "Windows" / "Explorer", 0, "thumbcache_*.db", deep=False),)),
        Item("browsers", "globe", _browsers(local, roaming), checked=False, busy=BROWSERS),
        Item("chats", "messages-square", checked=False, busy=CHATS, places=tuple(
            Place(roaming / name / cache) for name in ("discord", "discordptb", "discordcanary", "Slack")
            for cache in ("Cache", "Code Cache", "GPUCache"))),
        Item("launchers", "gamepad-2", checked=False, busy=("steam.exe", "epicgameslauncher.exe"), places=(
            Place(local / "Steam" / "htmlcache"), Place(steam / "logs", 3 * DAY), Place(steam / "dumps"),
            *(Place(folder) for folder in sorted((local / "EpicGamesLauncher" / "Saved").glob("webcache*"))))),
        Item("drivers", "gpu", (
            Place(data / "NVIDIA Corporation" / "Downloader", DAY), Place(data / "NVIDIA Corporation" / "NetService", DAY),
            Place(Path(windows.anchor) / "NVIDIA" / "DisplayDriver", DAY), Place(Path(windows.anchor) / "AMD", DAY))),
        # без этого кэша игры дёргаются, пока не соберут его заново: удаляем, только если попросили
        Item("shaders", "layers", checked=False, places=(
            Place(local / "D3DSCache"), Place(local / "NVIDIA" / "DXCache"), Place(local / "NVIDIA" / "GLCache"),
            Place(local / "AMD" / "DxCache"), Place(local / "AMD" / "DxcCache"))),
        Item("recycle", "trash-2", checked=False, confirm=True),
    )


def _plain(path: Path) -> bool:
    """Обычная папка, а не ссылка, которая уводит в другое место."""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400


def walk(place: Place, now: float) -> Iterator[tuple[str, int]]:
    """Файлы, которые можно удалить: (путь, размер)."""
    if not _plain(place.root):
        return
    stack = [str(place.root)]
    while stack:
        try:
            entries = list(os.scandir(stack.pop()))
        except OSError:
            continue
        for entry in entries:
            try:
                info = entry.stat(follow_symlinks=False)
                if getattr(info, "st_file_attributes", 0) & 0x400 or entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if place.deep:
                        stack.append(entry.path)
                elif Path(entry.name).match(place.pattern) and now - max(info.st_mtime, info.st_ctime) >= place.age:
                    yield entry.path, info.st_size
            except OSError:
                continue


class _BIN(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("i64Size", ctypes.c_int64), ("i64NumItems", ctypes.c_int64)]


def recycle_info() -> tuple[int, int]:
    info = _BIN()
    info.cbSize = ctypes.sizeof(info)
    if winapi.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)):
        return 0, 0
    return info.i64Size, info.i64NumItems


def _unique(places: tuple[Place, ...]) -> list[Place]:
    seen, out = set(), []
    for place in places:
        key = os.path.normcase(os.path.realpath(place.root)) + "|" + place.pattern
        if key not in seen:
            seen.add(key)
            out.append(place)
    return out


def in_use(item: Item, running: set[str] | None = None) -> bool:
    """Программа открыта: её кэш занят, и удалять его сейчас нельзя."""
    if not item.busy:
        return False
    running = {name for name, _parent in winapi.processes().values()} if running is None else running
    return not running.isdisjoint(item.busy)


def scan(item: Item, stop: Callable[[], bool] = lambda: False) -> tuple[int, int]:
    """(сколько байт можно освободить, сколько файлов)."""
    if item.key == "recycle":
        return recycle_info()
    size = count = 0
    now = time.time()
    for place in _unique(item.places):
        for _path, amount in walk(place, now):
            size += amount
            count += 1
            if stop():
                return size, count
    return size, count


def _remove(path: str) -> bool:
    try:
        os.unlink(path)
        return True
    except PermissionError:
        try:
            os.chmod(path, stat.S_IWRITE)
            os.unlink(path)
            return True
        except OSError:
            return False
    except OSError:
        return False


def _drop_empty(place: Place, now: float) -> None:
    """Убирает опустевшие папки, но не саму корневую."""
    if not place.deep or not _plain(place.root):
        return
    for folder, _dirs, _files in os.walk(place.root, topdown=False, followlinks=False):
        if folder == str(place.root) or not _plain(Path(folder)):
            continue
        try:
            if now - os.lstat(folder).st_ctime >= place.age:
                os.rmdir(folder)  # непустую папку система удалить не даст
        except OSError:
            pass


def clean(item: Item) -> tuple[int, int, int]:
    """(освобождено байт, удалено файлов, пропущено занятых)."""
    if item.key == "recycle":
        size, count = recycle_info()
        if count and winapi.shell32.SHEmptyRecycleBinW(None, None, 0x7):
            return 0, 0, count
        return size, count, 0
    freed = done = busy = 0
    if in_use(item):
        return 0, 0, 0
    now = time.time()
    for place in _unique(item.places):
        for path, size in walk(place, now):
            if _remove(path):
                freed += size
                done += 1
            else:
                busy += 1
        _drop_empty(place, now)
    return freed, done, busy
