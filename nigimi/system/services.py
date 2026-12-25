"""Службы Windows: приостановить на время игры и запустить обратно."""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes as w

from ..core import log
from . import winapi
from .winapi import WinError

LOG = log.get("services")
STOPPED, START_PENDING, STOP_PENDING, RUNNING = 1, 2, 3, 4
QUERY, START, STOP = 0x4, 0x10, 0x20
STATUS_CHANGE, NOW_RUNNING = 2, 0x8  # о чём просим сообщать и как выглядит «служба заработала»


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

    @property
    def handle(self) -> int:
        return self._handle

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


def title(name: str) -> str:
    """Название службы на языке Windows: «Служба кэша шрифтов Windows» вместо FontCache."""
    api = winapi.advapi32
    api.OpenSCManagerW.restype = w.HANDLE
    api.GetServiceDisplayNameW.argtypes = [w.HANDLE, w.LPCWSTR, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    api.CloseServiceHandle.argtypes = [w.HANDLE]
    manager = api.OpenSCManagerW(None, None, 0x1)
    text, size = ctypes.create_unicode_buffer(256), w.DWORD(256)
    known = api.GetServiceDisplayNameW(manager, name, text, ctypes.byref(size))
    api.CloseServiceHandle(manager)
    return text.value if known else name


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


class Keeper:
    """Держит службы остановленными, пока идёт игра.

    Windows сама сообщает, что служба заработала, поэтому останавливаем её сразу, а не при следующем
    осмотре. После QUICK раз подряд уже не чаще раза в PAUSE секунд: если кто-то упорно её будит,
    бесконечный спор отнял бы у игры больше, чем сама служба.
    """

    QUICK, PAUSE = 5, 3.0

    def __init__(self, names: tuple[str, ...]) -> None:
        self.names = names
        self.woken = 0  # сколько раз их пытались запустить
        self._bell = threading.Event()
        self._over = False
        self._ears: list[tuple[_Service, ctypes.c_void_p]] = []
        self._listen()
        self._thread = threading.Thread(target=self._work, name="services", daemon=True)
        self._thread.start()

    def _listen(self) -> None:
        """Без сообщений Windows тоже работает, просто замечает службу на пару секунд позже."""
        try:
            self._api = ctypes.WinDLL("sechost")
            subscribe = self._api.SubscribeServiceChangeNotifications
        except (OSError, AttributeError) as exc:
            LOG.info("Сообщений о службах не будет: %s", exc)
            return
        kind = ctypes.WINFUNCTYPE(None, w.DWORD, ctypes.c_void_p)
        subscribe.argtypes = [w.HANDLE, ctypes.c_int, kind, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        subscribe.restype = w.DWORD
        self._heard = kind(lambda what, _context: self._bell.set() if what & NOW_RUNNING else None)
        for name in self.names:
            try:
                service = _Service(name, QUERY)
            except OSError:
                continue
            ticket = ctypes.c_void_p()
            code = subscribe(service.handle, STATUS_CHANGE, self._heard, None, ctypes.byref(ticket))
            if code:
                LOG.info("Служба %s о себе не расскажет: код %s", name, code)
                service.close()
            else:
                self._ears.append((service, ticket))

    def _work(self) -> None:
        left, seen = dict.fromkeys(self.names, float(self.QUICK)), time.monotonic()
        while not self._over:
            now = time.monotonic()
            for name in self.names:
                left[name] = min(self.QUICK, left[name] + (now - seen) / self.PAUSE)
                if left[name] >= 1 and nudge(name):
                    left[name] -= 1
                    self.woken += 1
            seen = now
            self._bell.wait(self.PAUSE)
            self._bell.clear()

    def close(self) -> None:
        self._over = True
        self._bell.set()
        for service, ticket in self._ears:
            stop_listening = self._api.UnsubscribeServiceChangeNotifications
            stop_listening.argtypes, stop_listening.restype = [ctypes.c_void_p], None
            stop_listening(ticket)  # возвращается, когда последнее сообщение дослушано
            service.close()
        self._ears.clear()
        self._thread.join(5)
