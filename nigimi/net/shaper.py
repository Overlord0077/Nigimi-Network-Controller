"""Ограничение скорости: чистая логика без Windows, поэтому её можно проверить тестами.

У каждого пакета есть время, когда ему положено уйти. Пока очередь пустая, пакет
проходит сразу. Если программа шлёт быстрее лимита, время уезжает вперёд, пакет ждёт.
Когда ждать приходится слишком долго, лишнее отбрасывается: TCP и QUIC понимают это
как «канал заполнен» и сами сбавляют скорость.
"""

from __future__ import annotations

import random
from collections import deque
from typing import Any

SEND, WAIT, DROP = "send", "wait", "drop"


class Lane:
    """Одно направление одной программы."""

    __slots__ = ("rate", "max_delay", "credit", "min_queue", "_next", "_queue", "queued", "passed", "dropped", "_rnd")

    def __init__(self, rate: float, max_delay: float = 0.6, credit: float = 0.04, min_queue: int = 24_000,
                 seed: int | None = None):
        if rate <= 0:
            raise ValueError("скорость должна быть больше нуля")
        self.rate = float(rate)
        self.max_delay = max_delay
        self.credit = credit
        self.min_queue = min_queue
        self._next = 0.0
        self._queue: deque[tuple[float, int, Any]] = deque()
        self.queued = 0
        self.passed = 0
        self.dropped = 0
        self._rnd = random.Random(seed)

    def offer(self, now: float, size: int, item: Any) -> str:
        start = max(self._next, now - self.credit)
        delay = start - now
        if delay > 0 and self.queued >= self.min_queue:
            fill = delay / self.max_delay
            # со второй половины очереди выбрасываем понемногу, а не всё разом
            if fill >= 1.0 or (fill > 0.5 and self._rnd.random() < (fill - 0.5) * 0.16):
                self.dropped += size
                return DROP
        self._next = start + size / self.rate
        if delay <= 0 and not self._queue:
            self.passed += size
            return SEND
        self._queue.append((start, size, item))
        self.queued += size
        return WAIT

    def due(self, now: float) -> list[Any]:
        """Пакеты, которым пора уходить."""
        out = []
        queue = self._queue
        while queue and queue[0][0] <= now:
            _, size, item = queue.popleft()
            self.queued -= size
            self.passed += size
            out.append(item)
        return out

    def next_time(self) -> float | None:
        return self._queue[0][0] if self._queue else None

    def flush(self) -> list[Any]:
        """Отдаёт всю очередь: лимит сняли, задерживать больше незачем."""
        out = [item for _, _, item in self._queue]
        self.passed += self.queued
        self._queue.clear()
        self.queued = 0
        self._next = 0.0
        return out

    def set_rate(self, rate: float) -> None:
        if rate <= 0:
            raise ValueError("скорость должна быть больше нуля")
        self.rate = float(rate)


# --- фильтр для драйвера -------------------------------------------------------------

Span = tuple[str, str, int, int]  # направление, протокол, первый порт, последний порт


def spans(direction: str, proto: str, ports: set[int]) -> list[Span]:
    """Сжимает порты в диапазоны: подряд идущие занимают в фильтре два условия вместо многих."""
    out: list[Span] = []
    for port in sorted(ports):
        if out and out[-1][3] == port - 1:
            out[-1] = (direction, proto, out[-1][2], port)
        else:
            out.append((direction, proto, port, port))
    return out


def cost(span: Span) -> int:
    return 1 if span[2] == span[3] else 2


def chunks(items: list[Span], budget: int = 200) -> list[list[Span]]:
    """Делит условия на части: в один фильтр WinDivert помещается не больше 256."""
    out: list[list[Span]] = []
    current: list[Span] = []
    used = 0
    for item in items:
        price = cost(item)
        if current and used + price > budget:
            out.append(current)
            current, used = [], 0
        current.append(item)
        used += price
    if current:
        out.append(current)
    return out


def filter_text(items: list[Span]) -> str:
    """Собирает строку фильтра: захватываем только порты ограниченных программ, игру не трогаем."""
    groups: dict[tuple[str, str], list[str]] = {}
    for direction, proto, lo, hi in items:
        field = f"{proto}.{'DstPort' if direction == 'in' else 'SrcPort'}"
        test = f"{field} == {lo}" if lo == hi else f"({field} >= {lo} and {field} <= {hi})"
        groups.setdefault((direction, proto), []).append(test)
    parts = []
    for (direction, proto), tests in groups.items():
        side = "inbound" if direction == "in" else "outbound"
        parts.append(f"({side} and {proto} and ({' or '.join(tests)}))")
    if not parts:
        return "false"
    return f"!loopback and ({' or '.join(parts)})"


# --- разбор пакетов ------------------------------------------------------------------

def packet_length(buf, offset: int, end: int) -> int:
    """Длина IP-пакета, который начинается с offset. 0, если там не IP."""
    version = buf[offset] >> 4
    if version == 4 and end - offset >= 20:
        size = (buf[offset + 2] << 8) | buf[offset + 3]
    elif version == 6 and end - offset >= 40:
        size = 40 + ((buf[offset + 4] << 8) | buf[offset + 5])
    else:
        return 0
    return size if 0 < size <= end - offset else 0


def local_port(buf, offset: int, outbound: bool) -> tuple[str, int] | None:
    """Протокол и локальный порт пакета. None для всего, что не TCP и не UDP."""
    version = buf[offset] >> 4
    if version == 4:
        proto = buf[offset + 9]
        head = (buf[offset] & 0x0F) * 4
    elif version == 6:
        proto = buf[offset + 6]
        head = 40
        hops = 0
        while proto in (0, 43, 44, 60) and hops < 6:  # расширения IPv6
            nxt = buf[offset + head]
            head += 8 if proto == 44 else (buf[offset + head + 1] + 1) * 8
            proto = nxt
            hops += 1
    else:
        return None
    if proto == 6:
        name = "tcp"
    elif proto == 17:
        name = "udp"
    else:
        return None
    at = offset + head + (0 if outbound else 2)
    return name, (buf[at] << 8) | buf[at + 1]
