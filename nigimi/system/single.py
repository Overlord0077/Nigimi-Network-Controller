"""Одна копия программы. Второй запуск просит первую показать окно и закрывается.

Первая копия работает с правами администратора, вторая ещё без них, поэтому обычные каналы
между ними Windows закрывает. Событие с пометкой «низкий уровень» видно обеим. Просить
программу закрыться могут только администраторы.
"""

from __future__ import annotations

import ctypes
import subprocess
import threading
from collections.abc import Callable
from ctypes import wintypes as w

from ..core import paths
from . import winapi

SHOW, QUIT = "Local\\Nigimi.Show", "Local\\Nigimi.Quit"
RIGHTS = {
    SHOW: "D:(A;;0x100002;;;WD)(A;;GA;;;SY)(A;;GA;;;BA)S:(ML;;NW;;;LW)",
    QUIT: "D:(A;;GA;;;SY)(A;;GA;;;BA)",
}
MODIFY, SYNCHRONIZE = 0x2, 0x100000


class _ATTRIBUTES(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("descriptor", ctypes.c_void_p), ("inherit", ctypes.c_int32)]


def _open(name: str, rights: int) -> int | None:
    call = winapi.kernel32.OpenEventW
    call.argtypes = [w.DWORD, w.BOOL, w.LPCWSTR]
    call.restype = w.HANDLE
    return call(rights, False, name)


def exists(name: str) -> bool:
    handle = _open(name, SYNCHRONIZE)
    if handle:
        winapi.kernel32.CloseHandle(w.HANDLE(handle))
    return bool(handle)


def ring(name: str) -> bool:
    """Звонит работающей копии. False, если такой нет."""
    handle = _open(name, MODIFY)
    if not handle:
        return False
    winapi.user32.AllowSetForegroundWindow(-1)  # иначе окно только мигнёт на панели задач
    winapi.kernel32.SetEvent(w.HANDLE(handle))
    winapi.kernel32.CloseHandle(w.HANDLE(handle))
    return True


def _create(name: str) -> int:
    api = winapi.kernel32
    api.CreateEventW.argtypes = [ctypes.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR]
    api.CreateEventW.restype = w.HANDLE
    convert = winapi.advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = [w.LPCWSTR, w.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    descriptor = ctypes.c_void_p()
    known = bool(convert(RIGHTS[name], 1, ctypes.byref(descriptor), None))
    attributes = _ATTRIBUTES(ctypes.sizeof(_ATTRIBUTES), descriptor.value, 0)
    handle = api.CreateEventW(ctypes.byref(attributes) if known else None, False, False, name)
    if known:
        api.LocalFree(descriptor)
    if not handle:
        raise winapi.WinError("Событие не создалось", ctypes.get_last_error())
    return handle


class Doorbell:
    """Ждёт звонков от второй копии и от установщика."""

    def __init__(self, answers: dict[str, Callable[[], None]]) -> None:
        self._answers = list(answers.values())
        self._handles = [_create(name) for name in answers]
        self._alive = True
        self._thread = threading.Thread(target=self._wait, name="doorbell", daemon=True)
        self._thread.start()

    def _wait(self) -> None:
        count = len(self._handles)
        array = (w.HANDLE * count)(*self._handles)
        while True:
            number = winapi.kernel32.WaitForMultipleObjects(count, array, False, 0xFFFFFFFF)
            if not self._alive or not 0 <= number < count:
                return
            self._answers[number]()

    def close(self) -> None:
        self._alive = False
        winapi.kernel32.SetEvent(w.HANDLE(self._handles[0]))
        self._thread.join(2)
        for handle in self._handles:
            winapi.kernel32.CloseHandle(w.HANDLE(handle))


def elevate(args: list[str]) -> bool:
    """Перезапускает программу с правами администратора. False, если человек отказался."""
    program, *rest = paths.command(*args)
    run = winapi.shell32.ShellExecuteW
    run.argtypes = [w.HWND, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_int]
    run.restype = ctypes.c_ssize_t
    return run(None, "runas", program, subprocess.list2cmdline(rest), str(paths.app_dir()), 1) > 32
