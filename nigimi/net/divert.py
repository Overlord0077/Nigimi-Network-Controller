"""Связь с WinDivert 2.2: драйвер, который отдаёт программе пакеты и принимает их обратно."""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes as w

from ..core import paths
from ..system import winapi
from ..system.winapi import WinError

LAYER_NETWORK, LAYER_FLOW, LAYER_SOCKET, LAYER_REFLECT = 0, 2, 3, 4
FLAG_SNIFF, FLAG_RECV_ONLY, FLAG_SEND_ONLY, FLAG_NO_INSTALL = 0x1, 0x4, 0x8, 0x10
SHUTDOWN_RECV, SHUTDOWN_BOTH = 1, 3
PARAM_QUEUE_LENGTH, PARAM_QUEUE_TIME, PARAM_QUEUE_SIZE = 0, 1, 2
ERROR_NO_DATA = 232
BATCH = 128
ADDRESS_SIZE = 80
EVENT_REFLECT_OPEN = 8


class DATA_SOCKET(ctypes.Structure):
    _fields_ = [
        ("Endpoint", ctypes.c_uint64), ("ParentEndpoint", ctypes.c_uint64), ("ProcessId", ctypes.c_uint32),
        ("LocalAddr", ctypes.c_uint32 * 4), ("RemoteAddr", ctypes.c_uint32 * 4), ("LocalPort", ctypes.c_uint16),
        ("RemotePort", ctypes.c_uint16), ("Protocol", ctypes.c_uint8),
    ]


class DATA_REFLECT(ctypes.Structure):
    _fields_ = [
        ("Timestamp", ctypes.c_int64), ("ProcessId", ctypes.c_uint32), ("Layer", ctypes.c_uint32),
        ("Flags", ctypes.c_uint64), ("Priority", ctypes.c_int16),
    ]


class _DATA(ctypes.Union):
    _fields_ = [("Socket", DATA_SOCKET), ("Reflect", DATA_REFLECT), ("Reserved", ctypes.c_uint8 * 64)]


class ADDRESS(ctypes.Structure):
    _fields_ = [
        ("Timestamp", ctypes.c_int64), ("Layer", ctypes.c_uint8), ("Event", ctypes.c_uint8),
        ("Flags", ctypes.c_uint8), ("Reserved1", ctypes.c_uint8), ("Reserved2", ctypes.c_uint32), ("data", _DATA),
    ]

    @property
    def outbound(self) -> bool:
        return bool(self.Flags & 0x02)


OUTBOUND_BIT, TCP_SUM_BIT = 0x02, 0x40  # наружу, сумма TCP верна
FLAGS_OFFSET = 10
_dll = None


def dll():
    global _dll
    if _dll is None:
        path = paths.bin_dir() / "WinDivert.dll"
        if not path.exists():
            raise FileNotFoundError(f"Нет файла {path}")
        lib = ctypes.WinDLL(str(path), use_last_error=True)
        lib.WinDivertOpen.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int16, ctypes.c_uint64]
        lib.WinDivertOpen.restype = w.HANDLE
        lib.WinDivertRecvEx.argtypes = [w.HANDLE, ctypes.c_void_p, w.UINT, ctypes.POINTER(w.UINT), ctypes.c_uint64,
                                        ctypes.c_void_p, ctypes.POINTER(w.UINT), ctypes.c_void_p]
        lib.WinDivertSendEx.argtypes = [w.HANDLE, ctypes.c_void_p, w.UINT, ctypes.POINTER(w.UINT), ctypes.c_uint64,
                                        ctypes.c_void_p, w.UINT, ctypes.c_void_p]
        lib.WinDivertShutdown.argtypes = [w.HANDLE, ctypes.c_int]
        lib.WinDivertClose.argtypes = [w.HANDLE]
        lib.WinDivertSetParam.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_uint64]
        lib.WinDivertHelperCompileFilter.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, w.UINT,
                                                     ctypes.POINTER(ctypes.c_char_p), ctypes.POINTER(w.UINT)]
        for name in ("RecvEx", "SendEx", "Shutdown", "Close", "SetParam", "HelperCompileFilter"):
            getattr(lib, f"WinDivert{name}").restype = w.BOOL
        _dll = lib
    return _dll


