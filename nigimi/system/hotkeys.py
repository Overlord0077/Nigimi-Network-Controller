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
        "Num4": 0x64, "Num5": 0x65, "Num6": 0x66, "Num7": 0x67, "Num8": 0x68, "Num9": 0x69}
WM_HOTKEY, WM_APP = 0x0312, 0x8000


def parse(text: str) -> tuple[int, int]:
    """«Ctrl+Alt+N» -> (модификаторы, код клавиши). Ошибка, если так нельзя."""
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
    if not mods and not 0x70 <= code <= 0x7B:  # одиночными можно только F1–F12
        raise ValueError("нужен Ctrl, Alt, Shift или Win")
    return mods, code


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

    def set(self, wanted: dict[str, str]) -> dict[str, str]:
        """wanted: имя действия -> сочетание. Возвращает ошибки по именам."""
        done, errors = threading.Event(), {}
        self._tasks.put((wanted, errors, done))
        winapi.user32.PostThreadMessageW(self._thread_id, WM_APP, 0, 0)
        done.wait(5)
        return errors

    def close(self) -> None:
        winapi.user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)
        self._thread.join(2)

    def _register(self, wanted: dict[str, str], errors: dict[str, str]) -> None:
        user32 = winapi.user32
        for number in list(self._names):
            user32.UnregisterHotKey(None, number)
        self._names.clear()
        for number, (name, text) in enumerate(wanted.items(), start=1):
            if not text:
                continue
            try:
                mods, code = parse(text)
            except ValueError as exc:
                errors[name] = str(exc)
                continue
            if user32.RegisterHotKey(None, number, mods | 0x4000, code):
                self._names[number] = name
            else:
                errors[name] = "занято"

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
                    wanted, errors, done = self._tasks.get()
                    self._register(wanted, errors)
                    done.set()
        for number in self._names:
            user32.UnregisterHotKey(None, number)
