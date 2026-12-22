"""Пинг, скачки и потери. Обычный ICMP, как у команды ping, но без запуска программ."""

from __future__ import annotations

import ctypes
import ipaddress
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
ANSWER, ALMOST = 0, 11013  # дошли до места; срок пакета кончился по дороге


def _number(address: str) -> int:
    return struct.unpack("<I", socket.inet_aton(address))[0]


def is_private(address: str) -> bool:
    """Адрес домашней сети или внутренней сети провайдера."""
    return not ipaddress.ip_address(address).is_global


class _OPTIONS(ctypes.Structure):
    _fields_ = [("ttl", ctypes.c_uint8), ("tos", ctypes.c_uint8), ("flags", ctypes.c_uint8),
                ("size", ctypes.c_uint8), ("data", ctypes.c_void_p)]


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

    def send(self, address: str, timeout: int = 900, ttl: int = 0) -> tuple[int, str, float]:
        """(что ответили, кто ответил, миллисекунды). ttl: через сколько узлов пакет может пройти."""
        options = _OPTIONS(ttl=ttl)
        start = time.perf_counter()
        count = winapi.iphlpapi.IcmpSendEcho(self._handle, _number(address), self._data, len(self._data),
                                             ctypes.byref(options) if ttl else None, self._reply, len(self._reply),
                                             timeout)
        spent = (time.perf_counter() - start) * 1000
        who, status, trip = struct.unpack_from("<III", self._reply.raw)
        # на «срок кончился» Windows отвечает нулём и кладёт код в ошибку, но адрес узла в ответе есть
        code = status if count or status else ctypes.get_last_error() or -1
        if code not in (ANSWER, ALMOST) or not who:
            return code or -1, "", -1.0
        # Windows отдаёт целые миллисекунды, свой замер точнее, но не должен сильно расходиться
        took = min(spent, trip + 1.0) if trip or spent < 2 else float(trip)
        return code, socket.inet_ntoa(struct.pack("<I", who)), took

    def ping(self, address: str, timeout: int = 900, ttl: int = 0) -> float:
        code, _who, took = self.send(address, timeout, ttl)
        return took if code == ANSWER or (ttl and code == ALMOST) else -1.0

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
        return {"ping": -1.0, "jitter": -1.0, "loss": -1.0}
    loss = 100.0 * (len(samples) - len(good)) / len(samples)
    if not good:
        return {"ping": -1.0, "jitter": -1.0, "loss": loss}
    steps = [abs(a - b) for a, b in zip(good, good[1:])]
    return {"ping": sum(good) / len(good), "jitter": sum(steps) / len(steps) if steps else 0.0, "loss": loss}


def quickest(pinger: Pinger, tries: int = 3) -> str:
    """Ближайший из общих адресов. Пусто, если интернета нет."""
    best, address = 0.0, ""
    for target in TARGETS:
        took = [t for t in (pinger.ping(target, 700) for _ in range(tries)) if t >= 0]
        if took and (not address or min(took) < best):
            best, address = min(took), target
    return address


class PingWatch:
    """Меряет пинг раз в секунду в своём потоке: до роутера, до интернета и, если знает куда, до сервера игры."""

    PATIENCE = 6  # столько промахов подряд, прежде чем искать другой адрес

    def __init__(self, keep: int = 60) -> None:
        self.internet: deque[float] = deque(maxlen=keep)
        self.router: deque[float] = deque(maxlen=keep)
        self.server: deque[float] = deque(maxlen=keep)
        self.target = ""
        self.heard = False  # ответил ли интернет хоть раз: где пинг закрыт, тишина ничего не говорит о потерях
        self._goal: tuple[str, int] | None = None  # адрес сервера и номер узла на пути к нему
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive() and not self._stop.is_set():
            return
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(self._stop,), name="ping", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def aim(self, address: str, ttl: int = 0) -> None:
        """Куда мерить пинг игры. Пустой адрес: некуда. ttl: сервер молчит, но отвечает узел прямо перед ним."""
        goal = (address, ttl) if address else None
        if goal != self._goal:
            self._goal = goal
            self.server.clear()

    @property
    def goal(self) -> tuple[str, int] | None:
        return self._goal

    def _run(self, stop: threading.Event) -> None:
        pinger = Pinger()
        misses = 0
        try:
            while not stop.is_set():
                started = time.monotonic()
                if not self.target or misses >= self.PATIENCE:
                    # адрес меняем, только если прежний молчит, а другой отвечает: иначе цифра будет прыгать
                    if not self.target or pinger.ping(self.target) < 0:
                        self.target = quickest(pinger) or self.target or TARGETS[0]
                    misses = 0
                value = pinger.ping(self.target)
                misses = misses + 1 if value < 0 else 0
                self.heard = self.heard or value >= 0
                self.internet.append(value)
                router, _ = gateway()
                self.router.append(pinger.ping(router, 400) if router else -1.0)
                goal = self._goal
                if goal:
                    took = pinger.ping(goal[0], 700, goal[1])
                    if goal == self._goal:
                        self.server.append(took)
                stop.wait(max(0.05, 1.0 - (time.monotonic() - started)))
        except Exception:  # noqa: BLE001
            LOG.exception("Пинг остановился")
        finally:
            pinger.close()
