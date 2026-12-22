"""Кто занял оперативную память и как вежливо попросить её обратно."""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w
from dataclasses import dataclass, field

import psutil

from ..core import log
from . import procs, winapi

LOG = log.get("memory")
SET_QUOTA = 0x0100
MEMORY_PRIORITY = 0  # номер сведения о процессе: важность его памяти
VERY_LOW, USUAL = 1, 5


@dataclass
class Eater:
    """Программа целиком, со всеми своими процессами."""

    exe: str
    size: int = 0
    pids: list[int] = field(default_factory=list)


def eaters(least: int = 60 * 1024 ** 2) -> list[Eater]:
    """Программы по занятой памяти, самые большие первыми."""
    found: dict[str, Eater] = {}
    for process in psutil.process_iter(["pid", "name", "memory_info"]):
        name, memory = (process.info["name"] or "").lower(), process.info["memory_info"]
        if not name or memory is None or process.info["pid"] <= 4:
            continue
        # общие библиотеки входят в рабочий набор каждой копии программы, поэтому берём меньшее из двух
        size = min(memory.rss, getattr(memory, "private", memory.rss))
        eater = found.setdefault(name, Eater(name))
        eater.size += size
        eater.pids.append(process.info["pid"])
    return sorted((e for e in found.values() if e.size >= least), key=lambda e: -e.size)


class _PRIORITY(ctypes.Structure):
    _fields_ = [("level", ctypes.c_uint32)]


def importance(pid: int) -> int:
    """Важность памяти процесса, от 1 до 5. 0, если Windows не отвечает."""
    handle = winapi.kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return 0
    try:
        state = _PRIORITY()
        ok = winapi.kernel32.GetProcessInformation(w.HANDLE(handle), MEMORY_PRIORITY, ctypes.byref(state),
                                                   ctypes.sizeof(state))
        return state.level if ok else 0
    finally:
        winapi.kernel32.CloseHandle(handle)


def set_importance(pid: int, level: int) -> bool:
    """При нехватке памяти Windows сначала забирает её у процессов с низкой важностью."""
    handle = winapi.kernel32.OpenProcess(0x0200, False, pid)
    if not handle:
        return False
    try:
        state = _PRIORITY(level)
        return bool(winapi.kernel32.SetProcessInformation(w.HANDLE(handle), MEMORY_PRIORITY, ctypes.byref(state),
                                                          ctypes.sizeof(state)))
    finally:
        winapi.kernel32.CloseHandle(handle)


def let_go(pid: int) -> bool:
    """Просит процесс отпустить память, которой он сейчас не пользуется. Нужное он прочитает обратно сам."""
    handle = winapi.kernel32.OpenProcess(SET_QUOTA | 0x1000, False, pid)
    if not handle:
        return False
    try:
        size = ctypes.c_size_t(-1)
        return bool(winapi.kernel32.SetProcessWorkingSetSize(w.HANDLE(handle), size, size))
    finally:
        winapi.kernel32.CloseHandle(handle)


def ask_to_close(pids: list[int]) -> int:
    """То же, что нажать крестик: программа успеет спросить про несохранённое. Сколько окон получили просьбу."""
    wanted, asked = set(pids), []
    kind = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    def each(window, _data) -> int:
        pid = w.DWORD()
        winapi.user32.GetWindowThreadProcessId(w.HWND(window), ctypes.byref(pid))
        if pid.value in wanted and winapi.user32.IsWindowVisible(w.HWND(window)):
            winapi.user32.PostMessageW(w.HWND(window), 0x0010, 0, 0)
            asked.append(window)
        return 1

    winapi.user32.EnumWindows(kind(each), 0)
    return len(asked)


def can_close(exe: str) -> bool:
    """Системные процессы закрывать нельзя, саму Nigimi незачем."""
    return exe not in procs.UNTOUCHABLE
