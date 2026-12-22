"""Живая скорость программ: Windows сама сообщает, какой процесс сколько передал.

Источник тот же, что у вкладки «Сеть» в мониторе ресурсов. Чтение включается только
тогда, когда цифры кому-то нужны: открыта страница сети или действует лимит.
"""

from __future__ import annotations

import ctypes
import logging
import struct
import threading
from ctypes import wintypes as w

from ..core import log
from ..system import winapi
from ..system.winapi import GUID, WinError

LOG = log.get("etw")
SESSION_NAME = "NigimiNet"
PROVIDER = "7dd42a49-5329-4832-8dfd-43d979153a88"  # Microsoft-Windows-Kernel-Network
UP, DOWN = 0, 1
U32 = ctypes.c_uint32
# номер события -> направление и признак IPv6
EVENTS = {10: (UP, False), 11: (DOWN, False), 26: (UP, True), 27: (DOWN, True),
          42: (UP, False), 43: (DOWN, False), 58: (UP, True), 59: (DOWN, True)}
_HEAD = struct.Struct("<II")
_LOOPBACK6 = b"\0" * 15 + b"\x01"


class WNODE(ctypes.Structure):
    _fields_ = [("BufferSize", U32), ("ProviderId", U32), ("HistoricalContext", ctypes.c_uint64),
                ("TimeStamp", ctypes.c_int64), ("Guid", GUID), ("ClientContext", U32), ("Flags", U32)]


class PROPERTIES(ctypes.Structure):
    _fields_ = [("Wnode", WNODE)] + [
        (n, U32) for n in ("BufferSize", "MinimumBuffers", "MaximumBuffers", "MaximumFileSize", "LogFileMode",
                               "FlushTimer", "EnableFlags", "AgeLimit", "NumberOfBuffers", "FreeBuffers",
                               "EventsLost", "BuffersWritten", "LogBuffersLost", "RealTimeBuffersLost")
    ] + [("LoggerThreadId", w.HANDLE), ("LogFileNameOffset", U32), ("LoggerNameOffset", U32),
         ("LoggerName", w.WCHAR * 128)]


class LOGFILE(ctypes.Structure):
    _fields_ = [
        ("LogFileName", w.LPWSTR), ("LoggerName", w.LPWSTR), ("CurrentTime", ctypes.c_int64),
        ("BuffersRead", U32), ("ProcessTraceMode", U32),
        ("CurrentEvent", ctypes.c_uint64 * 11), ("LogfileHeader", ctypes.c_uint64 * 35),
        ("BufferCallback", ctypes.c_void_p), ("BufferSize", U32), ("Filled", U32), ("EventsLost", U32),
        ("EventRecordCallback", ctypes.c_void_p), ("IsKernelTrace", U32), ("Context", ctypes.c_void_p),
    ]


def _properties() -> PROPERTIES:
    props = PROPERTIES()
    props.Wnode.BufferSize = ctypes.sizeof(props)
    props.Wnode.Flags = 0x20000  # WNODE_FLAG_TRACED_GUID
    props.Wnode.ClientContext = 1
    props.BufferSize = 64
    props.MinimumBuffers = 8
    props.MaximumBuffers = 64
    props.LogFileMode = 0x100  # в реальном времени, без файла
    props.FlushTimer = 1
    props.LoggerNameOffset = PROPERTIES.LoggerName.offset
    return props


