"""Виртуальный микрофон VB-CABLE: ставим готовый драйвер его автора и убираем, когда просят.

Свой звуковой драйвер Windows без подписи Microsoft не примет, а этот подписан. Архив лежит
рядом с программой ровно таким, каким его раздаёт автор. Ставится только по кнопке.
"""

from __future__ import annotations

import hashlib
import io
import secrets
import shutil
import subprocess
import time
import zipfile
from dataclasses import dataclass

from ..core import log, paths
from ..core.i18n import tr
from . import devices
from .devices import PLAY, RECORD, Device

LOG = log.get("cable")
ARCHIVE = "VBCABLE_Driver_Pack46.zip"
SUM = "bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90"
SETUP = "VBCABLE_Setup_x64.exe"
HOME = "https://www.vb-cable.com"
MARK = "VB-Audio Virtual Cable"


@dataclass(frozen=True)
class Cable:
    entry: str  # сюда играют: в Windows это наушники «CABLE Input»
    exit: str  # отсюда слышно: это и есть микрофон «CABLE Output»


def is_ours(device: Device) -> bool:
    return MARK in device.name


def _ends(states: int) -> tuple[list[Device], list[Device]]:
    # у драйвера есть ещё вход на 16 каналов, обычные программы его не понимают
    entries = [one for one in devices.every(PLAY, states) if is_ours(one) and "16" not in one.name.partition("(")[0]]
    return entries, [one for one in devices.every(RECORD, states) if is_ours(one)]


def find() -> Cable | None:
    """Виртуальный микрофон, если он уже стоит. Чужая установка тоже годится."""
    entries, exits = _ends(devices.ACTIVE)
    return Cable(entries[0].ident, exits[0].ident) if entries and exits else None


def _wake() -> Cable | None:
    """Драйвер стоит, но его устройства выключили в панели «Звук»: включаем обратно."""
    entries, exits = _ends(devices.ACTIVE | devices.DISABLED)
    if not entries or not exits:
        return None
    for one in (entries[0], exits[0]):
        devices.enable(one.ident)
    return _wait(5)


def _wait(seconds: float) -> Cable | None:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if found := find():
            return found
        time.sleep(0.25)
    return None


def _setup(*keys: str) -> int:
    data = (paths.bin_dir() / ARCHIVE).read_bytes()
    if hashlib.sha256(data).hexdigest() != SUM:
        raise OSError(tr("snd_cable_broken"))
    folder = paths.machine_dir() / f"cable-{secrets.token_hex(4)}"  # писать сюда могут только администраторы
    folder.mkdir()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as pack:
            pack.extractall(folder)
        done = subprocess.run([str(folder / SETUP), *keys], cwd=folder, timeout=150, creationflags=0x08000000, check=False)
        LOG.info("Установщик VB-CABLE %s: код %s", keys, done.returncode)
        return done.returncode
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def install() -> Cable:
    """Ставит драйвер и ждёт, пока Windows покажет его устройства."""
    if found := find() or _wake():
        return found
    before = {flow: devices.mains(flow) for flow in (PLAY, RECORD)}
    code = _setup("-i", "-h")
    found = _wait(25)
    if found is None:
        raise OSError(tr("snd_cable_missing", code=code))
    # новое устройство Windows любит сразу делать основным: тогда пропал бы звук в наушниках
    time.sleep(1.5)
    for flow, idents in before.items():
        for role, ident in enumerate(idents):
            if ident and devices.main(flow, role) != ident:
                devices.choose(ident, (role,))
    return found


def remove() -> None:
    _setup("-u", "-h")
    until = time.monotonic() + 20
    while find():
        if time.monotonic() > until:
            raise OSError(tr("snd_cable_stays"))
        time.sleep(0.25)
