"""Фоновые программы: тихий режим на время игры и список того, что обычно мешает."""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w

from . import games, winapi

NORMAL, BELOW, IDLE = 0x20, 0x4000, 0x40
SET_INFORMATION, QUERY_LIMITED = 0x0200, 0x1000
DISK_RANK = 33  # номер сведения о процессе: очередь к диску
DISK_LOW, DISK_USUAL = 1, 2
DISK_TOO = 0x100000  # пометка рядом с прежним приоритетом: очередь к диску тоже наша

FREE, LIMIT, MUTE = 0, 1, 2

# exe -> (название, что делать с сетью во время игры)
KNOWN: dict[str, tuple[str, int]] = {
    "chrome.exe": ("Google Chrome", FREE),
    "msedge.exe": ("Microsoft Edge", FREE),
    "firefox.exe": ("Firefox", FREE),
    "opera.exe": ("Opera", FREE),
    "browser.exe": ("Yandex Browser", FREE),
    "brave.exe": ("Brave", FREE),
    "vivaldi.exe": ("Vivaldi", FREE),
    "steamwebhelper.exe": ("Steam Web Helper", FREE),
    "epicgameslauncher.exe": ("Epic Games Launcher", FREE),
    "epicwebhelper.exe": ("Epic Web Helper", FREE),
    "battle.net.exe": ("Battle.net", FREE),
    "eadesktop.exe": ("EA app", FREE),
    "galaxyclient.exe": ("GOG Galaxy", FREE),
    "telegram.exe": ("Telegram", FREE),
    "whatsapp.exe": ("WhatsApp", FREE),
    "ms-teams.exe": ("Microsoft Teams", FREE),
    "slack.exe": ("Slack", FREE),
    "spotify.exe": ("Spotify", FREE),
    "onedrive.exe": ("OneDrive", MUTE),
    "googledrivefs.exe": ("Google Drive", MUTE),
    "dropbox.exe": ("Dropbox", MUTE),
    "yandexdisk2.exe": ("Yandex Disk", MUTE),
    "megasync.exe": ("MEGA", MUTE),
    "icloudservices.exe": ("iCloud", MUTE),
    "qbittorrent.exe": ("qBittorrent", MUTE),
    "utorrent.exe": ("µTorrent", MUTE),
    "utweb.exe": ("µTorrent Web", MUTE),
    "bittorrent.exe": ("BitTorrent", MUTE),
    "mediaget.exe": ("MediaGet", MUTE),
    "transmission-qt.exe": ("Transmission", MUTE),
    "googleupdate.exe": ("Google Update", MUTE),
    "microsoftedgeupdate.exe": ("Edge Update", MUTE),
    "adobearm.exe": ("Adobe Update", MUTE),
    "creative cloud.exe": ("Adobe Creative Cloud", MUTE),
    "ccxprocess.exe": ("Adobe CCX", FREE),
    "searchindexer.exe": ("Windows Search", FREE),
    # облака и обновления, которые любят проснуться посреди игры
    "onedrive.sync.service.exe": ("OneDrive", MUTE),
    "onedrivestandaloneupdater.exe": ("OneDrive Update", MUTE),
    "braveupdate.exe": ("Brave Update", MUTE),
    "opera_autoupdate.exe": ("Opera Update", MUTE),
    "deluge.exe": ("Deluge", MUTE),
    "tixati.exe": ("Tixati", MUTE),
    "biglybt.exe": ("BiglyBT", MUTE),
    # Windows ставит обновления и собирает отчёты: сеть у них общая с системой, а процессор подождёт
    "tiworker.exe": ("Windows Modules Installer", FREE),
    "mousocoreworker.exe": ("Windows Update", FREE),
    "compattelrunner.exe": ("Windows Compatibility", FREE),
    "backgroundtransferhost.exe": ("Windows Transfer", FREE),
    "mrt.exe": ("Windows Malicious Removal", FREE),
    # остальное, что обычно открыто рядом с игрой
    "claude.exe": ("Claude", FREE),
    "chatgpt.exe": ("ChatGPT", FREE),
    "tiktok.exe": ("TikTok", FREE),
    "thunderbird.exe": ("Thunderbird", FREE),
    "olk.exe": ("Outlook", FREE),
    "outlook.exe": ("Outlook", FREE),
    "winword.exe": ("Word", FREE),
    "excel.exe": ("Excel", FREE),
    "notion.exe": ("Notion", FREE),
    "obsidian.exe": ("Obsidian", FREE),
    "code.exe": ("Visual Studio Code", FREE),
    "cursor.exe": ("Cursor", FREE),
    "docker desktop.exe": ("Docker Desktop", FREE),
    "phoneexperiencehost.exe": ("Phone Link", FREE),
    "widgets.exe": ("Windows Widgets", FREE),
    "xboxpcapp.exe": ("Xbox", FREE),
    "upc.exe": ("Ubisoft Connect", FREE),
    "wallpaper32.exe": ("Wallpaper Engine", FREE),
    "wallpaper64.exe": ("Wallpaper Engine", FREE),
    "lively.exe": ("Lively Wallpaper", FREE),
}

