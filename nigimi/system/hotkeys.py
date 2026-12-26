"""Горячие клавиши, которые работают поверх игр и других окон.

Каждое нажатие ловим двумя способами. RegisterHotKey забирает сочетание себе, чтобы оно не досталось другим программам.
Но игра может попросить Windows такие сочетания не разбирать, пока она впереди (RIDEV_NOHOTKEYS), и ещё Windows не узнаёт
сочетание, если в игре зажат лишний Shift. Поэтому рядом слушаем саму клавиатуру через Raw Input: её слышно всегда,
в игру это не вмешивается и ввод не замедляет.
"""

from __future__ import annotations

import ctypes
import queue
import threading
import time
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
WM_HOTKEY, WM_INPUT, WM_APP = 0x0312, 0x00FF, 0x8000
ANY = frozenset(CODES.values())  # пока открыто меню звуков, годится что угодно
# этими пишут и ходят по тексту: без Ctrl, Alt, Shift или Win такая клавиша перестала бы работать во всех программах
WRITING = {code for name, code in KEYS.items() if len(name) == 1} | {
    KEYS[name] for name in ("<\\", "Space", "Enter", "Tab", "Backspace", "Delete", "Esc", "CapsLock", "NumLock", "Left", "Up",
                            "Right", "Down")}
ALONE = ANY - WRITING
HOLD = {0, 1, 2, 4, 5, 6, 0x10, 0x11, 0x12, 0x5B, 0x5C, *range(0xA0, 0xA6), 0xE5, 0xE7, 0xFF}  # Shift и прочие, мышь, пустые коды
HELD = {0x10: MODS["shift"], 0xA0: MODS["shift"], 0xA1: MODS["shift"], 0x11: MODS["ctrl"], 0xA2: MODS["ctrl"], 0xA3: MODS["ctrl"],
        0x12: MODS["alt"], 0xA4: MODS["alt"], 0xA5: MODS["alt"], 0x5B: MODS["win"], 0x5C: MODS["win"]}
# цифры справа клавиатура сама называет стрелками, разобрать их можно по месту
PAD_CODES = dict(zip((0x52, 0x4F, 0x50, 0x51, 0x4B, 0x4C, 0x4D, 0x47, 0x48, 0x49, 0x53), (*range(0x60, 0x6A), 0x6E)))
REPEAT = 1.2  # зажатая клавиша повторяется чаще. Молчала дольше: это новое нажатие, а отпускание мы не увидели
FRESH = 2.0  # столько верим своей памяти о зажатом Ctrl, дальше только Windows
ECHO = 1.0  # об одном нажатии узнаём дважды, второй раз приходит не позже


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


class Chords:
    """Узнаёт сочетания по отдельным нажатиям клавиатуры."""

    def __init__(self) -> None:
        self.wanted: dict[tuple[int, int], str] = {}  # (модификаторы, код клавиши) -> действие
        self._down: dict[int, float] = {}
        self._mods: dict[int, float] = {}

    def key(self, code: int, up: bool, now: float, held: int = 0, loose: bool = False) -> str:
        """Клавишу нажали или отпустили. Возвращает действие или пустую строку.

        held: какие из Ctrl, Alt, Shift и Win зажаты, по словам Windows. loose: лишние из них не мешают. Это для игр:
        там Shift и Ctrl держат, пока бегут и крадутся.
        """
        if bit := HELD.get(code):
            if up:
                self._mods.pop(bit, None)
            else:
                self._mods[bit] = now
            return ""
        if up:
            self._down.pop(code, None)
            return ""
        again = now - self._down.get(code, -REPEAT) < REPEAT
        self._down[code] = now
        if again:
            return ""
        for bit, since in self._mods.items():
            if now - since < FRESH:
                held |= bit
        if name := self.wanted.get((held, code)):
            return name
        close = [(mods.bit_count(), name) for (mods, wanted), name in self.wanted.items() if wanted == code and mods & held == mods]
        return max(close, default=(0, ""))[1] if loose else ""


class _DEVICE(ctypes.Structure):
    _fields_ = [("page", w.USHORT), ("usage", w.USHORT), ("flags", w.DWORD), ("target", w.HWND)]


class _HEADER(ctypes.Structure):
    _fields_ = [("kind", w.DWORD), ("size", w.DWORD), ("device", w.HANDLE), ("param", w.WPARAM)]


class _EVENT(ctypes.Structure):
    _fields_ = [("header", _HEADER), ("scan", w.USHORT), ("flags", w.USHORT), ("reserved", w.USHORT), ("code", w.USHORT),
                ("message", w.UINT), ("extra", w.ULONG), ("spare", ctypes.c_ubyte * 16)]


