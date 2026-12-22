"""Чтение и запись реестра с проверкой, что значение действительно легло."""

from __future__ import annotations

import sys
from typing import Any

if sys.platform == "win32":
    import winreg

    HIVES = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
    DWORD, SZ = winreg.REG_DWORD, winreg.REG_SZ
else:
    winreg = None
    HIVES = {}
    DWORD, SZ = 4, 1


class RegistryError(OSError):
    pass


def read(hive: str, path: str, name: str) -> tuple[Any, int] | None:
    """(значение, тип) или None, если значения нет."""
    try:
        with winreg.OpenKey(HIVES[hive], path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return winreg.QueryValueEx(key, name)
    except FileNotFoundError:
        return None


def write(hive: str, path: str, name: str, value: Any, kind: int) -> None:
    with winreg.CreateKeyEx(HIVES[hive], path, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
        winreg.SetValueEx(key, name, 0, kind, value)
    got = read(hive, path, name)
    if got is None or got[0] != value:
        raise RegistryError(f"{hive}\\{path}\\{name}: записала {value!r}, а там {got and got[0]!r}")


def delete(hive: str, path: str, name: str) -> None:
    try:
        with winreg.OpenKey(HIVES[hive], path, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
            winreg.DeleteValue(key, name)
    except FileNotFoundError:
        return
    if read(hive, path, name) is not None:
        raise RegistryError(f"{hive}\\{path}\\{name}: не удалилось")


def restore(hive: str, path: str, name: str, before: list | tuple | None) -> None:
    """Возвращает прежнее значение. None значит, что его не было."""
    if before is None:
        delete(hive, path, name)
    else:
        write(hive, path, name, before[0], before[1])


def subkeys(hive: str, path: str) -> list[str]:
    try:
        with winreg.OpenKey(HIVES[hive], path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except FileNotFoundError:
        return []


def values(hive: str, path: str) -> list[tuple[str, Any]]:
    try:
        with winreg.OpenKey(HIVES[hive], path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return [winreg.EnumValue(key, i)[:2] for i in range(winreg.QueryInfoKey(key)[1])]
    except FileNotFoundError:
        return []
