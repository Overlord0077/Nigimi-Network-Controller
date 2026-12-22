"""Планы питания. Ищем по коду плана, а не по названию: на русской Windows названия другие."""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w

from . import winapi
from .winapi import GUID, WinError

BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"
HIGH = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
ULTIMATE = "e9a42b02-d5df-448d-aa00-03f14749eb61"  # заготовка, на домашней Windows скрыта
OURS = "6e696769-6d69-4e47-9d01-706f77657201"
OVERLAY_BEST = "ded574b5-45a0-4f42-8737-46345c09c238"
OVERLAY_NONE = "00000000-0000-0000-0000-000000000000"
NAME = "Nigimi Max"


def _api():
    lib = ctypes.WinDLL("powrprof")
    lib.PowerGetActiveScheme.argtypes = [w.HANDLE, ctypes.POINTER(ctypes.POINTER(GUID))]
    lib.PowerSetActiveScheme.argtypes = [w.HANDLE, ctypes.POINTER(GUID)]
    lib.PowerEnumerate.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.c_void_p,
                                   ctypes.POINTER(w.DWORD)]
    lib.PowerDuplicateScheme.argtypes = [w.HANDLE, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.POINTER(GUID))]
    lib.PowerDeleteScheme.argtypes = [w.HANDLE, ctypes.POINTER(GUID)]
    lib.PowerWriteFriendlyName.argtypes = [w.HANDLE, ctypes.POINTER(GUID), ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.c_wchar_p, w.DWORD]
    lib.PowerReadFriendlyName.argtypes = [w.HANDLE, ctypes.POINTER(GUID), ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.c_void_p, ctypes.POINTER(w.DWORD)]
    return lib


def active() -> str:
    pointer = ctypes.POINTER(GUID)()
    code = _api().PowerGetActiveScheme(None, ctypes.byref(pointer))
    if code:
        raise WinError("План питания не прочитался", code)
    try:
        return str(pointer.contents)
    finally:
        winapi.kernel32.LocalFree(pointer)


def schemes() -> list[str]:
    lib, out = _api(), []
    while True:
        guid, size = GUID(), w.DWORD(16)
        if lib.PowerEnumerate(None, None, None, 16, len(out), ctypes.byref(guid), ctypes.byref(size)):
            return out
        out.append(str(guid))


def name(scheme: str) -> str:
    lib, size = _api(), w.DWORD(0)
    guid = GUID.of(scheme)
    lib.PowerReadFriendlyName(None, ctypes.byref(guid), None, None, None, ctypes.byref(size))
    if not size.value:
        return ""
    buf = ctypes.create_string_buffer(size.value)
    if lib.PowerReadFriendlyName(None, ctypes.byref(guid), None, None, buf, ctypes.byref(size)):
        return ""
    return buf.raw.decode("utf-16-le").rstrip("\0")


def fold(rows: list[dict]) -> list[dict]:
    """Одноимённые планы показываем одной кнопкой: оптимизаторы плодят их десятками. Включённый важнее."""
    out: dict[str, dict] = {}
    for row in rows:
        name = row["name"] or row["key"]
        if name not in out or row["current"]:
            out[name] = {**row, "name": name}
    return list(out.values())


def activate(scheme: str) -> None:
    code = _api().PowerSetActiveScheme(None, ctypes.byref(GUID.of(scheme)))
    if code:
        raise WinError("План питания не включился", code)
    if active() != scheme:
        raise OSError("Windows приняла план питания, но не переключилась на него")


def _make_ultimate() -> bool:
    lib = _api()
    target = GUID.of(OURS)
    pointer = ctypes.pointer(target)
    if lib.PowerDuplicateScheme(None, ctypes.byref(GUID.of(ULTIMATE)), ctypes.byref(pointer)):
        return False
    text = NAME + "\0"
    lib.PowerWriteFriendlyName(None, ctypes.byref(target), None, None, text, len(text) * 2)
    return OURS in schemes()


def overlay() -> str:
    """Режим питания Windows 11 (ползунок «Лучшая производительность»)."""
    guid = GUID()
    lib = ctypes.WinDLL("powrprof")
    if lib.PowerGetEffectiveOverlayScheme(ctypes.byref(guid)):
        return ""
    return str(guid)


def set_overlay(value: str) -> None:
    code = ctypes.WinDLL("powrprof").PowerSetActiveOverlayScheme(GUID.of(value))
    if code:
        raise WinError("Режим питания не включился", code)


def boost() -> str:
    """Включает самый быстрый доступный план. Возвращает его код."""
    known = schemes()
    if ULTIMATE in known:
        target = ULTIMATE
    elif OURS in known or _make_ultimate():
        target = OURS
    elif HIGH in known:
        target = HIGH
    else:
        # на части ноутбуков планов нет, там есть только ползунок режима
        set_overlay(OVERLAY_BEST)
        return OVERLAY_BEST
    activate(target)
    return target


def restore(before: dict) -> None:
    scheme, mode = before.get("scheme"), before.get("overlay")
    if scheme:
        activate(scheme if scheme in schemes() else BALANCED)
    if mode and mode != overlay():
        set_overlay(mode)


def snapshot() -> dict:
    return {"scheme": active(), "overlay": overlay()}


def remove_ours() -> None:
    """Удаляет созданный нами план (при откате и удалении программы)."""
    if OURS not in schemes():
        return
    if active() == OURS:
        activate(BALANCED if BALANCED in schemes() else HIGH)
    _api().PowerDeleteScheme(None, ctypes.byref(GUID.of(OURS)))
