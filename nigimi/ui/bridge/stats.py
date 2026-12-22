from __future__ import annotations

import threading
from collections import deque

from PySide6.QtCore import Property, QObject, Signal

from ...core import log
from ...net import ping as icmp
from ...system import metrics
from .base import Jobs

LOG = log.get("stats")
POINTS = 60
GB = 1024 ** 3


class Stats(QObject):
    """Живые цифры. Пока никто не смотрит, замеры стоят и процессор не тратится."""

    changed = Signal()
    named = Signal()

    def __init__(self, jobs: Jobs, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._data = {"cpu": 0.0, "ram": 0.0, "ram_used": 0, "ram_total": 0, "down": 0.0, "up": 0.0, "gpu": -1.0,
                      "gpu_temp": 0.0, "gpu_used": 0, "gpu_total": 0}
        self._ping = {"ping": -1.0, "jitter": -1.0, "loss": 0.0}
        self._router = -1.0
        self._names = ("", "")
        self._history = {key: deque([0.0] * 2, maxlen=POINTS) for key in ("cpu", "gpu", "ram", "down", "up", "ping")}
        self.pings = icmp.PingWatch(POINTS)
        self._wanted = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="stats", daemon=True)
        self._watchers: set[str] = set()

    def start(self) -> None:
        self._thread.start()

    def watch(self, who: str, on: bool) -> None:
        """Окно, мини-панель и замер по очереди просят цифры."""
        (self._watchers.add if on else self._watchers.discard)(who)
        if self._watchers:
            self._wanted.set()
            self.pings.start()
        else:
            self._wanted.clear()
            self.pings.stop()

    def _loop(self) -> None:
        try:
            meter = metrics.Metrics()
        except Exception:  # noqa: BLE001
            LOG.exception("Замеры не запустились")
            return
        self._jobs.ui(lambda: self._set_names(meter.cpu_name, meter.gpu_name))
        while not self._stop.is_set():
            if not self._wanted.wait(1.0):
                continue
            try:
                data = meter.read()
            except Exception:  # noqa: BLE001
                LOG.exception("Замер не удался")
                data = None
            if data:
                self._jobs.ui(lambda data=data: self._take(data))
            self._stop.wait(1.0)
        meter.close()

    def _set_names(self, cpu: str, gpu: str) -> None:
        self._names = (cpu, gpu)
        self.named.emit()

    def _take(self, data: dict) -> None:
        self._data = data
        samples = list(self.pings.internet)
        self._ping = icmp.summary(samples[-20:])
        routers = [v for v in list(self.pings.router)[-10:] if v >= 0]
        self._router = sum(routers) / len(routers) if routers else -1.0
        for key in ("cpu", "gpu", "ram", "down", "up"):
            self._history[key].append(max(0.0, float(data[key])))
        self._history["ping"].append(max(0.0, samples[-1]) if samples else 0.0)
        self.changed.emit()

    def close(self) -> None:
        self._stop.set()
        self._wanted.set()
        self.pings.stop()
        if self._thread.is_alive():
            self._thread.join(3)

    cpu = Property(float, lambda s: s._data["cpu"], notify=changed)
    ram = Property(float, lambda s: s._data["ram"], notify=changed)
    ramUsed = Property(float, lambda s: s._data["ram_used"] / GB, notify=changed)
    ramTotal = Property(float, lambda s: s._data["ram_total"] / GB, notify=changed)
    gpu = Property(float, lambda s: s._data["gpu"], notify=changed)
    gpuTemp = Property(float, lambda s: s._data["gpu_temp"], notify=changed)
    down = Property(float, lambda s: s._data["down"], notify=changed)
    up = Property(float, lambda s: s._data["up"], notify=changed)
    ping = Property(float, lambda s: s._ping["ping"], notify=changed)
    jitter = Property(float, lambda s: s._ping["jitter"], notify=changed)
    loss = Property(float, lambda s: s._ping["loss"], notify=changed)
    router = Property(float, lambda s: s._router, notify=changed)
    cpuName = Property(str, lambda s: s._names[0], notify=named)
    gpuName = Property(str, lambda s: s._names[1], notify=named)
    cpuHistory = Property("QVariantList", lambda s: list(s._history["cpu"]), notify=changed)
    gpuHistory = Property("QVariantList", lambda s: list(s._history["gpu"]), notify=changed)
    ramHistory = Property("QVariantList", lambda s: list(s._history["ram"]), notify=changed)
    downHistory = Property("QVariantList", lambda s: list(s._history["down"]), notify=changed)
    upHistory = Property("QVariantList", lambda s: list(s._history["up"]), notify=changed)
    pingHistory = Property("QVariantList", lambda s: list(s._history["ping"]), notify=changed)
