"""Что можно снимать: открытые окна и экраны. И что снимать прямо сейчас, если выбрано «игра, найди сама»."""

from __future__ import annotations

import ctypes
import os
from collections.abc import Iterable
from ctypes import wintypes as w
from dataclasses import dataclass, replace

from ..system import games, screen, winapi

AUTO, SCREEN, APP = "auto", "screen:", "app:"  # так выбор лежит в настройках: auto, screen:<монитор>, app:<путь к программе>
SHELL = {"progman", "workerw", "shell_traywnd", "shell_secondarytraywnd", "windows.ui.core.corewindow", "xamlexplorerhostislandwindow",
         "topleveldesktopwindow"}  # рабочий стол, панель задач, «Пуск»
LEAST = 200, 120  # мельче бывают только служебные окошки
CLOAKED, OWNER = 14, 4


@dataclass(frozen=True)
class Window:
    handle: int
    pid: int
    title: str
    size: tuple[int, int]
    asleep: bool = False  # свёрнуто: картинки у него сейчас нет


@dataclass(frozen=True)
class Target:
    """То, на что смотрит камера."""

    window: int = 0
    screen: str = ""
    pid: int = 0  # чья это программа
    name: str = ""
    path: str = ""
    size: tuple[int, int] = (1920, 1080)
    game: bool = False


def windows() -> list[Window]:
    """Окна, которые человек видит на панели задач. Сверху те, что ближе к нему."""
    user32, found = winapi.user32, []
    kind = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user32.GetWindow.restype = w.HWND
    own = os.getpid()

    def note(window, _data) -> int:
        handle = w.HWND(window)
        if not user32.IsWindowVisible(handle) or user32.GetWindow(handle, OWNER):
            return 1
        if user32.GetWindowLongW(handle, screen.STYLE_EXTRA) & screen.TOOL_WINDOW or _cloaked(window):
            return 1
        name, text = ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(handle, name, 128)
        user32.GetWindowTextW(handle, text, 256)
        pid, asleep, size = screen.program_of(window), bool(user32.IsIconic(handle)), screen.size_of(window)
        if (text.value.strip() and pid != own and name.value.lower() not in SHELL
                and (asleep or size[0] >= LEAST[0] and size[1] >= LEAST[1])):
            found.append(Window(window, pid, text.value.strip(), size, asleep))
        return 1

    user32.EnumWindows(kind(note), 0)
    return found


def _awake(one: Window) -> Window:
    """У свёрнутого окна размер ненастоящий. Чаще всего это игра, а она вернётся во весь экран."""
    if not one.asleep or (monitor := screen.monitor_of(one.handle)) is None:
        return one
    return replace(one, size=(monitor.right - monitor.left, monitor.bottom - monitor.top))


def _cloaked(window: int) -> bool:
    """Windows спрятала окно сама: оно на другом рабочем столе или это уснувшая программа из Store."""
    value = w.DWORD()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(w.HWND(window), CLOAKED, ctypes.byref(value), 4)
    return bool(value.value)


def largest(known: Iterable[Window]) -> Window | None:
    """У игры бывает несколько окон: заставка, консоль, сама игра. Нужное самое большое."""
    return max(known, key=lambda one: (not one.asleep, one.size[0] * one.size[1]), default=None)


def title(path: str) -> str:
    """Как назвать программу: «Google Chrome» вместо chrome.exe."""
    return winapi.file_title(path) or games.plain_name(path)


def screens() -> list[Target]:
    """Экраны слева направо. Имя у них просто номер: своё имя монитора человек обычно не помнит."""
    known = sorted(screen.monitors(), key=lambda one: (one.left, one.top))
    return [Target(screen=one.device, name=str(n), size=(one.right - one.left, one.bottom - one.top))
            for n, one in enumerate(known, start=1)]


def find(choice: str, game: tuple[int, str, str] | None, pinned: int = 0) -> Target | None:
    """Что снимать прямо сейчас. None: выбранная программа закрыта.

    game: какая игра сейчас идёт (PID, путь, название). pinned: какое именно окно программы выбрал человек.
    """
    known = [_awake(one) for one in windows()]
    playing = largest(one for one in known if game and one.pid == game[0])
    if choice == AUTO and playing:
        return Target(playing.handle, "", playing.pid, game[2], game[1], playing.size, True)
    if choice.startswith(APP):
        path = choice.removeprefix(APP)
        mine = [one for one in known if winapi.process_path(one.pid).lower() == path.lower()]
        one = next((one for one in mine if one.handle == pinned), None) or largest(mine)
        ours = bool(playing and one and one.pid == playing.pid)
        return Target(one.handle, "", one.pid, game[2] if ours else title(path), path, one.size, ours) if one else None
    device = choice.removeprefix(SCREEN) if choice.startswith(SCREEN) else ""
    monitor = screen.monitor_called(device) if device else screen.monitor_of(screen.front()[0]) or screen.monitor_called("")
    if monitor is None:
        return None
    size = monitor.right - monitor.left, monitor.bottom - monitor.top
    return Target(screen=monitor.device, pid=game[0] if game else 0, name="", size=size)
