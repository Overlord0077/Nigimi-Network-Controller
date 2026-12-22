"""Службы Windows: приостановить на время игры и запустить обратно."""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes as w

from . import winapi
from .winapi import WinError

STOPPED, START_PENDING, STOP_PENDING, RUNNING = 1, 2, 3, 4
QUERY, START, STOP = 0x4, 0x10, 0x20


class STATUS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint32) for n in
                ("Type", "State", "Accepted", "ExitCode", "SpecificExitCode", "CheckPoint", "WaitHint")]


class _Service:
    def __init__(self, name: str, access: int) -> None:
        api = winapi.advapi32
        api.OpenSCManagerW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.DWORD]
        api.OpenSCManagerW.restype = w.HANDLE
        api.OpenServiceW.argtypes = [w.HANDLE, w.LPCWSTR, w.DWORD]
        api.OpenServiceW.restype = w.HANDLE
        api.CloseServiceHandle.argtypes = [w.HANDLE]
        api.QueryServiceStatus.argtypes = [w.HANDLE, ctypes.c_void_p]
        api.ControlService.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p]
        api.StartServiceW.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p]
        self.name = name
        self._manager = api.OpenSCManagerW(None, None, 0x1)
        self._handle = api.OpenServiceW(self._manager, name, access) if self._manager else None
        if not self._handle:
            code = ctypes.get_last_error()
            self.close()
            raise WinError(f"Служба {name}", code)

    def __enter__(self) -> "_Service":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def close(self) -> None:
        for handle in (getattr(self, "_handle", None), self._manager):
            if handle:
                winapi.advapi32.CloseServiceHandle(handle)

    def state(self) -> int:
        status = STATUS()
        if not winapi.advapi32.QueryServiceStatus(self._handle, ctypes.byref(status)):
            raise WinError(f"Служба {self.name}", ctypes.get_last_error())
        return status.State

    def wait(self, wanted: int, seconds: float) -> bool:
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            if self.state() == wanted:
                return True
            time.sleep(0.1)
        return self.state() == wanted

    def stop(self) -> None:
        if not winapi.advapi32.ControlService(self._handle, 1, ctypes.byref(STATUS())):
            code = ctypes.get_last_error()
            if code != 1062:  # уже остановлена
                raise WinError(f"Служба {self.name} не остановилась", code)

    def start(self) -> None:
        if not winapi.advapi32.StartServiceW(self._handle, 0, None):
            code = ctypes.get_last_error()
            if code != 1056:  # уже работает
                raise WinError(f"Служба {self.name} не запустилась", code)


def running(name: str) -> bool:
    try:
        with _Service(name, QUERY) as service:
            return service.state() in (RUNNING, START_PENDING)
    except OSError:
        return False


def stop(name: str, seconds: float = 12) -> bool:
    """Останавливает службу. True, если она действительно остановилась."""
    with _Service(name, QUERY | STOP) as service:
        if service.state() == STOPPED:
            return True
        service.stop()
        return service.wait(STOPPED, seconds)


def nudge(name: str) -> bool:
    """Просит работающую службу остановиться и не ждёт ответа. True, если просьба отправлена."""
    try:
        with _Service(name, QUERY | STOP) as service:
            if service.state() not in (RUNNING, START_PENDING):
                return False
            service.stop()
            return True
    except OSError:
        return False


def start(name: str, seconds: float = 12) -> bool:
    with _Service(name, QUERY | START) as service:
        if service.state() == RUNNING:
            return True
        service.start()
        return service.wait(RUNNING, seconds)


def restart(name: str) -> bool:
    return stop(name) and start(name)
