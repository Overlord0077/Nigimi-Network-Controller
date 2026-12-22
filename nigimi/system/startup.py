"""Автозагрузка: что запускается вместе с Windows. Включает и выключает так же, как диспетчер задач."""

from __future__ import annotations

import os
import re
import struct
import time
from dataclasses import dataclass
from pathlib import Path

from ..core import log
from . import registry, winapi

LOG = log.get("startup")
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN32 = r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
BINARY = 3
# куст, где записана программа, и раздел, где диспетчер задач хранит переключатель
SOURCES = (("HKCU", RUN, "Run"), ("HKLM", RUN, "Run"), ("HKLM", RUN32, "Run32"))
OURS = re.compile(r"nigimi", re.I)


@dataclass(frozen=True)
class Entry:
    key: str  # куст|раздел|имя
    name: str
    path: str
    on: bool


def program(command: str) -> str:
    """Путь к exe из строки запуска: в кавычках, без кавычек и с переменными."""
    text = os.path.expandvars(command.strip())
    if text.startswith('"'):
        return text[1:].partition('"')[0]
    found = re.match(r"(.+?\.(?:exe|bat|cmd|vbs|lnk))(?:\s|$)", text, re.I)
    return found.group(1) if found else text.partition(" ")[0]


def switched_on(flag: bytes | None) -> bool:
    """Чётный первый байт: включено. Нет записи: тоже включено."""
    return not flag or flag[0] % 2 == 0


def _flag(hive: str, section: str, name: str) -> bytes | None:
    found = registry.read(hive, f"{APPROVED}\\{section}", name)
    return bytes(found[0]) if found and found[0] else None


def _folders() -> list[tuple[str, Path]]:
    tail = Path("Microsoft", "Windows", "Start Menu", "Programs", "Startup")
    return [("HKCU", Path(os.environ.get("APPDATA", "")) / tail), ("HKLM", Path(os.environ.get("PROGRAMDATA", "")) / tail)]


def entries() -> list[Entry]:
    out = []
    for hive, path, section in SOURCES:
        for name, command in registry.values(hive, path):
            if name and isinstance(command, str) and not OURS.search(command):
                exe = program(command)
                out.append(Entry(f"{hive}|{section}|{name}", winapi.file_title(exe) or name, exe,
                                 switched_on(_flag(hive, section, name))))
    for hive, folder in _folders():
        try:
            links = [item for item in folder.iterdir() if item.is_file() and item.name.lower() != "desktop.ini"]
        except OSError:
            continue
        for link in links:
            if not OURS.search(link.name):
                out.append(Entry(f"{hive}|StartupFolder|{link.name}", link.stem, str(link),
                                 switched_on(_flag(hive, "StartupFolder", link.name))))
    return sorted(out, key=lambda e: (not e.on, e.name.lower()))


def _place(key: str) -> tuple[str, str, str]:
    hive, section, name = key.split("|", 2)
    return hive, f"{APPROVED}\\{section}", name


def switch(key: str, on: bool) -> None:
    hive, path, name = _place(key)
    moment = int((time.time() + 11644473600) * 10 ** 7)  # время Windows: сотни наносекунд с 1601 года
    registry.write(hive, path, name, struct.pack("<IQ", 2 if on else 3, 0 if on else moment), BINARY)


def undo(entry: dict) -> None:
    registry.restore(*_place(entry["key"]), entry["before"])


class StartupBox:
    """Переключает автозагрузку и записывает в журнал, как было."""

    def __init__(self, journal) -> None:
        self._journal = journal

    def set(self, key: str, name: str, on: bool) -> None:
        entry = self._journal.active("startup", key)
        if entry and switched_on(entry["before"] and bytes(entry["before"][0])) == on:
            undo(entry)  # вернули то, что было до нас
            self._journal.close(entry["id"])
            return
        before = registry.read(*_place(key))
        ident = self._journal.open("startup", key, before, name=name)
        try:
            switch(key, on)
        except Exception:
            if not entry:
                self._journal.drop(ident)
            raise