class Hotkeys:
    """Свой поток с очередью сообщений Windows: клавиши ловятся, даже когда окно спрятано."""

    def __init__(self, on_press: Callable[[str], None], loose: Callable[[], bool] = lambda: False) -> None:
        """loose: впереди игра, и лишний зажатый Shift сочетанию не помеха."""
        self._on_press, self._loose = on_press, loose
        self._tasks: queue.Queue = queue.Queue()
        self._names: dict[int, str] = {}
        self._chords = Chords()
        self._fired: dict[tuple[str, bool], float] = {}
        self._ready = threading.Event()
        self._thread_id = 0
        self._thread = threading.Thread(target=self._loop, name="hotkeys", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def set(self, wanted: dict[str, str], alone: dict[str, frozenset[int]] | None = None) -> dict[str, str]:
        """wanted: имя действия -> сочетание. Возвращает по именам, что не так.

        bad: так нельзя. twice: сочетание уже отдано другому нашему действию. taken: им пользуется ещё одна программа,
        поэтому сработают оба действия, и наше, и чужое.
        """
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
        self._chords.wanted.clear()
        for number, (name, text) in enumerate(wanted.items(), start=1):
            if not text:
                continue
            try:
                mods, code = parse(text, alone.get(name, ALONE))
            except ValueError as exc:
                LOG.info("Сочетание %s: %s", text, exc)
                errors[name] = "bad"
                continue
            if (mods, code) in self._chords.wanted:
                errors[name] = "twice"
                continue
            self._chords.wanted[mods, code] = name
            if user32.RegisterHotKey(None, number, mods | 0x4000, code):
                self._names[number] = name
            else:
                errors[name] = "taken"

    # --- сама клавиатура ----------------------------------------------------------------------------

    @staticmethod
    def _listen(window: int | None) -> bool:
        """Просит Windows присылать нажатия, даже когда впереди другая программа. None: больше не надо."""
        in_background, no_more = 0x100, 0x1
        keyboard = _DEVICE(1, 6, in_background if window else no_more, window)
        return bool(winapi.user32.RegisterRawInputDevices(ctypes.byref(keyboard), 1, ctypes.sizeof(_DEVICE)))

    def _heard(self, message: w.MSG) -> str:
        user32, event = winapi.user32, _EVENT()
        size = w.UINT(ctypes.sizeof(event))
        read = user32.GetRawInputData(ctypes.c_void_p(message.lParam), 0x10000003, ctypes.byref(event), ctypes.byref(size),
                                      ctypes.sizeof(_HEADER))
        if read <= 0 or event.header.kind != 1 or event.code in (0, 0xFF):
            return ""
        released, extended = bool(event.flags & 1), event.flags & 2
        code = event.code if extended else PAD_CODES.get(event.scan, event.code)
        held = 0
        if not released and code not in HELD:
            for key in (0x10, 0x11, 0x12, 0x5B, 0x5C):
                if user32.GetAsyncKeyState(key) & 0x8000:
                    held |= HELD[key]
        return self._chords.key(code, released, time.monotonic(), held, self._loose())

    def _fire(self, name: str, straight: bool) -> None:
        """straight: услышали саму клавиатуру, а не ответ Windows. Второй раз об одном нажатии молчим."""
        now = time.monotonic()
        if now - self._fired.pop((name, not straight), -ECHO) < ECHO:
            return
        self._fired[name, straight] = now
        self._on_press(name)

    def _loop(self) -> None:
        user32 = winapi.user32
        user32.CreateWindowExW.restype = w.HWND
        message = w.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # создаёт очередь сообщений
        self._thread_id = winapi.kernel32.GetCurrentThreadId()
        only_messages = w.HWND(-3)
        window = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, only_messages, None, None, None)
        if not window or not self._listen(window):
            LOG.warning("Клавиатуру напрямую не слышно, остаются обычные сочетания Windows")
        self._ready.set()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_INPUT:
                if name := self._heard(message):
                    self._fire(name, True)
                user32.DispatchMessageW(ctypes.byref(message))  # Windows сама уберёт за собой прочитанное
            elif message.message == WM_HOTKEY:
                if name := self._names.get(message.wParam):
                    self._fire(name, False)
            elif message.message == WM_APP:
                while not self._tasks.empty():
                    wanted, alone, errors, done = self._tasks.get()
                    self._register(wanted, alone, errors)
                    done.set()
        for number in self._names:
            user32.UnregisterHotKey(None, number)
        self._listen(None)
        user32.DestroyWindow(w.HWND(window))