def check_filter(text: str, layer: int = LAYER_NETWORK) -> str:
    """Пустая строка, если фильтр верный, иначе текст ошибки."""
    err, pos = ctypes.c_char_p(), w.UINT()
    if dll().WinDivertHelperCompileFilter(text.encode(), layer, None, 0, ctypes.byref(err), ctypes.byref(pos)):
        return ""
    return f"{(err.value or b'').decode()} (позиция {pos.value})"


class Handle:
    """Один открытый канал драйвера."""

    def __init__(self, text: str, layer: int, priority: int, flags: int = 0):
        self._lib = dll()
        raw = self._lib.WinDivertOpen(text.encode(), layer, priority, flags)
        if raw in (None, winapi.INVALID_HANDLE):
            code = ctypes.get_last_error()
            detail = check_filter(text, layer) if code == 87 else ""
            raise WinError(f"WinDivert не открылся {detail}".strip(), code)
        self.raw = raw
        self.closed = False

    def tune(self, length: int, time_ms: int, size: int) -> None:
        self._lib.WinDivertSetParam(self.raw, PARAM_QUEUE_LENGTH, length)
        self._lib.WinDivertSetParam(self.raw, PARAM_QUEUE_TIME, time_ms)
        self._lib.WinDivertSetParam(self.raw, PARAM_QUEUE_SIZE, size)

    def shutdown(self, how: int = SHUTDOWN_RECV) -> None:
        if not self.closed:
            self._lib.WinDivertShutdown(self.raw, how)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self._lib.WinDivertClose(self.raw)


# --- служба драйвера ------------------------------------------------------------------

class SERVICE_STATUS(ctypes.Structure):
    _fields_ = [(n, w.DWORD) for n in ("Type", "State", "Accepted", "ExitCode", "SpecificExitCode", "CheckPoint", "WaitHint")]


def _service(access: int):
    api = winapi.advapi32
    api.OpenSCManagerW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.DWORD]
    api.OpenSCManagerW.restype = w.HANDLE
    api.OpenServiceW.argtypes = [w.HANDLE, w.LPCWSTR, w.DWORD]
    api.OpenServiceW.restype = w.HANDLE
    api.CloseServiceHandle.argtypes = [w.HANDLE]
    api.QueryServiceStatus.argtypes = [w.HANDLE, ctypes.POINTER(SERVICE_STATUS)]
    api.ControlService.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(SERVICE_STATUS)]
    manager = api.OpenSCManagerW(None, None, 0x1)
    if not manager:
        return None, None
    return manager, api.OpenServiceW(manager, "WinDivert", access)


def driver_running() -> bool:
    """Загружен ли драйвер WinDivert прямо сейчас (нами или другой программой)."""
    if not winapi.WINDOWS:
        return False
    manager, service = _service(0x4)
    try:
        if not service:
            return False
        status = SERVICE_STATUS()
        winapi.advapi32.QueryServiceStatus(service, ctypes.byref(status))
        return status.State not in (0, 1)
    finally:
        for handle in (service, manager):
            if handle:
                winapi.advapi32.CloseServiceHandle(handle)


def other_users() -> set[int]:
    """PID чужих программ, которые сейчас держат WinDivert (например, zapret или GoodbyeDPI)."""
    found: set[int] = set()
    try:
        handle = Handle("true", LAYER_REFLECT, 0, FLAG_SNIFF | FLAG_RECV_ONLY | FLAG_NO_INSTALL)
    except (WinError, OSError):
        return found
    try:
        handle.shutdown(SHUTDOWN_RECV)  # отдаст то, что уже есть, и закончит
        me = os.getpid()
        addr = ADDRESS()
        while True:
            size, got = w.UINT(ADDRESS_SIZE), w.UINT()
            if not handle._lib.WinDivertRecvEx(handle.raw, None, 0, ctypes.byref(got), 0, ctypes.byref(addr),
                                               ctypes.byref(size), None):
                break
            pid = addr.data.Reflect.ProcessId
            if pid != me:
                if addr.Event == EVENT_REFLECT_OPEN:
                    found.add(pid)
                else:
                    found.discard(pid)
    finally:
        handle.close()
    return found


def unload_driver() -> bool:
    """Выгружает драйвер, если им больше никто не пользуется. True, если он выгружен."""
    if not driver_running():
        return True
    if other_users():
        return False
    manager, service = _service(0x4 | 0x20)
    try:
        if service:
            status = SERVICE_STATUS()
            winapi.advapi32.ControlService(service, 1, ctypes.byref(status))
    finally:
        for handle in (service, manager):
            if handle:
                winapi.advapi32.CloseServiceHandle(handle)
    return not driver_running()
