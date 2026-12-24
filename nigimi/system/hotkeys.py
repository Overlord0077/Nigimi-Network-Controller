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
        "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC, ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF,
        "<\\": 0xE2,  # лишняя клавиша у левого Shift: в Европе на ней «<», у нас бывает ещё одна «\»
        "Space": 0x20, "Enter": 0x0D, "Tab": 0x09, "Backspace": 0x08, "Delete": 0x2E, "Esc": 0x1B, "CapsLock": 0x14,
        "NumLock": 0x90, "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28,
        **{f"F{n}": 0x6F + n for n in range(1, 25)}, "Insert": 0x2D, "Home": 0x24, "End": 0x23, "PageUp": 0x21,
        "PageDown": 0x22, "Pause": 0x13, "ScrollLock": 0x91, "PrintScreen": 0x2C, "Menu": 0x5D, "Clear": 0x0C,
        **{f"Num{n}": 0x60 + n for n in range(10)}, "Num*": 0x6A, "NumPlus": 0x6B, "Num-": 0x6D, "Num.": 0x6E, "Num/": 0x6F,
        "Mute": 0xAD, "VolumeDown": 0xAE, "VolumeUp": 0xAF, "NextTrack": 0xB0, "PrevTrack": 0xB1, "StopMusic": 0xB2,
        "PlayPause": 0xB3}
CODES = {name.lower(): code for name, code in KEYS.items()} | {f"key{code}": code for code in range(1, 255)}
NAMES = {code: name for name, code in KEYS.items()}
WM_HOTKEY, WM_APP = 0x0312, 0x8000
ANY = frozenset(CODES.values())  # пока открыто меню звуков, годится что угодно
# этими пишут и ходят по тексту: без Ctrl, Alt, Shift или Win такая клавиша перестала бы работать во всех программах
WRITING = {code for name, code in KEYS.items() if len(name) == 1} | {
    KEYS[name] for name in ("<\\", "Space", "Enter", "Tab", "Backspace", "Delete", "Esc", "CapsLock", "NumLock", "Left", "Up",
                            "Right", "Down")}
ALONE = ANY - WRITING
HOLD = {0, 1, 2, 4, 5, 6, 0x10, 0x11, 0x12, 0x5B, 0x5C, *range(0xA0, 0xA6), 0xE5, 0xE7, 0xFF}  # Shift и прочие, мышь, пустые коды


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
    code = CODES.get(parts[-1].lower())
    if code is None:
        raise ValueError(parts[-1])
    if not mods and code not in alone:
        raise ValueError("нужен Ctrl, Alt, Shift или Win")
    return mods, code


# У этих клавиш Qt называет саму клавишу, а не букву
SPECIAL = {0x20: "Space", 0x01000000: "Esc", 0x01000001: "Tab", 0x01000002: "Tab", 0x01000003: "Backspace", 0x01000004: "Enter",
           0x01000005: "Enter", 0x01000006: "Insert", 0x01000007: "Delete", 0x01000008: "Pause", 0x01000009: "PrintScreen",
           0x0100000A: "PrintScreen", 0x0100000B: "Clear", 0x01000010: "Home", 0x01000011: "End", 0x01000012: "Left",
           0x01000013: "Up", 0x01000014: "Right", 0x01000015: "Down", 0x01000016: "PageUp", 0x01000017: "PageDown",
           0x01000024: "CapsLock", 0x01000025: "NumLock", 0x01000026: "ScrollLock", 0x01000055: "Menu",
           **{0x0100002F + n: f"F{n}" for n in range(1, 25)}}
PAD = {**{0x30 + n: f"Num{n}" for n in range(10)}, 0x2A: "Num*", 0x2B: "NumPlus", 0x2D: "Num-", 0x2E: "Num.", 0x2C: "Num.",
       0x2F: "Num/"}
# Остальные узнаём по месту: Qt отдаёт букву текущей раскладки, а на русской это «Т» вместо «N»
ROWS = {0x02: "1234567890-=", 0x10: "QWERTYUIOP[]", 0x1E: "ASDFGHJKL;'`", 0x2B: "\\ZXCVBNM,./"}
PLACES = {start + i: KEYS[letter] for start, row in ROWS.items() for i, letter in enumerate(row)} | {0x56: KEYS["<\\"]}


def _code(scan: int) -> int:
    """Код, который Windows даст клавише на этом месте при нынешней раскладке: на немецкой Y и Z стоят наоборот."""
    if not winapi.WINDOWS:
        return PLACES.get(scan, 0)
    return winapi.user32.MapVirtualKeyW(0xE000 | scan & 0xFF if scan & 0x100 else scan, 3)


def from_event(key: int, scan: int, modifiers: int) -> str:
    """Нажатие в окне настроек -> «Ctrl+Alt+N». Пусто, если такое сочетание не подходит."""
    name = PAD.get(key, "") if modifiers & 0x20000000 else ""
    name = name or SPECIAL.get(key, "")
    if not name:
        code = _code(scan)
        if code in HOLD:
            return ""
        name = NAMES.get(code) or f"Key{code}"
    held = [text for text, bit in (("Ctrl", 0x04000000), ("Alt", 0x08000000), ("Shift", 0x02000000),
                                   ("Win", 0x10000000)) if modifiers & bit]
    text = "+".join([*held, name])
    try:
        parse(text)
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