# эти процессы не трогаем никогда: от них зависит вход в систему, звук, сеть или сам экран
UNTOUCHABLE = {
    "system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe",
    "svchost.exe", "dwm.exe", "audiodg.exe", "fontdrvhost.exe", "explorer.exe", "msmpeng.exe", "nigimi.exe",
    "sihost.exe", "ctfmon.exe", "conhost.exe", "runtimebroker.exe", "taskhostw.exe", "memory compression",
    "python.exe", "pythonw.exe", "lsaiso.exe", "securityhealthservice.exe", "nissrv.exe", "spoolsv.exe",
    "nigimi_cam.exe", "nigimi_voice.exe",
}


class _THROTTLE(ctypes.Structure):
    _fields_ = [("Version", ctypes.c_uint32), ("ControlMask", ctypes.c_uint32), ("StateMask", ctypes.c_uint32)]


def title(exe: str, path: str = "") -> str:
    """Как назвать программу человеку: знакомое имя, имя из самого файла или просто имя exe."""
    known = KNOWN.get(exe)
    return known[0] if known else games.KNOWN.get(exe) or winapi.file_title(path) or exe.removesuffix(".exe").capitalize()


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


def _disk_rank(handle) -> int:
    rank = w.ULONG()
    failed = winapi.ntdll.NtQueryInformationProcess(w.HANDLE(handle), DISK_RANK, ctypes.byref(rank), 4, None)
    return -1 if failed else rank.value


def _set_disk_rank(handle, rank: int) -> bool:
    value = w.ULONG(rank)
    return winapi.ntdll.NtSetInformationProcess(w.HANDLE(handle), DISK_RANK, ctypes.byref(value), 4) == 0


def disk_rank(pid: int) -> int:
    """Очередь процесса к диску: 2 обычная, 1 пропускает вперёд остальных, -1 неизвестно."""
    handle = winapi.kernel32.OpenProcess(QUERY_LIMITED, False, pid)
    if not handle:
        return -1
    try:
        return _disk_rank(handle)
    finally:
        winapi.kernel32.CloseHandle(handle)


def calm(pid: int) -> int:
    """Тихий режим: процессор и диск после всех, экономные ядра. Возвращает, как было, 0 при неудаче."""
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
        if _disk_rank(handle) == DISK_USUAL and _set_disk_rank(handle, DISK_LOW):
            before |= DISK_TOO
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
        if before & DISK_TOO:
            _set_disk_rank(handle, DISK_USUAL)
        return bool(winapi.kernel32.SetPriorityClass(w.HANDLE(handle), before & ~DISK_TOO or NORMAL))
    finally:
        winapi.kernel32.CloseHandle(handle)