class NetTrace:
    """Считает байты по процессам, пока запущен."""

    def __init__(self, on_pid=None, session: str = SESSION_NAME, peers: bool = False) -> None:
        """peers: запоминать ещё и адреса, с которыми разговаривает каждый процесс."""
        # имя процесса узнаём сразу: короткоживущая программа может закрыться раньше, чем мы посчитаем
        self._on_pid = on_pid or (lambda pid: None)
        self._name = session
        self.peers: dict[tuple[int, bool, bytes, bytes], int] | None = {} if peers else None
        self._acc: tuple[dict[int, int], dict[int, int]] = ({}, {})
        self.seen = 0
        self._failed = False
        self._session = ctypes.c_uint64()
        self._trace = ctypes.c_uint64()
        self._thread: threading.Thread | None = None
        self._callback = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _on_event(self, record: int) -> None:
        self.seen += 1
        try:
            self._count(record)
        except Exception:  # noqa: BLE001
            if not self._failed:
                self._failed = True
                LOG.exception("Событие не разобралось")

    def _count(self, record: int) -> None:
        raw = ctypes.string_at(record, 112)
        kind = EVENTS.get(raw[40] | raw[41] << 8)
        if kind is None:
            return
        way, six = kind
        body = ctypes.string_at(int.from_bytes(raw[96:104], "little"), 24)
        if (body[8:24] == _LOOPBACK6) if six else (body[8] == 127):
            return
        pid, size = _HEAD.unpack_from(body)
        acc = self._acc[way]
        if pid in acc:
            acc[pid] += size
        else:
            acc[pid] = size
            self._on_pid(pid)
        if self.peers is not None and not six:
            pair = pid, raw[40] in (42, 43), body[8:12], body[12:16]
            self.peers[pair] = self.peers.get(pair, 0) + size

    def start(self) -> None:
        if self.running:
            return
        api = winapi.advapi32
        api.StartTraceW.argtypes = [ctypes.POINTER(ctypes.c_uint64), w.LPCWSTR, ctypes.c_void_p]
        api.ControlTraceW.argtypes = [ctypes.c_uint64, w.LPCWSTR, ctypes.c_void_p, U32]
        api.EnableTraceEx2.argtypes = [ctypes.c_uint64, ctypes.POINTER(GUID), U32, ctypes.c_ubyte,
                                       ctypes.c_uint64, ctypes.c_uint64, U32, ctypes.c_void_p]
        api.OpenTraceW.argtypes = [ctypes.POINTER(LOGFILE)]
        api.OpenTraceW.restype = ctypes.c_uint64
        api.ProcessTrace.argtypes = [ctypes.POINTER(ctypes.c_uint64), U32, ctypes.c_void_p, ctypes.c_void_p]
        api.CloseTrace.argtypes = [ctypes.c_uint64]

        api.ControlTraceW(0, self._name, ctypes.byref(_properties()), 1)  # остаток после сбоя
        session = ctypes.c_uint64()
        code = api.StartTraceW(ctypes.byref(session), self._name, ctypes.byref(_properties()))
        if code:
            raise WinError("Счётчик скорости не запустился", code)
        self._session = session
        code = api.EnableTraceEx2(session, ctypes.byref(GUID.of(PROVIDER)), 1, 4, 0x30, 0, 0, None)
        if code:
            self._stop_session()
            raise WinError("Счётчик скорости не включился", code)

        kind = ctypes.WINFUNCTYPE(None, ctypes.c_void_p)
        self._callback = kind(self._on_event)
        logfile = LOGFILE()
        logfile.LoggerName = self._name
        logfile.ProcessTraceMode = 0x100 | 0x10000000  # в реальном времени, новый формат записей
        logfile.EventRecordCallback = ctypes.cast(self._callback, ctypes.c_void_p)
        trace = api.OpenTraceW(ctypes.byref(logfile))
        if trace in (0xFFFFFFFFFFFFFFFF, 0xFFFFFFFF):
            code = ctypes.get_last_error()
            self._stop_session()
            raise WinError("Счётчик скорости не открылся", code)
        self._trace = ctypes.c_uint64(trace)
        self._thread = threading.Thread(target=self._pump, name="etw", daemon=True)
        self._thread.start()

    def _pump(self) -> None:
        code = winapi.advapi32.ProcessTrace(ctypes.byref(self._trace), 1, None, None)
        LOG.log(logging.INFO if code in (0, 1223) else logging.WARNING, "Счётчик скорости закончил, код %s", code)

    def _stop_session(self) -> None:
        winapi.advapi32.ControlTraceW(self._session, None, ctypes.byref(_properties()), 1)
        self._session = ctypes.c_uint64()

    def flush(self) -> None:
        """Просит Windows отдать накопленные события сейчас, а не когда заполнится буфер."""
        if self.running:
            winapi.advapi32.ControlTraceW(self._session, None, ctypes.byref(_properties()), 3)

    def take(self) -> tuple[dict[int, int], dict[int, int]]:
        """Забирает накопленное: (отдано по PID, получено по PID)."""
        taken, self._acc = self._acc, ({}, {})
        return taken

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stop_session()
        winapi.advapi32.CloseTrace(self._trace)
        self._thread.join(3)
        self._thread = None
        self._callback = None
        self._acc = ({}, {})
