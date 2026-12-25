"""Файлы, которые перетащили в окно из проводника.

Нигими работает с правами администратора, а проводник без них, и обычное перетаскивание Windows между ними
не пропускает. Поэтому берём старый способ, сообщение WM_DROPFILES, и разрешаем его только для своего окна.
"""

from __future__ import annotations

import ctypes
from collections.abc import Callable
from ctypes import wintypes as w

from PySide6.QtCore import QAbstractNativeEventFilter

from ..system import winapi

DROPPED = 0x0233
LETTERS = (DROPPED, 0x004A, 0x0049)  # сами файлы и то, чем Windows передаёт их список чужому окну


class Drops(QAbstractNativeEventFilter):
    """Слушает сообщения окна и отдаёт пути того, что в него бросили."""

    def __init__(self, told: Callable[[list[str]], None]) -> None:
        super().__init__()
        self._told = told

    @staticmethod
    def accept(window: int) -> None:
        """Разрешает бросать файлы в это окно. Вызывать из потока, который его создал."""
        handle = w.HWND(window)
        ctypes.WinDLL("ole32").RevokeDragDrop(handle)  # пока отвечает Qt, старый способ не работает
        for letter in LETTERS:
            winapi.user32.ChangeWindowMessageFilterEx(handle, letter, 1, None)
        winapi.shell32.DragAcceptFiles(handle, True)

    def nativeEventFilter(self, _kind, message) -> tuple[bool, int]:
        letter = w.MSG.from_address(int(message))
        if letter.message != DROPPED:
            return False, 0
        self._told(_paths(letter.wParam))
        return True, 0


def _paths(drop: int) -> list[str]:
    ask = winapi.shell32.DragQueryFileW
    ask.argtypes = [ctypes.c_void_p, w.UINT, w.LPWSTR, w.UINT]
    found = []
    for number in range(ask(drop, 0xFFFFFFFF, None, 0)):
        name = ctypes.create_unicode_buffer(ask(drop, number, None, 0) + 1)
        ask(drop, number, name, len(name))
        found.append(name.value)
    winapi.shell32.DragFinish(ctypes.c_void_p(drop))
    return found
