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
LATE = 1500  # ответ позже этого для игры всё равно что потерян, миллисекунды
WINDOW = 20  # по стольким последним замерам считаем потери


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


def line_loss(lines: list[list[float]], window: int = WINDOW) -> float:
    """Потери на самой линии, в процентах. -1, если судить пока не по чему.

    Один адрес может отвечать через раз сам по себе: бережёт силы или занят. А то, что теряется дома или
    у провайдера, теряется на пути ко всем адресам сразу. Поэтому верим не худшему из них, а среднему,
    и никогда одному. Адрес, который не ответил ни разу, не считаем: в некоторых сетях он просто закрыт.
    """
    seen = sorted(summary(line[-window:])["loss"] for line in lines if len(line) >= 5 and any(v >= 0 for v in line))
    return seen[(len(seen) - 1) // 2] if len(seen) > 1 else -1.0


class PingWatch:
    """Меряет пинг раз в секунду: до роутера, до нескольких общих адресов и, если знает куда, до сервера игры.

    У каждого адреса свой поток: пока один молчит, остальные меряются дальше.
    """

    PATIENCE = 6  # столько промахов подряд, прежде чем показывать пинг до другого адреса

    def __init__(self, keep: int = 60) -> None:
        self.lines: dict[str, deque[float]] = {address: deque(maxlen=keep) for address in TARGETS}
        self.router: deque[float] = deque(maxlen=keep)
        self.server: deque[float] = deque(maxlen=keep)
        self.target = ""
        self._goal: tuple[str, int] | None = None  # адрес сервера и номер узла на пути к нему
        self._frank = False  # сервер хоть раз ответил на всё подряд, значит его молчание и правда потеря
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    @property
    def internet(self) -> list[float]:
        """Замеры до ближайшего из общих адресов. Пусто, пока интернет не ответил ни разу."""
        return list(self.lines[self.target]) if self.target else []

    def start(self) -> None:
        if self._threads and not self._stop.is_set():
            return
        for samples in (*self.lines.values(), self.router, self.server):
            samples.clear()  # с прошлого раза мог пройти час, старые потери уже ни о чём не говорят
        self._stop = stop = threading.Event()
        jobs = [("ping-router", self._watch_router), ("ping-server", self._watch_server)]
        jobs += [(f"ping-{address}", lambda stop, pinger, address=address: self._watch_line(stop, pinger, address))
                 for address in TARGETS]
        self._threads = [threading.Thread(target=self._run, args=(stop, job), name=name, daemon=True) for name, job in jobs]
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        self._stop.set()

    def aim(self, address: str, ttl: int = 0) -> None:
        """Куда мерить пинг игры. Пустой адрес: некуда. ttl: сервер молчит, но отвечает узел прямо перед ним."""
        goal = (address, ttl) if address else None
        if goal != self._goal:
            self._goal, self._frank = goal, False
            self.server.clear()

    @property
    def goal(self) -> tuple[str, int] | None:
        return self._goal

    def loss(self, window: int = WINDOW) -> float:
        """Потери, в которых можно быть уверенной. Молчание узла по дороге к серверу за потерю не считается."""
        line = line_loss([list(samples) for samples in self.lines.values()], window)
        goal, server = self._goal, list(self.server)[-window:]
        if goal and not goal[1] and self._frank and len(server) >= 5:
            return max(line, summary(server)["loss"])
        return line

    # --- потоки --------------------------------------------------------------------------------------

    @staticmethod
    def _run(stop: threading.Event, job) -> None:
        pinger = Pinger()
        try:
            while not stop.is_set():
                started = time.monotonic()
                job(stop, pinger)
                stop.wait(max(0.05, 1.0 - (time.monotonic() - started)))
        except Exception:  # noqa: BLE001
            LOG.exception("Пинг остановился")
        finally:
            pinger.close()

    def _watch_line(self, stop: threading.Event, pinger: Pinger, address: str) -> None:
        took = pinger.ping(address, LATE)
        if not stop.is_set():
            self.lines[address].append(took)
            self._pick()

    def _watch_router(self, stop: threading.Event, pinger: Pinger) -> None:
        router, _ = gateway()
        took = pinger.ping(router, 400) if router else -1.0
        if not stop.is_set():
            self.router.append(took)

    def _watch_server(self, stop: threading.Event, pinger: Pinger) -> None:
        goal = self._goal
        if not goal:
            return
        took = pinger.ping(goal[0], LATE, goal[1])
        if goal == self._goal and not stop.is_set():
            self.server.append(took)
            recent = list(self.server)[-WINDOW:]
            self._frank = self._frank or (len(recent) == WINDOW and min(recent) >= 0)

    def _pick(self) -> None:
        """Показываем пинг до ближайшего адреса и держимся за него, пока он отвечает: иначе цифра прыгает."""
        now = list(self.lines[self.target])[-self.PATIENCE:] if self.target else []
        if now and (len(now) < self.PATIENCE or max(now) >= 0):
            return
        near = {address: min(good) for address, samples in self.lines.items()
                if (good := [v for v in list(samples)[-self.PATIENCE:] if v >= 0]) and samples[-1] >= 0}
        # первый ответ ещё ни о чём не говорит: ждём, пока отзовутся остальные
        if near and (self.target or min(len(samples) for samples in self.lines.values()) >= 2):
            self.target = min(near, key=near.get)
