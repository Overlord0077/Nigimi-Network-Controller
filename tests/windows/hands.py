"""Руки для живых проб: подставная игра под чужим именем, мышь, клавиатура и окна, как у человека за компьютером."""

import ctypes
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes as w
from pathlib import Path

user32 = ctypes.windll.user32
user32.GetForegroundWindow.restype = w.HWND
children: list[subprocess.Popen] = []


def disguise(out: Path, name: str, *args: str) -> subprocess.Popen:
    """Копия python.exe под чужим именем, в папке out рядом с игрой."""
    home = Path(sys.base_prefix)
    folder = out / "Grand Theft Auto V"
    folder.mkdir(exist_ok=True)
    for dll in home.glob("*.dll"):
        if not (folder / dll.name).exists():
            shutil.copy(dll, folder)
    exe = folder / name
    if not exe.exists():
        shutil.copy(home / "python.exe", exe)
    child = subprocess.Popen([str(exe), *args], env={**os.environ, "PYTHONHOME": str(home)}, creationflags=0x08000000)
    children.append(child)
    return child


def window_of(pid: int) -> int:
    found = []
    kind = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    def note(window, _data) -> int:
        owner = w.DWORD()
        user32.GetWindowThreadProcessId(w.HWND(window), ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(w.HWND(window)):
            found.append(window)
        return 1

    user32.EnumWindows(kind(note), 0)
    return found[0] if found else 0


def bring(window: int) -> bool:
    """Выводит окно вперёд, как если бы по нему щёлкнул человек."""
    for _ in range(20):
        user32.keybd_event(0x12, 0, 0, 0)
        user32.SetForegroundWindow(w.HWND(window))
        user32.keybd_event(0x12, 0, 2, 0)
        wait(0.2)
        if user32.GetForegroundWindow() == window:
            return True
    return False


def point(x: int, y: int) -> None:
    """Ведёт мышь, как рука: от одной перестановки стрелка на сервере без мыши не появляется."""
    user32.SetCursorPos(x - 2, y)
    user32.mouse_event(1, 2, 0, 0, 0)


def press(what: int) -> None:
    """2 и 4: левая кнопка вниз и вверх, 8 и 16: правая."""
    user32.mouse_event(what, 0, 0, 0, 0)
    wait(0.15)


def carry(start: tuple[int, int], by: tuple[int, int]) -> None:
    """Берёт мышью и тащит, как человек: по чуть-чуть."""
    point(*start)
    wait(0.3)
    press(2)
    for step in range(1, 21):
        point(start[0] + by[0] * step // 20, start[1] + by[1] * step // 20)
        wait(0.03)
    wait(0.2)
    press(4)


def strike(*keys: int) -> None:
    """Нажимает сочетание, как пальцами: клавиши опускаются и поднимаются по одной."""
    for up, order in (0, keys), (2, keys[::-1]):
        for key in order:
            user32.keybd_event(key, user32.MapVirtualKeyW(key, 0), up, 0)
            wait(0.03)


def under(x: int, y: int) -> int:
    """Окно, которое получит щелчок в этой точке."""
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [w.POINT], w.HWND
    return user32.WindowFromPoint(w.POINT(x, y))


def yellow(shot) -> int:
    """Сколько жёлтых точек у левого края снимка экрана: так Windows обводит то, что снимают."""
    edge = [shot.pixelColor(x, shot.height() * 5 // 6) for x in range(8)]
    return sum(min(tone.red(), tone.green()) - tone.blue() > 60 for tone in edge)


def until(ready, seconds: float) -> bool:
    """Ждёт, пока случится то, чего ждём, но не дольше."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if ready():
            return True
        wait(0.1)
    return False


def wait(seconds: float) -> None:
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()
