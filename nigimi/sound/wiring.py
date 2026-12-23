"""Подключение саундпада: голос идёт в виртуальный микрофон, а он становится в Windows основным.

Голос туда передаёт сама Windows, той же галочкой «Прослушивать с данного устройства», что есть
в её настройках звука. Поэтому голос не пропадёт, даже если программа упадёт.
Как было до нас, записано в журнале: выключили саундпад, и всё вернулось.
"""

from __future__ import annotations

from typing import Any

from ..core import log
from . import devices
from .cable import Cable
from .devices import RECORD

LOG = log.get("wiring")
KIND, KEY = "sound", "mic"


def connect(journal, mic: str, cable: Cable) -> None:
    known = journal.active(KIND, KEY)
    if known and known["before"]["mic"] != mic:
        disconnect(known)
        journal.drop(known["id"])
        known = None
    if not known:
        # основным мог остаться наш же виртуальный микрофон: возвращать надо настоящий
        record = [ident if ident != cable.exit else mic for ident in devices.mains(RECORD)]
        journal.open(KIND, KEY, {"mic": mic, "listen": list(devices.listening(mic)), "record": record}, cable=cable.exit)
    devices.listen(mic, True, cable.entry)
    devices.choose(cable.exit)


def connected(mic: str, cable: Cable) -> bool:
    return devices.listening(mic) == (True, cable.entry) and devices.main(RECORD) == cable.exit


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
    on, target = before["listen"]
    try:
        devices.listen(before["mic"], on, target)
    except OSError:
        LOG.warning("Микрофон отключён, его настройку не вернуть")
