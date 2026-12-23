"""Зажимает кнопку рации, пока играет звук: многие голосовые чаты без неё микрофон не слушают."""

from __future__ import annotations

import ctypes
from ctypes import c_int32, c_uint16, c_uint32

from ..system import winapi

SCAN, UP, EXTENDED = 0x8, 0x2, 0x1
# клавиши, которые удобно держать для рации. Числа: номер места на клавиатуре
SPOTS = {**{name: 0x10 + i for i, name in enumerate("QWERTYUIOP")}, **{name: 0x1E + i for i, name in enumerate("ASDFGHJKL")},
         **{name: 0x2C + i for i, name in enumerate("ZXCVBNM")}, **{name: 0x02 + i for i, name in enumerate("1234567890")},
         **{f"F{n}": 0x3A + n for n in range(1, 11)}, "F11": 0x57, "F12": 0x58, "CapsLock": 0x3A, "Tab": 0x0F, "`": 0x29,
         "Space": 0x39, "Shift": 0x2A, "Ctrl": 0x1D, "Alt": 0x38, "Num0": 0x52, "Num1": 0x4F, "Num2": 0x50, "Num3": 0x51,
         "Num4": 0x4B, "Num5": 0x4C, "Num6": 0x4D, "Num7": 0x47, "Num8": 0x48, "Num9": 0x49}
NAMES = {spot: name for name, spot in SPOTS.items()}


class _KEY(ctypes.Structure):
    _fields_ = [("code", c_uint16), ("scan", c_uint16), ("flags", c_uint32), ("time", c_uint32), ("extra", ctypes.c_void_p)]


class _MOUSE(ctypes.Structure):
    _fields_ = [("x", c_int32), ("y", c_int32), ("data", c_uint32), ("flags", c_uint32), ("time", c_uint32),
                ("extra", ctypes.c_void_p)]


class _BODY(ctypes.Union):
    _fields_ = [("key", _KEY), ("mouse", _MOUSE)]


class INPUT(ctypes.Structure):
    _fields_ = [("kind", c_uint32), ("body", _BODY)]


def name_of(scan: int) -> str:
    """Клавиша по её месту: от раскладки не зависит. Пусто, если такую не умеем."""
    return NAMES.get(scan, "")


def _send(name: str, flags: int) -> bool:
    event = INPUT(1)
    event.body.key = _KEY(0, SPOTS[name], SCAN | flags, 0, None)
    return bool(winapi.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)))


class Talk:
    """Кнопка рации. Помнит, что зажала, и отпускает только это."""

    def __init__(self) -> None:
        self._held = ""

    def press(self, name: str) -> None:
        if name == self._held:
            return
        self.release()
        if name in SPOTS and _send(name, 0):
            self._held = name

    def release(self) -> None:
        if self._held:
            _send(self._held, UP)
            self._held = ""
