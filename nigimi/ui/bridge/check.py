from __future__ import annotations

import subprocess
import threading
import time

from PySide6.QtCore import Property, QObject, Signal, Slot

from ...core import log
from ...core.i18n import explain, tr
from ...system import checkup, memory, procs, winapi
from ..models import DictListModel
from .base import Jobs
from .system import human

LOG = log.get("check")
ICONS = {"hertz": "monitor", "hertz_ok": "monitor-check", "driver": "gpu", "driver_ok": "gpu", "heat": "flame",
         "heat_ok": "thermometer", "ram_full": "memory-stick", "ram_ok": "memory-stick", "one_stick": "memory-stick",
         "slow_ram": "memory-stick", "little_ram": "memory-stick", "sticks_ok": "memory-stick", "sticks_bare_ok": "memory-stick", "no_swap": "layers",
         "swap_ok": "layers", "space": "hard-drive", "space_ok": "hard-drive", "hdd": "disc-3", "ssd_ok": "zap",
         "disk_sick": "heart-pulse", "disk_ok": "heart-pulse", "junk": "brush-cleaning", "restart": "power",
         "uptime": "power", "recording": "video-off", "tweaks": "sliders-horizontal", "tweaks_ok": "sliders-horizontal",
         "traces": "wrench", "guard": "shield-off", "startup": "rocket", "battery": "plug-zap", "vpn": "shield", "wifi": "wifi", "slow_cable": "cable",
         "net_ok": "cable", "game_heavy": "gamepad-2", "game_ok": "gamepad-2"}
WAIT = 5.0  # столько ждём, пока программа закроется сама


