from __future__ import annotations

import threading
import time
from collections import deque

from PySide6.QtCore import Property, QObject, Signal

from ...core import log
from ...net import ping as icmp
from ...system import fps, metrics, screen, winapi
from ...system.blackbox import Box, Sample
from .base import Jobs

LOG = log.get("stats")
POINTS = 60
GB = 1024 ** 3
START = {"cpu": 0.0, "core": 0.0, "ram": 0.0, "ram_used": 0, "ram_total": 0, "down": 0.0, "up": 0.0, "gpu": -1.0,
         "gpu_temp": 0.0, "gpu_used": 0, "gpu_total": 0, "gpu_hot": False, "disk": 0.0, "paging": 0.0, "commit": 0.0}


class Stats(QObject):
    """Живые цифры. Пока никто не смотрит, замеры стоят и процессор не тратится."""

    changed = Signal()
    named = Signal()
    froze = Signal(object)  # игра подвисла: событие из чёрного ящика

    def __init__(self, jobs: Jobs, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._data = dict(START)
        self._frames = fps.Now()
        self._ping = icmp.summary([])
        self._router = -1.0
        self._names = ("", "")
        self._history = {key: deque([0.0] * 2, maxlen=POINTS)
                         for key in ("cpu", "gpu", "ram", "down", "up", "ping", "fps")}
        self.pings = icmp.PingWatch(POINTS)
        self.box = Box()
        self.hertz = 0
        self.playing = False  # окно игры впереди
        self._game = 0
        self._live: fps.Live | None = None
        self._retry = 0.0
        self._wanted = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="stats", daemon=True)
        self._watchers: set[str] = set()

    def start(self) -> None:
        self._thread.start()

    def watch(self, who: str, on: bool) -> None:
        """Окно, мини-панель и чёрный ящик по очереди просят цифры."""
        (self._watchers.add if on else self._watchers.discard)(who)
        if self._watchers:
            self._wanted.set()
            self.pings.start()
        else:
            self._wanted.clear()
            self.pings.stop()

    def follow(self, pid: int) -> None:
        """Чьи кадры считать. 0: ничьи."""
        self._game, self._retry = pid, 0.0

    def see(self, playing: bool, hertz: int) -> None:
        """Впереди ли окно игры и какая частота у её монитора."""
        self.playing = playing
        if hertz and hertz != self.hertz:
            self.hertz = hertz
            self.changed.emit()

    # --- поток замеров -------------------------------------------------------------------------

    def _loop(self) -> None:
        try:
            meter = metrics.Metrics()
        except Exception:  # noqa: BLE001
            LOG.exception("Замеры не запустились")
            return
        self._jobs.ui(lambda: self._set_names(meter.cpu_name, meter.gpu_name))
        while not self._stop.is_set():
            if not self._wanted.wait(1.0):
                self._count_frames(0)
                continue
            try:
                self._second(meter)
            except Exception:  # noqa: BLE001
                LOG.exception("Замер не удался")
            self._stop.wait(1.0)
        self._count_frames(0)
        meter.close()

    def _second(self, meter: metrics.Metrics) -> None:
        data, frames = meter.read(), self._count_frames(self._game)
        inside = list(self.pings.server) if self.pings.goal else []
        samples = inside or self.pings.internet
        routers, loss = list(self.pings.router), self.pings.loss()
        event = self.box.add(Sample(
            at=time.time(), fps=frames.fps, low=frames.low, worst=frames.worst, cpu=data["cpu"], core=data["core"],
            gpu=data["gpu"], temp=data["gpu_temp"], hot=data["gpu_hot"],
            vram=100 * data["gpu_used"] / data["gpu_total"] if data["gpu_total"] else 0.0, ram=data["ram"],
            free=data["ram_total"] - data["ram_used"], commit=data["commit"], paging=data["paging"],
            disk=data["disk"], down=data["down"], up=data["up"], ping=samples[-1] if samples else 0.0,
            router=routers[-1] if routers else 0.0, loss=self.pings.loss(10), playing=self.playing))
        self._jobs.ui(lambda: self._take(data, frames, samples, routers, loss))
        if event:
            self._jobs.ui(lambda: self.froze.emit(event))

    def _count_frames(self, pid: int) -> fps.Now:
        """Держит PresentMon рядом с нужной игрой. Если он закрылся, пробует снова не чаще раза в 15 секунд."""
        live = self._live
        if live and (live.pid != pid or not live.alive):
            # игра сменилась: новую считаем сразу. Счётчик закрылся сам: даём ему отдохнуть
            self._retry = time.monotonic() + 15 if live.pid == pid else 0.0
            live.stop()
            self._live = live = None
        if pid and live is None and winapi.WINDOWS and time.monotonic() >= self._retry:
            try:
                self._live = live = fps.Live(pid)
            except OSError:
                LOG.exception("Счётчик кадров не запустился")
                self._retry = time.monotonic() + 60
        return live.read() if live else fps.Now()

    # --- главный поток ---------------------------------------------------------------------------

    def _set_names(self, cpu: str, gpu: str) -> None:
        self._names = (cpu, gpu)
        self.named.emit()

    def _take(self, data: dict, frames: fps.Now, samples: list[float], routers: list[float], loss: float) -> None:
        self._data, self._frames = data, frames
        self._ping = {**icmp.summary(samples[-20:]), "loss": loss}
        good = [v for v in routers[-10:] if v >= 0]
        self._router = sum(good) / len(good) if good else -1.0
        for key in ("cpu", "gpu", "ram", "down", "up"):
            self._history[key].append(max(0.0, float(data[key])))
        # провал на графике это потеря. Если пакеты доходят, а промолчал только узел, линия остаётся ровной
        silent = samples and samples[-1] < 0 and loss < 1
        self._history["ping"].append(self._history["ping"][-1] if silent else max(0.0, samples[-1]) if samples else 0.0)
        self._history["fps"].append(max(0.0, frames.fps))
        self.changed.emit()

    def close(self) -> None:
        self._stop.set()
        self._wanted.set()
        self.pings.stop()
        if self._thread.is_alive():
            self._thread.join(5)

    def _screen(self) -> float:
        return screen.shown(self._frames.fps, self.hertz) if self._frames.fps >= 0 else -1.0

    cpu = Property(float, lambda s: s._data["cpu"], notify=changed)
    ram = Property(float, lambda s: s._data["ram"], notify=changed)
    ramUsed = Property(float, lambda s: s._data["ram_used"] / GB, notify=changed)
    ramTotal = Property(float, lambda s: s._data["ram_total"] / GB, notify=changed)
    gpu = Property(float, lambda s: s._data["gpu"], notify=changed)
    gpuTemp = Property(float, lambda s: s._data["gpu_temp"], notify=changed)
    gpuUsed = Property(float, lambda s: s._data["gpu_used"] / GB, notify=changed)
    gpuTotal = Property(float, lambda s: s._data["gpu_total"] / GB, notify=changed)
    disk = Property(float, lambda s: s._data["disk"], notify=changed)
    down = Property(float, lambda s: s._data["down"], notify=changed)
    up = Property(float, lambda s: s._data["up"], notify=changed)
    fps = Property(float, lambda s: s._frames.fps, notify=changed)
    fpsLow = Property(float, lambda s: s._frames.low, notify=changed)
    fpsScreen = Property(float, _screen, notify=changed)
    screenHertz = Property(int, lambda s: s.hertz, notify=changed)
    ping = Property(float, lambda s: s._ping["ping"], notify=changed)
    jitter = Property(float, lambda s: s._ping["jitter"], notify=changed)
    loss = Property(float, lambda s: s._ping["loss"], notify=changed)
    toServer = Property(bool, lambda s: s.pings.goal is not None, notify=changed)
    router = Property(float, lambda s: s._router, notify=changed)
    cpuName = Property(str, lambda s: s._names[0], notify=named)
    gpuName = Property(str, lambda s: s._names[1], notify=named)
    cpuHistory = Property("QVariantList", lambda s: list(s._history["cpu"]), notify=changed)
    gpuHistory = Property("QVariantList", lambda s: list(s._history["gpu"]), notify=changed)
    ramHistory = Property("QVariantList", lambda s: list(s._history["ram"]), notify=changed)
    downHistory = Property("QVariantList", lambda s: list(s._history["down"]), notify=changed)
    upHistory = Property("QVariantList", lambda s: list(s._history["up"]), notify=changed)
    pingHistory = Property("QVariantList", lambda s: list(s._history["ping"]), notify=changed)
    fpsHistory = Property("QVariantList", lambda s: list(s._history["fps"]), notify=changed)
