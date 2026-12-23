"""Немного COM: свой звук Windows отдаёт программам только через него."""

from __future__ import annotations

import ctypes
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from ctypes import wintypes as w
from typing import Any

from ..system.winapi import GUID, WINDOWS, WinError

POINTER = ctypes.c_void_p
MULTITHREADED = 0x0
CHANGED_MODE = 0x80010106  # поток уже работает с COM по-своему, это не мешает
EMPTY, BOOL, WORDS, LONG = 0, 11, 31, 20  # виды значений в PROPVARIANT


def check(code: int, where: str) -> int:
    if code < 0:
        raise WinError(where, code & 0xFFFFFFFF)
    return code


@contextmanager
def apartment() -> Iterator[None]:
    """COM нужно открыть в каждом потоке, который к нему обращается."""
    code = ctypes.windll.ole32.CoInitializeEx(None, MULTITHREADED) & 0xFFFFFFFF
    try:
        yield
    finally:
        if code != CHANGED_MODE:
            ctypes.windll.ole32.CoUninitialize()


def inside(job: Callable[[], Any]) -> Callable[[], Any]:
    """Та же работа, но для потока, который сам COM ещё не открывал."""
    def opened() -> Any:
        with apartment():
            return job()

    return opened


class Method:
    """Метод объекта: номер в его таблице и типы аргументов."""

    def __init__(self, number: int, *types, result=ctypes.c_long) -> None:
        self._number, self._types, self._result, self._kind = number, types, result, None
        self._name = ""

    def __set_name__(self, owner, name: str) -> None:
        self._name = f"{owner.__name__}.{name}"

    def __get__(self, thing, owner=None):
        if thing is None:
            return self
        if self._kind is None:
            self._kind = ctypes.WINFUNCTYPE(self._result, POINTER, *self._types)
        table = ctypes.cast(thing.address, ctypes.POINTER(ctypes.POINTER(POINTER))).contents
        call = self._kind(table[self._number])
        if self._result is not ctypes.c_long:
            return lambda *args: call(thing.address, *args)
        return lambda *args: check(call(thing.address, *args), self._name)


class Thing:
    """Чужой объект. Закрывается сам, когда выходим из with или забываем о нём."""

    IID = ""
    counted = True  # у голосов XAudio2 счётчика ссылок нет

    _ask = Method(0, POINTER, POINTER)
    _release = Method(2, result=ctypes.c_ulong)

    def __init__(self, address: int | None) -> None:
        self.address = address or 0

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:  # noqa: BLE001, S110
            pass

    def __bool__(self) -> bool:
        return bool(self.address)

    def close(self) -> None:
        if self.address and self.counted:
            self._release()
        self.address = 0

    def ask(self, kind: type["Thing"]):
        """Тот же объект с другой стороны."""
        found = POINTER()
        self._ask(ctypes.byref(GUID.of(kind.IID)), ctypes.byref(found))
        return kind(found.value)


def make(ident: str, kind: type[Thing], where: str):
    """Просит Windows создать объект."""
    found = POINTER()
    check(ctypes.windll.ole32.CoCreateInstance(ctypes.byref(GUID.of(ident)), None, 0x17,
                                               ctypes.byref(GUID.of(kind.IID)), ctypes.byref(found)), where)
    return kind(found.value)


def take_text(found: ctypes.c_void_p) -> str:
    """Строка, которую выделила Windows: читаем и сразу освобождаем."""
    if not found.value:
        return ""
    try:
        return ctypes.wstring_at(found.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(found)


class KEY(ctypes.Structure):
    """Имя свойства: номер группы и номер в ней."""

    _fields_ = [("group", GUID), ("number", ctypes.c_uint32)]

    @classmethod
    def of(cls, group: str, number: int) -> "KEY":
        return cls(GUID.of(group), number)


class _VALUE(ctypes.Union):
    _fields_ = [("flag", ctypes.c_short), ("long", ctypes.c_longlong), ("text", ctypes.c_wchar_p),
                ("pointer", POINTER), ("raw", ctypes.c_ubyte * 16)]


class VARIANT(ctypes.Structure):
    """PROPVARIANT: значение вместе с его видом."""

    _anonymous_ = ("value",)
    _fields_ = [("kind", ctypes.c_ushort), ("_1", ctypes.c_ushort), ("_2", ctypes.c_ushort), ("_3", ctypes.c_ushort),
                ("value", _VALUE)]

    @classmethod
    def yes(cls, on: bool) -> "VARIANT":
        out = cls(kind=BOOL)
        out.flag = -1 if on else 0
        return out

    @classmethod
    def words(cls, text: str) -> "VARIANT":
        out = cls(kind=WORDS)
        out.text = text
        return out

    @classmethod
    def number(cls, number: int) -> "VARIANT":
        out = cls(kind=LONG)
        out.long = number
        return out

    def read(self):
        """Значение на языке Python. None, если пусто."""
        if self.kind == WORDS:
            return self.text or ""
        if self.kind == BOOL:
            return bool(self.flag)
        if self.kind in (LONG, 21):
            return self.long
        if self.kind == 19:
            return self.long & 0xFFFFFFFF
        return None

    def clear(self) -> None:
        """Освобождает то, что внутрь положила Windows. Свои значения так не чистим."""
        if WINDOWS:
            ctypes.windll.ole32.PropVariantClear(ctypes.byref(self))
