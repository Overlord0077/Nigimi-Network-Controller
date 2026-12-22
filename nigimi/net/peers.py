"""Короткий взгляд на сеть: кто сейчас качает и с каким сервером разговаривает игра."""

from __future__ import annotations

import socket
import time
from dataclasses import dataclass, field

import psutil

from .etw import DOWN, UP, NetTrace
from .ping import is_private

SESSION = "NigimiPeek"


@dataclass
class Peek:
    """Итог взгляда. speed: PID -> (скачивает, отдаёт), байт в секунду."""

    speed: dict[int, tuple[float, float]] = field(default_factory=dict)
    talks: dict[int, list[tuple[str, bool, int]]] = field(default_factory=dict)  # PID -> (адрес, UDP, байты)

    def server(self, pid: int) -> str:
        """Сервер игры: внешний адрес, с которым она больше всего говорит по UDP. По TCP игры обычно
        качают файлы и картинки, поэтому TCP смотрим, только если UDP нет совсем."""
        talks = [t for t in self.talks.get(pid, []) if not is_private(t[0])]
        for udp in (True, False):
            best = max((t for t in talks if t[1] is udp), key=lambda t: t[2], default=None)
            if best and best[2] >= 400:
                return best[0]
        return ""


def own_addresses() -> set[str]:
    return {item.address for items in psutil.net_if_addrs().values() for item in items if item.family == socket.AF_INET}


def sort_out(peers: dict[tuple[int, bool, bytes, bytes], int], own: set[str]) -> dict[int, list[tuple[str, bool, int]]]:
    """Из двух адресов события чужой тот, который не наш. Порядок адресов у приёма и отдачи разный."""
    sums: dict[tuple[int, str, bool], int] = {}
    for (pid, udp, first, second), size in peers.items():
        one, two = socket.inet_ntoa(first), socket.inet_ntoa(second)
        far = two if one in own else one
        if far not in own:
            sums[pid, far, udp] = sums.get((pid, far, udp), 0) + size
    talks: dict[int, list[tuple[str, bool, int]]] = {}
    for (pid, far, udp), size in sums.items():
        talks.setdefault(pid, []).append((far, udp, size))
    return talks


def peek(seconds: float = 3.0, stopped=None) -> Peek:
    """Слушает счётчики Windows несколько секунд. Нужны права администратора."""
    trace = NetTrace(session=SESSION, peers=True)
    trace.start()
    try:
        began = time.monotonic()
        while time.monotonic() - began < seconds and not (stopped and stopped()):
            time.sleep(0.1)
        trace.flush()
        time.sleep(0.4)
        span = time.monotonic() - began
        both, peers = trace.take(), dict(trace.peers or {})
    finally:
        trace.stop()
    pids = set(both[UP]) | set(both[DOWN])
    return Peek({pid: (both[DOWN].get(pid, 0) / span, both[UP].get(pid, 0) / span) for pid in pids},
                sort_out(peers, own_addresses()))
