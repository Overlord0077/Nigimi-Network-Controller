"""Какое окно сейчас впереди, на каком оно мониторе и сколько кадров этот монитор успевает показать."""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w
from dataclasses import dataclass
from typing import NamedTuple

from . import winapi

CURRENT = 0xFFFFFFFF
STYLE, STYLE_EXTRA = -16, -20
TITLE_BAR, THICK_FRAME = 0x00C00000, 0x00040000  # рамка обычного окна
TOOL_WINDOW, TOPMOST = 0x80, 0x8
INTERLACED = 0x2
# Windows отбрасывает дробную часть: 59,94 Гц превращается в 59
ROUND = {23: 24, 29: 30, 59: 60, 74: 75, 99: 100, 119: 120, 143: 144, 164: 165, 239: 240, 359: 360}


class DEVMODE(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", w.WCHAR * 32), ("dmSpecVersion", w.WORD), ("dmDriverVersion", w.WORD), ("dmSize", w.WORD),
        ("dmDriverExtra", w.WORD), ("dmFields", w.DWORD), ("dmPositionX", w.LONG), ("dmPositionY", w.LONG),
        ("dmDisplayOrientation", w.DWORD), ("dmDisplayFixedOutput", w.DWORD), ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short), ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short), ("dmFormName", w.WCHAR * 32), ("dmLogPixels", w.WORD),
        ("dmBitsPerPel", w.DWORD), ("dmPelsWidth", w.DWORD), ("dmPelsHeight", w.DWORD), ("dmDisplayFlags", w.DWORD),
        ("dmDisplayFrequency", w.DWORD), ("dmICMMethod", w.DWORD), ("dmICMIntent", w.DWORD), ("dmMediaType", w.DWORD),
        ("dmDitherType", w.DWORD), ("dmReserved1", w.DWORD), ("dmReserved2", w.DWORD), ("dmPanningWidth", w.DWORD),
        ("dmPanningHeight", w.DWORD),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD),
                ("szDevice", w.WCHAR * 32)]


class CURSORINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("flags", w.DWORD), ("hCursor", ctypes.c_void_p), ("ptScreenPos", w.POINT)]


class Box(NamedTuple):
    left: int
    top: int
    right: int
    bottom: int


@dataclass(frozen=True)
class Monitor:
    device: str
    left: int
    top: int
    right: int
    bottom: int
    hertz: int = 0
    work: Box | None = None

    @property
    def desk(self) -> Box:
        """Рабочий стол без панели задач."""
        return self.work or Box(self.left, self.top, self.right, self.bottom)


@dataclass(frozen=True)
class Mode:
    width: int
    height: int
    hertz: int
    bits: int = 32
    flags: int = 0


def tidy(hertz: int) -> int:
    """0 и 1 Гц означают «как решит железо», то есть частота неизвестна."""
    return 0 if hertz <= 1 else ROUND.get(hertz, hertz)


def _mode(device: str, number: int) -> Mode | None:
    raw = DEVMODE()
    raw.dmSize = ctypes.sizeof(raw)
    if not winapi.user32.EnumDisplaySettingsW(w.LPCWSTR(device or None), w.DWORD(number), ctypes.byref(raw)):
        return None
    return Mode(raw.dmPelsWidth, raw.dmPelsHeight, tidy(raw.dmDisplayFrequency), raw.dmBitsPerPel, raw.dmDisplayFlags)


def current(device: str = "") -> Mode | None:
    """Разрешение и частота, которые стоят сейчас. Пустое имя: главный монитор."""
    return _mode(device, CURRENT)


def modes(device: str = "") -> list[Mode]:
    """Все режимы, на которые монитор согласен."""
    found, number = [], 0
    while (mode := _mode(device, number)) and number < 4000:
        found.append(mode)
        number += 1
    return found


def fastest(now: Mode, known: list[Mode]) -> int:
    """Самая высокая частота при том же разрешении."""
    return max((m.hertz for m in known if (m.width, m.height) == (now.width, now.height)
                and m.bits >= now.bits and not m.flags & INTERLACED), default=now.hertz)


def shown(fps: float, hertz: int) -> float:
    """Сколько кадров в секунду видит человек: монитор не покажет больше своей частоты."""
    return min(fps, hertz) if hertz > 0 else fps


def monitors() -> list[Monitor]:
    found: list[Monitor] = []
    kind = ctypes.WINFUNCTYPE(w.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, w.LPARAM)

    def note(handle, _dc, _rect, _data) -> int:
        monitor = _describe(handle)
        if monitor:
            found.append(monitor)
        return 1

    winapi.user32.EnumDisplayMonitors(None, None, kind(note), 0)
    return found


def _describe(handle) -> Monitor | None:
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    if not handle or not winapi.user32.GetMonitorInfoW(ctypes.c_void_p(handle), ctypes.byref(info)):
        return None
    mode, area, work = current(info.szDevice), info.rcMonitor, info.rcWork
    return Monitor(info.szDevice, area.left, area.top, area.right, area.bottom, mode.hertz if mode else 0,
                   Box(work.left, work.top, work.right, work.bottom))


