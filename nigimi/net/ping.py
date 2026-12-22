"""Пинг, скачки и потери. Обычный ICMP, как у команды ping, но без запуска программ."""

from __future__ import annotations

import ctypes
import socket
import struct
import threading
import time
from collections import deque
from ctypes import wintypes as w

from ..core import log
from ..system import winapi

LOG = log.get("ping")
TARGETS = ("1.1.1.1", "8.8.8.8", "9.9.9.9", "77.88.8.8")


def _number(address: str) -> int:
    return struct.unpack("<I", socket.inet_aton(address))[0]


class Pinger:
    """Один канал ICMP. ping() возвращает миллисекунды или -1."""

    def __init__(self) -> None:
        api = winapi.iphlpapi
        api.IcmpCreateFile.restype = w.HANDLE
        api.IcmpSendEcho.argtypes = [w.HANDLE, ctypes.c_uint32, ctypes.c_void_p, w.WORD, ctypes.c_void_p,
                                     ctypes.c_void_p, w.DWORD, w.DWORD]
        api.IcmpCloseHandle.argtypes = [w.HANDLE]
        self._handle = api.IcmpCreateFile()
        self._reply = ctypes.create_string_buffer(256)
        self._data = b"nigimi" + b"\0" * 26

    def ping(self, address: str, timeout: int = 900) -> float:
        start = time.perf_counter()
        count = winapi.iphlpapi.IcmpSendEcho(self._handle, _number(address), self._data, len(self._data), None,
                                             self._reply, len(self._reply), timeout)
        spent = (time.perf_counter() - start) * 1000
        if not count:
            return -1.0
        _addr, status, trip = struct.unpack_from("<III", self._reply.raw)
        if status:
            return -1.0
        # Windows отдаёт целые миллисекунды, свой замер точнее, но не должен сильно расходиться
        return min(spent, trip + 1.0) if trip or spent < 2 else float(trip)

    def close(self) -> None:
        winapi.iphlpapi.IcmpCloseHandle(self._handle)


class _ROUTE(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint32) for n in
                ("Dest", "Mask", "Policy", "NextHop", "IfIndex", "Type", "Proto", "Age", "NextHopAS",
                 "Metric1", "Metric2", "Metric3", "Metric4", "Metric5")]


def gateway() -> tuple[str, int]:
    """Адрес роутера и номер сетевого адаптера, через который идёт интернет."""
    row = _ROUTE()
    if winapi.iphlpapi.GetBestRoute(_number("1.1.1.1"), 0, ctypes.byref(row)):
        return "", 0
    address = socket.inet_ntoa(struct.pack("<I", row.NextHop))
    return ("" if address == "0.0.0.0" else address), row.IfIndex


def summary(samples: list[float]) -> dict[str, float]:
    """Средний пинг, скачки (среднее отличие соседних замеров) и потери в процентах."""
    good = [v for v in samples if v >= 0]
    if not samples:
        return {"ping": -1.0, "jitter": -1.0, "loss": 0.0}
    loss = 100.0 * (len(samples) - len(good)) / len(samples)
    if not good:
        return {"ping": -1.0, "jitter": -1.0, "loss": loss}
    steps = [abs(a - b) for a, b in zip(good, good[1:])]
    return {"ping": sum(good) / len(good), "jitter": sum(steps) / len(steps) if steps else 0.0, "loss": loss}


class PingWatch:
    """Меряет пинг раз в секунду в своём потоке."""

    def __init__(self, keep: int = 60) -> None:
        self.internet: deque[float] = deque(maxlen=keep)
        self.router: deque[float] = deque(maxlen=keep)
        self.target = ""
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="ping", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        pinger = Pinger()
        misses = 0
        try:
            while not self._stop.is_set():
                started = time.monotonic()
                if not self.target or misses >= 5:
                    self.target = next((t for t in TARGETS if pinger.ping(t) >= 0), self.target or TARGETS[0])
                    misses = 0
                value = pinger.ping(self.target)
                misses = misses + 1 if value < 0 else 0
                self.internet.append(value)
                router, _ = gateway()
                self.router.append(pinger.ping(router, 400) if router else -1.0)
                self._stop.wait(max(0.05, 1.0 - (time.monotonic() - started)))
        except Exception:  # noqa: BLE001
            LOG.exception("Пинг остановился")
        finally:
            pinger.close()
