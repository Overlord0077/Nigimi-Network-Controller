"""Зашифрованные вопросы к DNS (DoH). Задаёт их сама Windows, так же, как будет спрашивать потом.

Обычный вопрос идёт открытым текстом на отдельный порт, и некоторые провайдеры и мобильные операторы не пропускают
его мимо своих серверов. Зашифрованный выглядит как открытие обычного сайта. Умеет это только Windows 11.
"""

from __future__ import annotations

import ctypes
import socket
import struct
import sys
import threading
import time
from collections import deque

from ..system import winapi

CAN = winapi.WINDOWS and sys.getwindowsversion().build >= 22000
ENABLE, FALLBACK = 0x2, 0x4  # шифровать; если зашифрованно не вышло, спросить обычным способом
TRIPS = 3
LATER = 9506  # DNS_REQUEST_PENDING: ответ придёт позже
OPTIONS = 0x8 | 0x40 | 0x80 | 0x800 | 0x1000  # мимо памяти Windows, файла hosts и соседей по сети
U32, U64 = ctypes.c_uint32, ctypes.c_uint64


class _SERVER(ctypes.Structure):  # DNS_CUSTOM_SERVER
    _fields_ = [("Type", U32), ("Flags", U64), ("Template", ctypes.c_wchar_p), ("Address", ctypes.c_ubyte * 32)]


class _REQUEST(ctypes.Structure):  # DNS_QUERY_REQUEST3
    _fields_ = [("Version", U32), ("Name", ctypes.c_wchar_p), ("Type", ctypes.c_uint16), ("Options", U64),
                ("Servers", ctypes.c_void_p), ("Interface", U32), ("Callback", ctypes.c_void_p),
                ("Context", ctypes.c_void_p), ("NetworkRequired", ctypes.c_int), ("Network", U32), ("Count", U32),
                ("Custom", ctypes.POINTER(_SERVER))]


class _RESULT(ctypes.Structure):  # DNS_QUERY_RESULT
    _fields_ = [("Version", U32), ("Status", ctypes.c_int32), ("Options", U64), ("Records", ctypes.c_void_p),
                ("Reserved", ctypes.c_void_p)]


class _Question:
    """Один вопрос. Windows пишет ответ прямо в эти структуры из своего потока, поэтому сразу их не выбрасываем."""

    kept: deque[_Question] = deque(maxlen=256)

    def __init__(self, server: str, template: str, name: str) -> None:
        self.good, self.done = False, threading.Event()
        self._api = ctypes.WinDLL("dnsapi")
        self._server = _SERVER(Type=2, Template=template)
        raw = (struct.pack("<HHI", 23, 0, 0) + socket.inet_pton(socket.AF_INET6, server) if ":" in server
               else struct.pack("<HH", 2, 0) + socket.inet_aton(server))
        ctypes.memmove(self._server.Address, raw, len(raw))
        self._result, self._cancel = _RESULT(Version=1), (ctypes.c_byte * 32)()
        self._answer = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.POINTER(_RESULT))(self._answered)
        self._request = _REQUEST(Version=3, Name=name, Type=1, Options=OPTIONS, Count=1, Custom=ctypes.pointer(self._server),
                                 Callback=ctypes.cast(self._answer, ctypes.c_void_p))
        self.kept.append(self)

    def _answered(self, _context, result) -> None:
        records = result.contents.Records
        self.good = result.contents.Status == 0 and bool(records)
        if records:
            self._api.DnsFree(ctypes.c_void_p(records), 1)
        self.done.set()

    def send(self) -> bool:
        return self._api.DnsQueryEx(ctypes.byref(self._request), ctypes.byref(self._result), self._cancel) == LATER

    def cancel(self) -> None:
        self._api.DnsCancelQuery(self._cancel)


def ask(server: str, template: str, name: str, timeout: float = 5.0) -> float:
    """За сколько миллисекунд сервер отвечает на зашифрованный вопрос. -1, если не ответил.

    На такой вопрос Windows соединяется заново, а это три дороги туда и обратно: соединиться, договориться о шифре
    и спросить. Когда сервер стоит в настройках, соединение одно на всех и дорога остаётся одна, её и показываем.
    """
    if not CAN:
        return -1.0
    question, began = _Question(server, template, name), time.perf_counter()
    if not question.send():
        return -1.0
    if not question.done.wait(timeout):
        question.cancel()
        return -1.0
    return (time.perf_counter() - began) * 1000 / TRIPS if question.good else -1.0
