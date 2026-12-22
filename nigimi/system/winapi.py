"""Тонкая обёртка над Windows API: только то, что нужно программе."""

from __future__ import annotations

import ctypes
import os
import sys
import uuid
from collections.abc import Iterable
from ctypes import wintypes as w
from functools import lru_cache

WINDOWS = sys.platform == "win32"


class GUID(ctypes.Structure):
    _fields_ = [("d1", ctypes.c_uint32), ("d2", ctypes.c_uint16), ("d3", ctypes.c_uint16), ("d4", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, text: str) -> "GUID":
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)

    def __str__(self) -> str:
        return str(uuid.UUID(bytes_le=bytes(self)))


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
        ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", w.LONG), ("dwFlags", w.DWORD),
        ("szExeFile", w.WCHAR * 260),
    ]


if WINDOWS:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    iphlpapi = ctypes.WinDLL("iphlpapi", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")

    kernel32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel32.OpenProcess.restype = w.HANDLE
    kernel32.CloseHandle.argtypes = [w.HANDLE]
    kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    kernel32.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = w.HANDLE
    kernel32.Process32FirstW.argtypes = [w.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.GetCurrentProcess.restype = w.HANDLE

    advapi32.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
    advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

INVALID_HANDLE = ctypes.c_void_p(-1).value
PROCESS_QUERY_LIMITED = 0x1000


class WinError(OSError):
    """Ошибка Windows с понятным текстом."""

    def __init__(self, where: str, code: int):
        # коды сетевого фильтра вида 0x8032000C больше обычного целого, и без перевода терялась сама ошибка
        text = ctypes.FormatError(ctypes.c_int32(code).value).strip() if WINDOWS else ""
        number = code if 0 <= code < 0x10000 else hex(code & 0xFFFFFFFF)
        super().__init__(code, f"{where}: {text} (код {number})")
        self.where = where
        self.code = code
        self.said = f"{text} ({number})" if text else ""


def is_admin() -> bool:
    if not WINDOWS:
        return False
    try:
        return bool(shell32.IsUserAnAdmin())
    except OSError:
        return False


def processes() -> dict[int, tuple[str, int]]:
    """Снимок процессов: PID -> (имя exe в нижнем регистре, PID родителя). Занимает пару миллисекунд."""
    out: dict[int, tuple[str, int]] = {}
    if not WINDOWS:
        return out
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)
    if snap in (None, INVALID_HANDLE):
        raise WinError("CreateToolhelp32Snapshot", ctypes.get_last_error())
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            out[entry.th32ProcessID] = (entry.szExeFile.lower(), entry.th32ParentProcessID)
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return out


def process_path(pid: int) -> str:
    """Полный путь к exe процесса или пустая строка, если Windows его не отдаёт."""
    if not WINDOWS or pid <= 4:
        return ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED, False, pid)
    if not handle:
        return ""
    try:
        size = w.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


_closed: tuple[str, ...] = ()


def keep_closed(folders: Iterable[str]) -> None:
    """Папки запущенной игры. Пока она идёт, программа не открывает оттуда ни одного файла, даже ради значка."""
    global _closed
    _closed = tuple(folder.lower().rstrip("\\") + "\\" for folder in folders if len(folder) > 3)


def may_open(path: str) -> bool:
    return not path.lower().startswith(_closed) if _closed else True


def file_title(path: str) -> str:
    """Название программы из свойств файла: «Google Chrome» вместо chrome.exe."""
    return _file_title(path) if WINDOWS and path and may_open(path) else ""


@lru_cache(maxsize=512)
def _file_title(path: str) -> str:
    version = ctypes.WinDLL("version")
    size = version.GetFileVersionInfoSizeW(ctypes.c_wchar_p(path), None)
    if not size:
        return ""
    data = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(ctypes.c_wchar_p(path), 0, size, data):
        return ""
    pointer, length = ctypes.c_void_p(), ctypes.c_uint()
    if not version.VerQueryValueW(data, "\\VarFileInfo\\Translation", ctypes.byref(pointer), ctypes.byref(length)):
        return ""
    if length.value < 4:
        return ""
    lang, page = ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint16 * 2)).contents
    for field in ("FileDescription", "ProductName"):
        query = f"\\StringFileInfo\\{lang:04x}{page:04x}\\{field}"
        if version.VerQueryValueW(data, query, ctypes.byref(pointer), ctypes.byref(length)) and length.value > 1:
            text = ctypes.wstring_at(pointer.value).strip()
            if text:
                return text[:60]
    return ""


def system_exe(name: str) -> str:
    """Полный путь к системной утилите: программа с правами администратора не должна искать её в PATH."""
    root = os.environ.get("SystemRoot", r"C:\Windows")
    return os.path.join(root, "System32", name)


def explorer_exe() -> str:
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")


def powershell_exe() -> str:
    root = os.environ.get("SystemRoot", r"C:\Windows")
    return os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")


def known_folder(ident: str) -> str:
    """Папка пользователя по её номеру: «Документы» могли перенести на другой диск или в OneDrive."""
    if not WINDOWS:
        return ""
    found = ctypes.c_wchar_p()
    if shell32.SHGetKnownFolderPath(ctypes.byref(GUID.of(ident)), 0, None, ctypes.byref(found)):
        return ""
    try:
        return found.value or ""
    finally:
        ctypes.windll.ole32.CoTaskMemFree(found)


DOCUMENTS = "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"
DOWNLOADS = "{374DE290-123F-4565-9164-39C4925E467B}"


def own_sid() -> str:
    """Личный номер учётной записи, от имени которой работает программа."""
    token, size, text = w.HANDLE(), w.DWORD(), ctypes.c_void_p()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x8, ctypes.byref(token)):
        raise WinError("Учётная запись", ctypes.get_last_error())
    try:
        advapi32.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        owner = ctypes.create_string_buffer(size.value)
        if not advapi32.GetTokenInformation(token, 1, owner, size, ctypes.byref(size)):
            raise WinError("Учётная запись", ctypes.get_last_error())
        sid = ctypes.c_void_p.from_buffer(owner)
        if not advapi32.ConvertSidToStringSidW(sid, ctypes.byref(text)):
            raise WinError("Учётная запись", ctypes.get_last_error())
        try:
            return ctypes.wstring_at(text)
        finally:
            kernel32.LocalFree(text)
    finally:
        kernel32.CloseHandle(token)
