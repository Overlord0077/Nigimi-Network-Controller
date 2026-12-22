"""Журнал изменений: что было до нас и как это вернуть.

Запись появляется ДО изменения. Если посреди работы выключат свет, при следующем запуске
программа увидит незакрытую запись и вернёт всё на место.
"""

from __future__ import annotations

import copy
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from typing import Any

from . import log, paths

LOG = log.get("journal")
KEEP = 200


def _pack(value: Any) -> dict[str, str]:
    """В реестре бывают и двоичные значения, а JSON их не знает."""
    if isinstance(value, bytes):
        return {"bytes": value.hex()}
    raise TypeError(type(value))


def _unpack(value: dict) -> Any:
    return bytes.fromhex(value["bytes"]) if value.keys() == {"bytes"} else value


class Journal:
    def __init__(self) -> None:
        self._path = paths.machine_dir() / "journal.json"
        self._lock = threading.RLock()
        self._entries: list[dict[str, Any]] = []
        self._listeners: list = []
        self._protect()
        try:
            stored = json.loads(self._path.read_text(encoding="utf-8"), object_hook=_unpack)
            self._entries = [e for e in stored if isinstance(e, dict) and {"id", "kind", "key", "before"} <= e.keys()]
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            LOG.exception("Журнал не прочитался, откладываю его в сторону")
            try:
                os.replace(self._path, self._path.with_name("journal.broken.json"))
            except OSError:
                LOG.exception("Испорченный журнал не отложился")

    def _protect(self) -> None:
        """Менять журнал могут только администраторы: по нему программа пишет в реестр."""
        if sys.platform != "win32" or os.environ.get("NIGIMI_DATA"):
            return
        from ..system import winapi

        folder = str(self._path.parent)
        subprocess.run([winapi.system_exe("icacls.exe"), folder, "/inheritance:r", "/grant:r",
                        "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F", "*S-1-5-32-545:(OI)(CI)RX"],
                       capture_output=True, creationflags=0x08000000, check=False)

    def listen(self, listener) -> None:
        self._listeners.append(listener)

    def _save(self) -> None:
        extra = len(self._entries) - KEEP
        if extra > 0:
            closed = {e["id"] for e in [e for e in self._entries if not e["active"]][:extra]}
            self._entries = [e for e in self._entries if e["id"] not in closed]
        temp = self._path.with_suffix(".tmp")
        with open(temp, "w", encoding="utf-8") as file:
            json.dump(self._entries, file, ensure_ascii=False, indent=1, default=_pack)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, self._path)

    def _changed(self) -> None:
        for listener in list(self._listeners):
            listener()

    def open(self, kind: str, key: str, before: Any, **extra: Any) -> str:
        """Записывает исходное состояние. Повторное изменение того же места исходник не затирает."""
        with self._lock:
            known = self.active(kind, key)
            if known:
                known.update(extra, time=time.time())
                self._save()
                ident = known["id"]
            else:
                # по номеру закрывают и откатывают, поэтому совпасть он не может даже в одну миллисекунду
                ident = f"{int(time.time() * 1000):x}-{secrets.token_hex(8)}"
                self._entries.append({"id": ident, "kind": kind, "key": key, "before": copy.deepcopy(before),
                                      "time": time.time(), "active": True, **extra})
                self._save()
        self._changed()
        return ident

    def amend(self, ident: str, **fields: Any) -> None:
        """Дополняет открытую запись."""
        with self._lock:
            for entry in self._entries:
                if entry["id"] == ident:
                    entry.update(copy.deepcopy(fields))
                    self._save()
                    return

    def close(self, ident: str, state: str = "reverted") -> None:
        with self._lock:
            for entry in self._entries:
                if entry["id"] == ident and entry["active"]:
                    entry["active"] = False
                    entry["closed"] = time.time()
                    entry["state"] = state
                    break
            else:
                return
            self._save()
        self._changed()

    def drop(self, ident: str) -> None:
        """Убирает запись, если изменение так и не случилось."""
        with self._lock:
            self._entries = [e for e in self._entries if e["id"] != ident]
            self._save()
        self._changed()

    def active(self, kind: str, key: str) -> dict[str, Any] | None:
        with self._lock:
            return next((e for e in self._entries if e["active"] and e["kind"] == kind and e["key"] == key), None)

    def entries(self, only_active: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(e) for e in reversed(self._entries) if e["active"] or not only_active]
