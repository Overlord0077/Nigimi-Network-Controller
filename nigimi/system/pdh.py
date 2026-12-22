"""Счётчики Windows: те же, что в диспетчере задач и мониторе ресурсов."""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w

DOUBLE = 0x200
GOOD = (0, 1)  # свежее значение


class _VALUE(ctypes.Structure):
    _fields_ = [("status", ctypes.c_uint32), ("value", ctypes.c_double)]


class _ITEM(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar_p), ("value", _VALUE)]


class Query:
    """Набор счётчиков, которые читаются одним запросом."""

    def __init__(self) -> None:
        self._api = ctypes.WinDLL("pdh")
        self._api.PdhAddEnglishCounterW.argtypes = [w.HANDLE, w.LPCWSTR, ctypes.c_size_t, ctypes.c_void_p]
        self._query = w.HANDLE()
        if self._api.PdhOpenQueryW(None, 0, ctypes.byref(self._query)):
            raise OSError("счётчики Windows не открылись")

    def add(self, path: str) -> w.HANDLE | None:
        """path по-английски, даже если Windows русская. None, если такого счётчика нет."""
        counter = w.HANDLE()
        if self._api.PdhAddEnglishCounterW(self._query, path, 0, ctypes.byref(counter)):
            return None
        return counter

    def collect(self) -> None:
        self._api.PdhCollectQueryData(self._query)

    def values(self, counter: w.HANDLE | None) -> list[tuple[str, float]]:
        """Значения всех экземпляров счётчика со звёздочкой в пути."""
        if counter is None:
            return []
        size, count = w.DWORD(0), w.DWORD(0)
        read = self._api.PdhGetFormattedCounterArrayW
        read(counter, DOUBLE, ctypes.byref(size), ctypes.byref(count), None)
        if not size.value:
            return []
        buf = ctypes.create_string_buffer(size.value)
        if read(counter, DOUBLE, ctypes.byref(size), ctypes.byref(count), buf):
            return []
        return [(item.name or "", item.value.value)
                for item in ctypes.cast(buf, ctypes.POINTER(_ITEM * count.value)).contents if item.value.status in GOOD]

    def close(self) -> None:
        self._api.PdhCloseQuery(self._query)
