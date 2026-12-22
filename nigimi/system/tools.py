"""Утилиты: быстрые починки. Каждая возвращает короткий текст с итогом или ошибку."""

from __future__ import annotations

import ctypes
import subprocess
import time
from collections.abc import Callable
from ctypes import wintypes as w
from dataclasses import dataclass

from ..core import log
from ..core.i18n import tr
from . import services, winapi

LOG = log.get("tools")
QUIET = 0x08000000  # без окна консоли


def run(*args: str, timeout: float = 90) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, creationflags=QUIET, timeout=timeout, check=False,
                          stdin=subprocess.DEVNULL)


def powershell(script: str, timeout: float = 180) -> subprocess.CompletedProcess:
    text = "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script
    return run(winapi.powershell_exe(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", text,
               timeout=timeout)


def audio() -> str:
    if not services.restart("Audiosrv"):
        raise OSError(tr("tool_audio_fail"))
    return tr("tool_audio_ok")


class _KEY(ctypes.Structure):
    _fields_ = [("vk", ctypes.c_uint16), ("scan", ctypes.c_uint16), ("flags", ctypes.c_uint32),
                ("time", ctypes.c_uint32), ("extra", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("key", _KEY), ("raw", ctypes.c_uint8 * 32)]

    _fields_ = [("type", ctypes.c_uint32), ("u", _U)]


def press(*keys: int) -> int:
    """Нажимает сочетание клавиш. Возвращает, сколько событий приняла Windows."""
    events = (_INPUT * (len(keys) * 2))()
    for i, (vk, up) in enumerate([(k, 0) for k in keys] + [(k, 2) for k in reversed(keys)]):
        events[i].type = 1
        events[i].u.key = _KEY(vk, 0, up, 0, 0)
    return winapi.user32.SendInput(len(events), events, ctypes.sizeof(_INPUT))


def video_driver() -> str:
    """Win+Ctrl+Shift+B: штатный перезапуск видеодрайвера в Windows."""
    if press(0x5B, 0x11, 0x10, 0x42) != 8:
        raise winapi.WinError("Windows не приняла сочетание клавиш", ctypes.get_last_error())
    return tr("tool_video_ok")


def _shell_pid() -> int:
    winapi.user32.FindWindowW.restype = w.HWND
    window = winapi.user32.FindWindowW("Shell_TrayWnd", None)
    pid = w.DWORD()
    if window:
        winapi.user32.GetWindowThreadProcessId(w.HWND(window), ctypes.byref(pid))
    return pid.value


def explorer() -> str:
    """Закрывает проводник, а Windows сама поднимает новый с обычными правами."""
    old = _shell_pid()
    if old:
        handle = winapi.kernel32.OpenProcess(0x1, False, old)
        if not handle:
            raise winapi.WinError("Проводник не закрылся", ctypes.get_last_error())
        winapi.kernel32.TerminateProcess(w.HANDLE(handle), 1)
        winapi.kernel32.CloseHandle(handle)
    until = time.monotonic() + 6
    while time.monotonic() < until:
        time.sleep(0.25)
        if _shell_pid() not in (0, old):
            return tr("tool_explorer_ok")
    subprocess.Popen([winapi.system_exe("..\\explorer.exe")])
    return tr("tool_explorer_ok")


def dns_flush() -> str:
    from ..net import dns

    if not dns.flush():
        raise OSError(tr("tool_dns_fail"))
    return tr("tool_dns_ok")


def net_reset() -> str:
    netsh = winapi.system_exe("netsh.exe")
    done = run(netsh, "winsock", "reset")
    if done.returncode:
        raise OSError(f"netsh winsock reset: код {done.returncode}")
    run(netsh, "int", "ip", "reset")  # всегда ругается на один защищённый ключ, это нормально
    return tr("tool_net_ok")


class _LUID(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_int32), ("attributes", ctypes.c_uint32)]


class _PRIVILEGES(ctypes.Structure):
    _fields_ = [("count", ctypes.c_uint32), ("first", _LUID)]


def privilege(name: str) -> None:
    """Включает право, которое у администратора есть, но выключено."""
    api = winapi.advapi32
    api.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    token, wanted = w.HANDLE(), _PRIVILEGES()
    if not api.OpenProcessToken(winapi.kernel32.GetCurrentProcess(), 0x28, ctypes.byref(token)):
        raise winapi.WinError("Права не прочитались", ctypes.get_last_error())
    try:
        wanted.count = 1
        wanted.first.attributes = 0x2
        api.LookupPrivilegeValueW(None, name, ctypes.byref(wanted.first))
        ctypes.set_last_error(0)
        api.AdjustTokenPrivileges(token, False, ctypes.byref(wanted), 0, None, None)
        if ctypes.get_last_error():
            raise winapi.WinError(f"Нет права {name}", ctypes.get_last_error())
    finally:
        winapi.kernel32.CloseHandle(token)


class _MEMORY(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
        (n, ctypes.c_uint64) for n in ("total", "free", "page_total", "page_free", "virtual", "virtual_free", "extra")]


def standby() -> str:
    """Сбрасывает кэш файлов, который Windows держит в свободной памяти."""
    import psutil

    privilege("SeProfileSingleProcessPrivilege")
    before = psutil.virtual_memory().free
    command = ctypes.c_int(4)
    status = ctypes.WinDLL("ntdll").NtSetSystemInformation(80, ctypes.byref(command), 4)
    if status:
        raise OSError(f"Windows отказала: 0x{status & 0xFFFFFFFF:08X}")
    freed = max(0, psutil.virtual_memory().free - before)
    return tr("tool_standby_ok", n=round(freed / 1048576))


def restore_point() -> str:
    """Точка восстановления Windows. Если защита диска выключена, включает её."""
    script = (
        "$d = $env:SystemDrive + '\\'; Enable-ComputerRestore -Drive $d; "
        "$k = 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\SystemRestore'; "
        "$old = (Get-ItemProperty $k -Name SystemRestorePointCreationFrequency -ErrorAction SilentlyContinue)."
        "SystemRestorePointCreationFrequency; "
        "Set-ItemProperty $k SystemRestorePointCreationFrequency 0 -Type DWord; "
        "try { Checkpoint-Computer -Description 'Nigimi' -RestorePointType MODIFY_SETTINGS } finally { "
        "if ($null -eq $old) { Remove-ItemProperty $k SystemRestorePointCreationFrequency } "
        "else { Set-ItemProperty $k SystemRestorePointCreationFrequency $old -Type DWord } }; "
        "(Get-ComputerRestorePoint | Select-Object -Last 1).Description"
    )
    done = powershell(script)
    if done.returncode or b"Nigimi" not in done.stdout:
        text = (done.stderr or done.stdout).decode("utf-8", "replace").strip().splitlines()
        raise OSError(text[0] if text else tr("tool_point_fail"))
    return tr("tool_point_ok")


def system_files() -> str:
    """Проверка файлов Windows в отдельном окне: идёт долго, ход видно там же."""
    subprocess.Popen([winapi.system_exe("cmd.exe"), "/k", "title Nigimi: sfc && sfc /scannow"],
                     creationflags=0x10)  # своё окно консоли
    return tr("tool_sfc_ok")


@dataclass(frozen=True)
class Tool:
    key: str
    icon: str
    job: Callable[[], str]
    danger: bool = False  # спросить перед запуском
    reboot: bool = False


TOOLS = (
    Tool("audio", "volume-2", audio),
    Tool("video", "monitor-cog", video_driver),
    Tool("explorer", "app-window-mac", explorer, danger=True),
    Tool("dns_flush", "refresh-cw", dns_flush),
    Tool("standby", "memory-stick", standby),
    Tool("restore_point", "shield-check", restore_point),
    Tool("system_files", "scan-search", system_files),
    Tool("net_reset", "plug-zap", net_reset, danger=True, reboot=True),
)
BY_KEY = {tool.key: tool for tool in TOOLS}
