"""Фоновые программы: тихий режим на время игры и список того, что обычно мешает."""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w

from . import winapi

NORMAL, BELOW, IDLE = 0x20, 0x4000, 0x40
SET_INFORMATION, QUERY_LIMITED = 0x0200, 0x1000

FREE, LIMIT, MUTE = 0, 1, 2

# exe -> (название, что делать с сетью во время игры)
KNOWN: dict[str, tuple[str, int]] = {
    "chrome.exe": ("Google Chrome", FREE),
    "msedge.exe": ("Microsoft Edge", FREE),
    "firefox.exe": ("Firefox", FREE),
    "opera.exe": ("Opera", FREE),
    "browser.exe": ("Яндекс Браузер", FREE),
    "brave.exe": ("Brave", FREE),
    "vivaldi.exe": ("Vivaldi", FREE),
    "steamwebhelper.exe": ("Steam (окна)", FREE),
    "epicgameslauncher.exe": ("Epic Games Launcher", FREE),
    "epicwebhelper.exe": ("Epic Games (окна)", FREE),
    "battle.net.exe": ("Battle.net", FREE),
    "eadesktop.exe": ("EA app", FREE),
    "galaxyclient.exe": ("GOG Galaxy", FREE),
    "telegram.exe": ("Telegram", FREE),
    "whatsapp.exe": ("WhatsApp", FREE),
    "ms-teams.exe": ("Microsoft Teams", FREE),
    "slack.exe": ("Slack", FREE),
    "spotify.exe": ("Spotify", FREE),
    "onedrive.exe": ("OneDrive", MUTE),
    "googledrivefs.exe": ("Google Диск", MUTE),
    "dropbox.exe": ("Dropbox", MUTE),
    "yandexdisk2.exe": ("Яндекс Диск", MUTE),
    "megasync.exe": ("MEGA", MUTE),
    "icloudservices.exe": ("iCloud", MUTE),
    "qbittorrent.exe": ("qBittorrent", MUTE),
    "utorrent.exe": ("µTorrent", MUTE),
    "utweb.exe": ("µTorrent Web", MUTE),
    "bittorrent.exe": ("BitTorrent", MUTE),
    "mediaget.exe": ("MediaGet", MUTE),
    "transmission-qt.exe": ("Transmission", MUTE),
    "googleupdate.exe": ("Обновление Google", MUTE),
    "microsoftedgeupdate.exe": ("Обновление Edge", MUTE),
    "adobearm.exe": ("Обновление Adobe", MUTE),
    "creative cloud.exe": ("Adobe Creative Cloud", MUTE),
    "ccxprocess.exe": ("Adobe CCX", FREE),
    "searchindexer.exe": ("Поиск Windows", FREE),
}

# эти процессы не трогаем никогда: от них зависит вход в систему, звук, сеть или сам экран
UNTOUCHABLE = {
    "system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe",
    "svchost.exe", "dwm.exe", "audiodg.exe", "fontdrvhost.exe", "explorer.exe", "msmpeng.exe", "nigimi.exe",
    "sihost.exe", "ctfmon.exe", "conhost.exe", "runtimebroker.exe", "taskhostw.exe", "memory compression",
    "python.exe", "pythonw.exe", "lsaiso.exe", "securityhealthservice.exe", "nissrv.exe", "spoolsv.exe",
}


class _THROTTLE(ctypes.Structure):
    _fields_ = [("Version", ctypes.c_uint32), ("ControlMask", ctypes.c_uint32), ("StateMask", ctypes.c_uint32)]


def by_exe() -> dict[str, list[int]]:
    """Имя exe в нижнем регистре -> PID всех его копий."""
    out: dict[str, list[int]] = {}
    for pid, (name, _parent) in winapi.processes().items():
        out.setdefault(name, []).append(pid)
    return out


def _open(pid: int):
    return winapi.kernel32.OpenProcess(SET_INFORMATION | QUERY_LIMITED, False, pid)


def priority(pid: int) -> int:
    """Класс приоритета процесса или 0, если Windows не отвечает."""
    handle = winapi.kernel32.OpenProcess(QUERY_LIMITED, False, pid)
    if not handle:
        return 0
    try:
        return winapi.kernel32.GetPriorityClass(w.HANDLE(handle))
    finally:
        winapi.kernel32.CloseHandle(handle)


def eco(pid: int) -> bool | None:
    """Включён ли у процесса режим экономии Windows."""
    handle = winapi.kernel32.OpenProcess(QUERY_LIMITED, False, pid)
    if not handle:
        return None
    try:
        state = _THROTTLE(1, 0, 0)
        if not winapi.kernel32.GetProcessInformation(w.HANDLE(handle), 4, ctypes.byref(state), ctypes.sizeof(state)):
            return None
        return bool(state.StateMask & 1)
    finally:
        winapi.kernel32.CloseHandle(handle)


def calm(pid: int) -> int:
    """Тихий режим: приоритет ниже обычного и экономные ядра. Возвращает прежний приоритет, 0 при неудаче."""
    handle = _open(pid)
    if not handle:
        return 0
    try:
        before = winapi.kernel32.GetPriorityClass(w.HANDLE(handle))
        if before not in (NORMAL, 0x8000, BELOW):  # особые приоритеты программа выбрала сама
            return 0
        if not winapi.kernel32.SetPriorityClass(w.HANDLE(handle), BELOW):
            return 0
        state = _THROTTLE(1, 1, 1)
        winapi.kernel32.SetProcessInformation(w.HANDLE(handle), 4, ctypes.byref(state), ctypes.sizeof(state))
        return before
    finally:
        winapi.kernel32.CloseHandle(handle)


def wake(pid: int, before: int) -> bool:
    """Возвращает процессу прежний приоритет и снимает экономию."""
    handle = _open(pid)
    if not handle:
        return False
    try:
        state = _THROTTLE(1, 0, 0)  # решение снова за Windows
        winapi.kernel32.SetProcessInformation(w.HANDLE(handle), 4, ctypes.byref(state), ctypes.sizeof(state))
        return bool(winapi.kernel32.SetPriorityClass(w.HANDLE(handle), before or NORMAL))
    finally:
        winapi.kernel32.CloseHandle(handle)
