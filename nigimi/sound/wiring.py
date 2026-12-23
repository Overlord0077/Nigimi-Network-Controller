"""Подключение саундпада: голос идёт в виртуальный микрофон, а он становится в Windows основным.

Голос передаёт наш помощник (voice.py). Как было до нас, записано в журнале: выключили саундпад,
и всё вернулось. Пропал свет посреди работы: обычный микрофон вернёт сама Windows при входе.
"""

from __future__ import annotations

from typing import Any

from ..core import log
from ..system import registry
from . import devices
from .cable import Cable
from .devices import RECORD
from .voice import Voice

LOG = log.get("wiring")
KIND, KEY = "sound", "mic"
ONCE = r"Software\Microsoft\Windows\CurrentVersion\RunOnce"
NAME = "NigimiMic"


def connect(journal, mic: str, cable: Cable) -> Voice:
    known = journal.active(KIND, KEY)
    if known and known["before"]["mic"] != mic:
        disconnect(known)
        journal.drop(known["id"])
        known = None
    # основным мог остаться наш же виртуальный микрофон: возвращать надо настоящий
    record = known["before"]["record"] if known else [
        ident if ident != cable.exit else mic for ident in devices.mains(RECORD)]
    voice = Voice(mic, cable, record)
    try:
        voice.open()
        # галочка «Прослушивать» несёт голос в наушники мимо нас, а в 3.2.0-beta.1 её ставили мы сами
        loops = [(ident, target) for ident in (mic, cable.exit) for on, target in [devices.listening(ident)] if on]
        if not known:
            before = {"mic": mic, "record": record, "loops": [one for one in loops if one[1] != cable.entry]}
            journal.open(KIND, KEY, before, cable=cable.exit)
        for ident, _target in loops:
            devices.listen(ident, False)
        registry.write("HKCU", ONCE, NAME, voice.rescue(), registry.SZ)
        devices.choose(cable.exit)
    except OSError:  # без голоса виртуальный микрофон молчит, поэтому возвращаем обычный
        voice.close()
        if entry := journal.active(KIND, KEY):
            disconnect(entry)
            journal.drop(entry["id"])
        raise
    return voice


def connected(cable: Cable, voice: Voice | None) -> bool:
    return voice is not None and voice.alive() and devices.main(RECORD) == cable.exit


def disconnect(entry: dict[str, Any]) -> None:
    """Возвращает обычный микрофон. Что человек успел поменять сам, не трогает."""
    before, ours = entry["before"], entry.get("cable", "")
    alive = [one.ident for one in devices.every(RECORD) if one.ident != ours]
    for role, ident in enumerate(before["record"]):
        if devices.main(RECORD, role) != ours:
            continue
        back = next((one for one in (ident, before["mic"], *alive) if one in alive), "")
        if back:
            devices.choose(back, (role,))
    registry.delete("HKCU", ONCE, NAME)
    if "listen" in before:  # запись от 3.2.0-beta.1: галочку ставили мы, снимаем
        _listen(before["mic"], *before["listen"])
    for ident, target in before.get("loops", []):
        _listen(ident, True, target)


def _listen(ident: str, on: bool, target: str) -> None:
    try:
        devices.listen(ident, on, target)
    except OSError:
        LOG.warning("Микрофон отключён, его настройку не вернуть")