class Check(QObject):
    """Проверка компьютера одной кнопкой и список программ, занявших память."""

    changed = Signal()
    toast = Signal(str, str)

    def __init__(self, jobs: Jobs, app, stats, game, profiles, tweaks, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._app, self._stats, self._game = app, stats, game
        self._profiles, self._tweaks = profiles, tweaks
        self._state = "idle"
        self._progress = 0.0
        self._found: list[checkup.Finding] = []
        self._stop = threading.Event()
        self._rows = DictListModel({"key": "", "level": "", "icon_": "", "title": "", "text": "", "action": "",
                                    "button": ""}, "key", self)
        self._eaters = DictListModel({"exe": "", "name": "", "path": "", "size": 0.0, "count": 0, "busy": False,
                                      "locked": False}, "exe", self)

    # --- проверка ----------------------------------------------------------------------------------

    @Slot()
    def run(self) -> None:
        if self._state == "running":
            return
        self._stop.clear()
        self._state, self._progress = "running", 0.0
        self.changed.emit()
        now = self._game.current
        context = checkup.Context(
            playing=now[1].rpartition("\\")[0] if now else "", gpu_temp=self._stats.gpuTemp,
            iron=self._profiles.iron(), library=tuple(self._game.library))

        def progress(share: float) -> None:
            self._jobs.ui(lambda: self._step(share))

        def fail(error: Exception) -> None:
            self._state = "done" if self._found else "idle"
            self.toast.emit("bad", explain(error))
            self.changed.emit()

        self._jobs.run(lambda: checkup.run(context, progress, self._stop.is_set), self._took, fail)

    def _step(self, share: float) -> None:
        self._progress = share
        self.changed.emit()

    def _took(self, found: list[checkup.Finding]) -> None:
        self._found, self._state = found, "done"
        self._show()

    def _show(self) -> None:
        rows = []
        for number, finding in enumerate(self._found):
            facts = self._facts(finding.facts)
            text = tr(f"chk_{finding.key}_text", **facts) if finding.level != checkup.GOOD else ""
            if facts.get("who"):
                text += " " + tr("lag_who_memory", who=facts["who"])
            kind = finding.action.partition(":")[0]
            rows.append({"key": f"{number}{finding.key}", "level": finding.level, "icon_": ICONS[finding.key],
                         "title": tr(f"chk_{finding.key}", **facts), "text": text, "action": finding.action,
                         "button": tr(f"chk_do_{kind}") if kind else ""})
        self._rows.reset(rows)
        self.changed.emit()

    @staticmethod
    def _facts(facts: dict) -> dict:
        ready = dict(facts)
        if isinstance(ready.get("free"), int):
            ready["free"] = human(ready["free"])
        if ready.get("size", 0) > 100_000:  # байты, а не гигабайты планки памяти
            ready["size"] = human(ready["size"])
        ready["names"] = ", ".join(tr(f"tw_{key}") for key in ready.pop("tweaks", ()))
        ready["who"] = ", ".join(f"{name} {human(size)}" for name, size in ready.get("who", ()))
        return ready

    @Slot(str)
    def act(self, action: str) -> None:
        """Кнопка рядом с находкой."""
        kind, _, rest = action.partition(":")
        if kind == "page":
            page, _, tab = rest.partition(":")
            self._app.open(page, tab)
        elif kind == "profile":
            self._profiles.select(rest)
            self._app.open("profiles", "")
        elif kind == "url":
            self._app.openUrl(rest)
        elif kind == "tweak":
            self._tweaks.set(rest, True)
            self._found = [f for f in self._found if f.action != action]
            self._show()
        elif kind == "open" and winapi.WINDOWS:
            subprocess.Popen([winapi.explorer_exe(), rest])
        elif kind == "run" and winapi.WINDOWS:
            subprocess.Popen([winapi.system_exe(rest)])

    # --- кто занял память ----------------------------------------------------------------------------

    @Slot()
    def refreshMemory(self) -> None:
        own = self._game.current[0] if self._game.current else 0

        def look() -> list[dict]:
            rows = [(e, winapi.process_path(e.pids[0])) for e in memory.eaters()[:24]]
            return [{"exe": e.exe, "name": procs.title(e.exe, path), "path": path, "size": float(e.size),
                     "count": len(e.pids), "locked": own in e.pids or not memory.can_close(e.exe)} for e, path in rows]

        def took(rows: list[dict]) -> None:
            busy = {row["exe"] for row in self._eaters.rows() if row["busy"]}
            self._eaters.reset([{**row, "busy": row["exe"] in busy} for row in rows])
            self.changed.emit()

        self._jobs.run(look, took)

    @Slot(str)
    def close(self, exe: str) -> None:
        row = self._eaters.find(exe)
        if not row or row["busy"] or row["locked"]:
            return
        self._eaters.update(exe, busy=True)

        def work() -> str:
            pids = procs.by_exe().get(exe, [])
            if not memory.ask_to_close(pids):
                return "mem_no_window"
            until = time.monotonic() + WAIT
            while time.monotonic() < until:
                time.sleep(0.25)
                if exe not in procs.by_exe():
                    return "mem_closed"
            return "mem_asks"  # спрашивает про несохранённое или прячется в трей

        def finish(answer: str) -> None:
            self._eaters.update(exe, busy=False)
            self.toast.emit("ok" if answer == "mem_closed" else "info", tr(answer, name=row["name"]))
            self.refreshMemory()

        def fail(error: Exception) -> None:
            self._eaters.update(exe, busy=False)
            self.toast.emit("bad", explain(error))

        self._jobs.run(work, finish, fail)

    def relabel(self) -> None:
        self._show()

    def stop(self) -> None:
        self._stop.set()

    def _count(self, *levels: str) -> int:
        return sum(finding.level in levels for finding in self._found)

    state = Property(str, lambda self: self._state, notify=changed)
    progress = Property(float, lambda self: self._progress, notify=changed)
    rows = Property(QObject, lambda self: self._rows, constant=True)
    problems = Property(int, lambda self: self._count(checkup.BAD, checkup.WARN), notify=changed)
    tips = Property(int, lambda self: self._count(checkup.TIP), notify=changed)
    good = Property(int, lambda self: self._count(checkup.GOOD), notify=changed)
    eaters = Property(QObject, lambda self: self._eaters, constant=True)
