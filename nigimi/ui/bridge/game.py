from __future__ import annotations

import threading
import time

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot

from ...core import log
from ...core.config import Config
from ...core.i18n import explain, tr
from ...net import ping
from ...system import fps, games, procs, winapi
from ...system.gamemode import FAIL, GameMode
from ..models import DictListModel
from .base import Jobs

LOG = log.get("game")
ICONS = {"power": "zap", "windows": "gamepad-2", "eco": "leaf", "memory": "memory-stick", "updates": "cloud-download", "net": "wifi"}
SEGMENT = 12.0  # длина одного отрезка замера, секунд
SETTLE = 2.5  # даём Windows успокоиться после переключения


class Game(QObject):
    """Игровой режим, список игр, фоновые программы и честный замер."""

    changed = Signal()
    benchChanged = Signal()
    toast = Signal(str, str)

    def __init__(self, config: Config, jobs: Jobs, journal, net, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._jobs = jobs
        self._net = net
        self.mode = GameMode(config, journal, net.session_rules, self._from_step)
        self._detector = games.Detector()
        self._library: list[games.Game] = []
        self._current: tuple[int, str, str] | None = None
        self._auto_started = False
        self._declined = ""  # игра, для которой человек сам выключил режим
        self._misses = 0
        self._busy = False
        self._looking = False
        self._steps = DictListModel({"key": "", "icon_": "", "on": True, "state_": "", "detail": ""}, "key", self)
        self._games = DictListModel({"key": "", "name": "", "path": "", "source": "", "running": False}, "key", self)
        self._background = DictListModel({"exe": "", "name": "", "path": "", "eco": True, "net": 0, "count": 0},
                                         "exe", self)
        self._bench = {"state": "idle", "stage": 0, "progress": 0.0, "text": "", "result": {}}
        self._bench_stop = threading.Event()
        self._refresh_steps()
        self._timer = QTimer(self)
        self._timer.setInterval(3000)
        self._timer.timeout.connect(self._look)

    def start(self) -> None:
        self.reload()
        self._timer.start()

    # --- шаги -------------------------------------------------------------------------------

    def _refresh_steps(self) -> None:
        known = {row["key"]: row for row in self._steps.rows()}
        self._steps.reset([{"key": key, "icon_": ICONS[key], "on": self._config[f"game_{key}"],
                            "state_": known.get(key, {}).get("state_", ""),
                            "detail": known.get(key, {}).get("detail", "")} for key in GameMode.STEPS])

    def _from_step(self, key: str, state: str, detail: str) -> None:
        self._jobs.ui(lambda: self._steps.update(key, state_=state, detail=explain(detail) if detail else ""))

    @Slot(str, bool)
    def setStep(self, key: str, on: bool) -> None:
        self._config[f"game_{key}"] = on
        self._refresh_steps()
        if self.mode.active:
            self.toast.emit("info", tr("game_next_time"))

    # --- включение ----------------------------------------------------------------------------

    @Slot()
    def toggle(self) -> None:
        if self._busy or self._bench["state"] == "running":
            return
        if self.mode.active:
            self._declined = self._current[1].lower() if self._current else ""
            self._switch(False)
        else:
            self._declined = ""
            self._switch(True, auto=False)

    def _switch(self, on: bool, auto: bool = False) -> None:
        self._busy = True
        self.changed.emit()

        def finish(problems) -> None:
            self._busy = False
            self._auto_started = on and auto
            failed = [row for row in self._steps.rows() if row["state_"] == FAIL]
            if on and failed:
                self.toast.emit("warn", tr("game_on_part", n=len(failed)))
            elif on:
                self.toast.emit("ok", tr("game_on_auto", name=self.gameName) if auto and self._current else tr("game_on"))
            elif problems:
                self.toast.emit("bad", tr("game_off_part", error=explain(problems[0])))
            else:
                self.toast.emit("ok", tr("game_off"))
            self.changed.emit()

        def fail(error: Exception) -> None:
            self._busy = False
            self.toast.emit("bad", explain(error))
            self.changed.emit()

        self._jobs.run(self.mode.start if on else self.mode.stop, finish, fail)

    def _look(self) -> None:
        if self._looking or self._bench["state"] == "running":
            return
        self._looking = True

        def look():
            found = self._detector.find()
            winapi.keep_closed(games.rooms(found, self._library))
            if self.mode.active:
                self.mode.keep()
            return found, self._detector.sure

        def failed(_error: Exception) -> None:
            self._looking = False

        self._jobs.run(look, lambda seen: self._seen(*seen), failed)

    def _seen(self, found: tuple[int, str, str] | None, sure: bool = True) -> None:
        """sure: точно игра. Ради незнакомой программы во весь экран режим сам не включается, но полоска и FPS есть."""
        self._looking = False
        if found is None and self._current and self._misses < 1:
            self._misses += 1  # игра могла перезапуститься, ждём ещё один заход
            return
        self._misses = 0
        if found != self._current:
            self._current = found
            for row in self._games.rows():
                self._games.update(row["key"], running=bool(found) and row["name"] == found[2])
            self.changed.emit()
        if self._busy:
            return
        if found and sure and not self.mode.active and self._config["game_auto"] and found[1].lower() != self._declined:
            self._switch(True, auto=True)
        elif not found:
            self._declined = ""
            if self.mode.active and self._auto_started:
                self._switch(False)

    # --- список игр ------------------------------------------------------------------------------

    @Slot()
    def reload(self) -> None:
        self._jobs.run(games.library, self._took_library)

    def _took_library(self, found: list[games.Game]) -> None:
        own = [games.Game(row.get("name", "?"), "", "custom", str(row.get("path", "")).lower())
               for row in self._config["games"] if isinstance(row, dict)]
        self._library = found + own
        self._detector.configure(self._library, set(self._config["games_ignored"]))
        ignored = set(self._config["games_ignored"])
        rows, seen = [], set()
        for game in sorted(self._library, key=lambda g: g.name.lower()):
            key = game.exe or game.folder
            if key in seen or key in ignored:
                continue
            seen.add(key)
            rows.append({"key": key, "name": game.name, "path": game.art or game.exe, "source": game.source,
                         "running": bool(self._current) and self._current[2] == game.name})
        self._games.reset(rows)
        self.changed.emit()

    @Slot(QUrl)
    def addGame(self, url: QUrl) -> None:
        path = url.toLocalFile().replace("/", "\\")
        if not path.lower().endswith(".exe"):
            self.toast.emit("warn", tr("net_not_exe"))
            return
        name = winapi.file_title(path) or path.rsplit("\\", 1)[-1][:-4]
        own = [row for row in self._config["games"] if row.get("path", "").lower() != path.lower()]
        self._config["games"] = own + [{"name": name, "path": path}]
        self._config["games_ignored"] = [p for p in self._config["games_ignored"] if p != path.lower()]
        self.reload()
        self.toast.emit("ok", tr("game_added", name=name))

    @Slot(str)
    def removeGame(self, key: str) -> None:
        own = [row for row in self._config["games"] if row.get("path", "").lower() != key]
        if len(own) != len(self._config["games"]):
            self._config["games"] = own
        else:
            self._config["games_ignored"] = self._config["games_ignored"] + [key]
        self.reload()

    # --- фоновые программы ---------------------------------------------------------------------------

    @Slot()
    def refreshBackground(self) -> None:
        def look():
            rows = self.mode.background()
            return [{**row, "path": winapi.process_path(row["pids"][0]), "count": len(row["pids"])} for row in rows]

        self._jobs.run(look, self._background.reset)

    @Slot(str, str, "QVariant")
    def setBackground(self, exe: str, field: str, value) -> None:
        row = self._background.find(exe)
        if row is None or field not in ("eco", "net"):
            return
        value = bool(value) if field == "eco" else int(value) % 3
        own = self._config["background"]
        own[exe] = {"eco": row["eco"], "net": row["net"], "name": row["name"], **own.get(exe, {}), field: value}
        self._config["background"] = own
        self._background.update(exe, **{field: value})

    @Slot(QUrl)
    def addBackground(self, url: QUrl) -> None:
        path = url.toLocalFile().replace("/", "\\")
        exe = path.rsplit("\\", 1)[-1].lower()
        if not exe.endswith(".exe") or exe in procs.UNTOUCHABLE:
            self.toast.emit("warn", tr("net_locked") if exe in procs.UNTOUCHABLE else tr("net_not_exe"))
            return
        own = self._config["background"]
        own[exe] = {"eco": True, "net": procs.FREE, "name": winapi.file_title(path) or exe[:-4]}
        self._config["background"] = own
        self.refreshBackground()
        if exe not in procs.by_exe():
            self.toast.emit("info", tr("game_bg_later", name=own[exe]["name"]))

    # --- замер ------------------------------------------------------------------------------------------

    @Slot()
    def startBench(self) -> None:
        if self._bench["state"] == "running" or self._busy:
            return
        if not self._current:
            self.toast.emit("warn", tr("bench_no_game"))
            return
        self._bench_stop.clear()
        self._set_bench(state="running", stage=0, progress=0.0, text=tr("bench_wait"), result={})
        pid = self._current[0]
        was = self.mode.active
        self._jobs.run(lambda: self._measure(pid, was), self._bench_done, self._bench_failed)

    @Slot()
    def cancelBench(self) -> None:
        self._bench_stop.set()

    def _set_bench(self, **values) -> None:
        self._bench = {**self._bench, **values}
        self.benchChanged.emit()

    def _measure(self, pid: int, was: bool) -> dict:
        """Чередует «выключено, включено» дважды, чтобы сцена в игре не подыграла одной стороне."""
        order = (False, True, False, True)
        parts: dict[bool, list[tuple[fps.Frames, dict]]] = {False: [], True: []}
        total = len(order) * (SETTLE + SEGMENT)
        pinger = ping.Pinger()
        target = next((t for t in ping.TARGETS if pinger.ping(t) >= 0), ping.TARGETS[0])
        started = time.monotonic()

        def pause(seconds: float, samples: list[float] | None = None) -> None:
            until = time.monotonic() + seconds
            while time.monotonic() < until:
                if self._bench_stop.is_set():
                    raise InterruptedError
                if samples is not None:
                    samples.append(pinger.ping(target))
                share = min(0.99, (time.monotonic() - started) / total)
                self._jobs.ui(lambda: self._set_bench(progress=share))
                self._bench_stop.wait(0.35)

        try:
            for stage, on in enumerate(order):
                self._jobs.ui(lambda stage=stage, on=on: self._set_bench(
                    stage=stage, text=tr("bench_on") if on else tr("bench_off")))
                self.mode.start() if on else self.mode.stop()
                pause(SETTLE)
                record, samples = fps.Recorder(pid, SEGMENT), []
                try:
                    pause(SEGMENT, samples)
                    parts[on].append((record.finish(), ping.summary(samples)))
                finally:
                    record.cancel()
        finally:
            pinger.close()
            self.mode.start() if was else self.mode.stop()
        return self._compare(parts)

    @staticmethod
    def _compare(parts: dict[bool, list[tuple[fps.Frames, dict]]]) -> dict:
        def mean(values: list[float]) -> float:
            good = [v for v in values if v >= 0]
            return sum(good) / len(good) if good else -1.0

        out = {}
        for on, name in ((False, "off"), (True, "on")):
            frames = [f for f, _ in parts[on]]
            out[name] = {"fps": mean([f.fps for f in frames]), "low": mean([f.low for f in frames]),
                         "ping": mean([p["ping"] for _, p in parts[on]]),
                         "jitter": mean([p["jitter"] for _, p in parts[on]])}
        spread = [abs(a[0].fps - b[0].fps) for a, b in (parts[False], parts[True]) if a[0].fps and b[0].fps]
        base = out["off"]["fps"]
        gain = 100 * (out["on"]["fps"] - base) / base if base > 0 else 0.0
        noise = 100 * max(spread, default=0.0) / base if base > 0 else 0.0
        # разницу признаём, только если она больше разброса между одинаковыми отрезками
        out["gain"] = gain
        out["noise"] = noise
        out["frames"] = base > 0
        out["verdict"] = ("none" if not base > 0 else "better" if gain > max(3.0, noise)
                          else "worse" if gain < -max(3.0, noise) else "same")
        return out

    def _bench_done(self, result: dict) -> None:
        self._set_bench(state="done", progress=1.0, text="", result=result)
        self.changed.emit()

    def _bench_failed(self, error: Exception) -> None:
        if isinstance(error, InterruptedError):
            self._set_bench(state="idle", progress=0.0, text="")
        else:
            self._set_bench(state="idle", progress=0.0, text="")
            self.toast.emit("bad", tr("bench_fail", error=explain(error)))
        self.changed.emit()

    def close(self) -> None:
        self._timer.stop()
        self._bench_stop.set()
        self.mode.stop()

    @property
    def library(self) -> list[games.Game]:
        return self._library

    @property
    def current(self) -> tuple[int, str, str] | None:
        return self._current

    active = Property(bool, lambda self: self.mode.active, notify=changed)
    busy = Property(bool, lambda self: self._busy, notify=changed)
    gameName = Property(str, lambda self: self._current[2] if self._current else "", notify=changed)
    gamePath = Property(str, lambda self: self._current[1] if self._current else "", notify=changed)
    gameCount = Property(int, lambda self: self._games.rowCount(), notify=changed)
    steps = Property(QObject, lambda self: self._steps, constant=True)
    games = Property(QObject, lambda self: self._games, constant=True)
    background = Property(QObject, lambda self: self._background, constant=True)
    benchState = Property(str, lambda self: self._bench["state"], notify=benchChanged)
    benchStage = Property(int, lambda self: self._bench["stage"], notify=benchChanged)
    benchProgress = Property(float, lambda self: self._bench["progress"], notify=benchChanged)
    benchText = Property(str, lambda self: self._bench["text"], notify=benchChanged)
    benchResult = Property("QVariantMap", lambda self: self._bench["result"], notify=benchChanged)
