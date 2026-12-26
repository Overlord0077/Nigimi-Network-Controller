"""Где лежат файлы программы, настройки пользователя и общие данные."""

from __future__ import annotations

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))


def package_dir() -> Path:
    """Папка пакета nigimi: и в исходниках, и внутри собранного exe."""
    if FROZEN:
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "nigimi"
    return Path(__file__).resolve().parent.parent


def app_dir() -> Path:
    """Папка установленной программы (рядом с Nigimi.exe)."""
    return Path(sys.executable).parent if FROZEN else package_dir().parent


def bin_dir() -> Path:
    """Помощники рядом с программой: WinDivert, PresentMon, VB-CABLE и наши nigimi_voice, nigimi_bench и nigimi_cam."""
    override = os.environ.get("NIGIMI_BIN")
    if override:
        return Path(override)
    return (package_dir().parent if FROZEN else package_dir().parent) / "bin"


def user_dir() -> Path:
    """Настройки текущего пользователя."""
    override = os.environ.get("NIGIMI_DATA")
    if override:
        base = Path(override) / "user"
    else:
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "Nigimi"
    base.mkdir(parents=True, exist_ok=True)
    return base


def machine_dir() -> Path:
    """Журнал изменений системы. Лежит там, куда обычная программа без прав записать не может."""
    override = os.environ.get("NIGIMI_DATA")
    if override:
        base = Path(override) / "machine"
    else:
        base = Path(os.environ.get("PROGRAMDATA") or Path.home() / ".local" / "share") / "Nigimi"
    base.mkdir(parents=True, exist_ok=True)
    return base


def command(*args: str) -> list[str]:
    """Команда, которой программа запускает саму себя с другими ключами."""
    if FROZEN:
        return [sys.executable, *args]
    return [sys.executable, "-m", "nigimi", *args]