def monitor_of(window: int) -> Monitor | None:
    """Монитор, на котором окно занимает больше места."""
    winapi.user32.MonitorFromWindow.restype = ctypes.c_void_p
    return _describe(winapi.user32.MonitorFromWindow(w.HWND(window), 2))


def monitor_called(device: str) -> Monitor | None:
    """Монитор с таким именем, а если его отключили, главный: начало координат у него."""
    known = monitors()
    return (next((m for m in known if m.device == device), None) or next((m for m in known if m.left == m.top == 0), None)
            or next(iter(known), None))


def front() -> tuple[int, int]:
    """Окно, с которым человек сейчас работает, и PID его программы."""
    winapi.user32.GetForegroundWindow.restype = w.HWND
    window = winapi.user32.GetForegroundWindow() or 0
    return (window, program_of(window)) if window else (0, 0)


def program_of(window: int) -> int:
    """PID программы, которой принадлежит окно."""
    # программы из Microsoft Store сидят в общей рамке Windows, а хозяин у вложенного окна
    winapi.user32.FindWindowExW.restype = w.HWND
    inner = winapi.user32.FindWindowExW(w.HWND(window), None, w.LPCWSTR("Windows.UI.Core.CoreWindow"), None)
    return _owner(inner or window)


def _owner(window: int) -> int:
    pid = w.DWORD()
    winapi.user32.GetWindowThreadProcessId(w.HWND(window), ctypes.byref(pid))
    return pid.value


def area_of(window: int) -> Box:
    area = w.RECT()
    winapi.user32.GetWindowRect(w.HWND(window), ctypes.byref(area))
    return Box(area.left, area.top, area.right, area.bottom)


def size_of(window: int) -> tuple[int, int]:
    area = area_of(window)
    return area.right - area.left, area.bottom - area.top


def covers(window: int) -> bool:
    """Окно без рамки закрыло весь монитор: так выглядят игры, видео на весь экран и снимок экрана."""
    style = winapi.user32.GetWindowLongW(w.HWND(window), STYLE)
    if style & TITLE_BAR == TITLE_BAR or style & THICK_FRAME:
        return False
    monitor, area = monitor_of(window), area_of(window)
    return monitor is not None and (area.left <= monitor.left and area.top <= monitor.top
                                    and area.right >= monitor.right and area.bottom >= monitor.bottom)


def windowed() -> set[int]:
    """PID программ, у которых есть настоящее окно, пусть даже свёрнутое."""
    found: set[int] = set()
    kind = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    def note(window, _data) -> int:
        if (winapi.user32.IsWindowVisible(w.HWND(window))
                and not winapi.user32.GetWindowLongW(w.HWND(window), STYLE_EXTRA) & TOOL_WINDOW and all(size_of(window))):
            found.add(_owner(window))
        return 1

    winapi.user32.EnumWindows(kind(note), 0)
    return found


def cursor() -> tuple[int, int] | None:
    """Где стрелка мыши. None, если её не видно: игры прячут её, пока человек управляет героем."""
    info = CURSORINFO()
    info.cbSize = ctypes.sizeof(info)
    if not winapi.user32.GetCursorInfo(ctypes.byref(info)) or not info.flags & 1:
        return None
    return info.ptScreenPos.x, info.ptScreenPos.y


def pin(window: int, x: int, y: int, lift: bool = True) -> None:
    """Ставит окно поверх остальных в нужную точку экрана, не отбирая у игры ввод.

    Без lift окно, которое и так поверх всех, не поднимается ещё выше: открытое рядом меню остаётся целым.
    """
    keep_size, keep_order, no_focus, no_owner = 0x1, 0x4, 0x10, 0x200
    how = keep_size | no_focus | no_owner
    if not lift and winapi.user32.GetWindowLongW(w.HWND(window), STYLE_EXTRA) & TOPMOST:
        how |= keep_order
    winapi.user32.SetWindowPos(w.HWND(window), w.HWND(-1), int(x), int(y), 0, 0, how)


def corner(spot: str, area: Monitor | Box, size: tuple[int, int], margin: int) -> tuple[int, int]:
    """Точка для окна размером size в углу или у края монитора. spot: буквы t, b, l, r."""
    width, height = size
    x = (area.left + margin if "l" in spot else area.right - margin - width if "r" in spot
         else (area.left + area.right - width) // 2)
    y = area.bottom - margin - height if "b" in spot else area.top + margin
    return x, y


def nearest(box: Box, area: Monitor | Box) -> str:
    """У какого из шести мест стоит окно: по ширине экран делится на трети, по высоте пополам."""
    x, y, third = (box.left + box.right) / 2, (box.top + box.bottom) / 2, (area.right - area.left) / 3
    side = "l" if x < area.left + third else "r" if x > area.right - third else ""
    return ("t" if y < (area.top + area.bottom) / 2 else "b") + side


def inside(x: int, y: int, size: tuple[int, int], area: Monitor | Box) -> tuple[int, int]:
    """Ближайшая точка, в которой окно не вылезает за край."""
    return max(area.left, min(x, area.right - size[0])), max(area.top, min(y, area.bottom - size[1]))
