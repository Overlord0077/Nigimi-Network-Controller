"""Горячие клавиши, которые работают поверх игр и других окон."""

from __future__ import annotations

import ctypes
import queue
import threading
from collections.abc import Callable
from ctypes import wintypes as w

from ..core import log
from . import winapi

LOG = log.get("hotkeys")
MODS = {"ctrl": 0x2, "alt": 0x1, "shift": 0x4, "win": 0x8}
KEYS = {**{chr(c): c for c in range(0x41, 0x5B)}, **{str(d): 0x30 + d for d in range(10)},
        **{f"F{n}": 0x6F + n for n in range(1, 13)}, "Insert": 0x2D, "Home": 0x24, "End": 0x23, "PageUp": 0x21,
        "PageDown": 0x22, "Pause": 0x13, "Space": 0x20, "Num0": 0x60, "Num1": 0x61, "Num2": 0x62, "Num3": 0x63,
        "Num4": 0x64, "Num5": 0x65, "Num6": 0x66, "Num7": 0x67, "Num8": 0x68, "Num9": 0x69, "Esc": 0x1B}
WM_HOTKEY, WM_APP = 0x0312, 0x8000
ALONE = frozenset(range(0x70, 0x7C))  # F1–F12 можно и без Ctrl с Alt
HANDY = ALONE | set(range(0x60, 0x6A)) | {0x2D, 0x24, 0x23, 0x21, 0x22, 0x13}  # звуку ещё цифры справа и соседи
ANY = frozenset(KEYS.values())  # пока открыто меню звуков, годится что угодно


def parse(text: str, alone: frozenset[int] = ALONE) -> tuple[int, int]:
    """«Ctrl+Alt+N» -> (модификаторы, код клавиши). alone: каким клавишам Ctrl и Alt не нужны."""
    parts = [part.strip() for part in text.split("+") if part.strip()]
    if not parts:
        raise ValueError("пустое сочетание")
    mods = 0
    for part in parts[:-1]:
        if part.lower() not in MODS:
            raise ValueError(part)
        mods |= MODS[part.lower()]
    names = {name.lower(): code for name, code in KEYS.items()}
    code = names.get(parts[-1].lower())
    if code is None:
        raise ValueError(parts[-1])
    if not mods and code not in alone:
        raise ValueError("нужен Ctrl, Alt, Shift или Win")
    return mods, code


# Qt отдаёт букву текущей раскладки, а на русской это «Т» вместо «N». Место клавиши одно и то же.
ROWS = {0x10: "QWERTYUIOP", 0x1E: "ASDFGHJKL", 0x2C: "ZXCVBNM", 0x02: "1234567890"}
PLACES = {start + i: letter for start, row in ROWS.items() for i, letter in enumerate(row)}
QT_NAMES = {0x01000006: "Insert", 0x01000010: "Home", 0x01000011: "End", 0x01000016: "PageUp",
            0x01000017: "PageDown", 0x01000008: "Pause", 0x20: "Space"}


def from_event(key: int, scan: int, modifiers: int, alone: frozenset[int] = ALONE) -> str:
    """Нажатие в окне настроек -> «Ctrl+Alt+N». Пусто, если такое сочетание не подходит."""
    if 0x30 <= key <= 0x39:
        name = f"Num{key - 0x30}" if modifiers & 0x20000000 else chr(key)
    elif 0x41 <= key <= 0x5A:
        name = chr(key)
    elif 0x01000030 <= key <= 0x0100003B:
        name = f"F{key - 0x0100002F}"
    elif key in QT_NAMES:
        name = QT_NAMES[key]
    elif key < 0x01000000 and scan in PLACES:
        name = PLACES[scan]
    else:
        return ""
    held = [text for text, bit in (("Ctrl", 0x04000000), ("Alt", 0x08000000), ("Shift", 0x02000000),
                                   ("Win", 0x10000000)) if modifiers & bit]
    text = "+".join([*held, name])
    try:
        parse(text, alone)
    except ValueError:
        return ""
    return text


class Hotkeys:
    """Свой поток с очередью сообщений Windows: клавиши ловятся, даже когда окно спрятано."""

    def __init__(self, on_press: Callable[[str], None]) -> None:
        self._on_press = on_press
        self._tasks: queue.Queue = queue.Queue()
        self._names: dict[int, str] = {}
        self._ready = threading.Event()
        self._thread_id = 0
        self._thread = threading.Thread(target=self._loop, name="hotkeys", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def set(self, wanted: dict[str, str], alone: dict[str, frozenset[int]] | None = None) -> dict[str, str]:
        """wanted: имя действия -> сочетание. Возвращает по именам, что не так: taken или bad."""
        done, errors = threading.Event(), {}
        self._tasks.put((wanted, alone or {}, errors, done))
        winapi.user32.PostThreadMessageW(self._thread_id, WM_APP, 0, 0)
        done.wait(5)
        return errors

    def close(self) -> None:
        winapi.user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)
        self._thread.join(2)

    def _register(self, wanted: dict[str, str], alone: dict[str, frozenset[int]], errors: dict[str, str]) -> None:
        user32 = winapi.user32
        for number in list(self._names):
            user32.UnregisterHotKey(None, number)
        self._names.clear()
        for number, (name, text) in enumerate(wanted.items(), start=1):
            if not text:
                continue
            try:
                mods, code = parse(text, alone.get(name, ALONE))
            except ValueError as exc:
                LOG.info("Сочетание %s: %s", text, exc)
                errors[name] = "bad"
                continue
            if user32.RegisterHotKey(None, number, mods | 0x4000, code):
                self._names[number] = name
            else:
                errors[name] = "taken"

    def _loop(self) -> None:
        user32 = winapi.user32
        message = w.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # создаёт очередь сообщений
        self._thread_id = winapi.kernel32.GetCurrentThreadId()
        self._ready.set()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY:
                name = self._names.get(message.wParam)
                if name:
                    self._on_press(name)
            elif message.message == WM_APP:
                while not self._tasks.empty():
                    wanted, alone, errors, done = self._tasks.get()
                    self._register(wanted, alone, errors)
                    done.set()
        for number in self._names:
            user32.UnregisterHotKey(None, number)
