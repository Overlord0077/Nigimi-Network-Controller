"""Дорога от компьютера до сервера: какие узлы по пути, где теряются пакеты и кто в этом виноват."""

from __future__ import annotations

import socket
import statistics
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from ..core import log
from .ping import ANSWER, TARGETS, Pinger, is_private, line_loss

LOG = log.get("route")
LONGEST = 24
HOME, PROVIDER, FAR, GOOD, SILENT = "home", "provider", "far", "good", "silent"
NOTABLE = 3.0  # потери меньше этого процента на пинг в игре не влияют


@dataclass
class Hop:
    number: int
    address: str = ""
    samples: list[float] = field(default_factory=list)
    final: bool = False

    @property
    def loss(self) -> float:
        return 100.0 * sum(1 for t in self.samples if t < 0) / len(self.samples) if self.samples else 100.0

    @property
    def ping(self) -> float:
        good = [t for t in self.samples if t >= 0]
        return statistics.median(good) if good else -1.0

    @property
    def spread(self) -> float:
        """Скачки: насколько соседние замеры отличаются в среднем."""
        good = [t for t in self.samples if t >= 0]
        steps = [abs(a - b) for a, b in zip(good, good[1:])]
        return sum(steps) / len(steps) if steps else 0.0


def path(address: str, stopped: Callable[[], bool] = lambda: False) -> list[Hop]:
    """Узлы до адреса. Молчащие узлы остаются в списке без адреса."""

    def ask(number: int) -> Hop:
        pinger = Pinger()
        try:
            for _ in range(2):
                if stopped():
                    break
                code, who, _took = pinger.send(address, 900, number)
                if who:
                    return Hop(number, who, final=code == ANSWER)
            return Hop(number)
        finally:
            pinger.close()

    with ThreadPoolExecutor(max_workers=LONGEST) as pool:
        hops = list(pool.map(ask, range(1, LONGEST + 1)))
    for i, hop in enumerate(hops):
        if hop.final:
            return hops[: i + 1]
    while hops and not hops[-1].address:  # сервер на пинг не отвечает: остаётся то, что ответило
        hops.pop()
    return hops


def measure(address: str, hops: list[Hop], rounds: int = 25, gap: float = 0.25,
            progress: Callable[[float], None] = lambda share: None,
            stopped: Callable[[], bool] = lambda: False) -> float:
    """Пингует все отвечающие узлы одновременно, поэтому потери сравнимы между собой.

    Вместе с ними меряет общие адреса. Возвращает потери на линии: по ним видно, врёт ли узел, за которым тишина.
    """
    pause = threading.Event()
    done = [0]
    alive = [hop for hop in hops if hop.address]
    lines: dict[str, list[float]] = {target: [] for target in TARGETS if target != address}

    def watch(job: tuple[str, int, list[float]]) -> None:
        goal, ttl, samples = job
        pinger = Pinger()
        try:
            for _ in range(rounds):
                if stopped():
                    return
                samples.append(pinger.ping(goal, 800, ttl))
                done[0] += 1
                progress(done[0] / (rounds * len(jobs)))
                pause.wait(gap)
        finally:
            pinger.close()

    jobs = [(address, 0 if hop.final else hop.number, hop.samples) for hop in alive]
    jobs += [(target, 0, samples) for target, samples in lines.items()]
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        list(pool.map(watch, jobs))
    return line_loss(list(lines.values()), rounds)


def real_loss(hops: list[Hop], line: float = -1.0) -> list[float]:
    """Настоящие потери на каждом узле. Узлы часто отвечают на пинг через раз, а чужие пакеты пропускают
    все. Поэтому потеря считается, только если она видна и на всех узлах дальше.

    Если сам адрес молчит, за последним узлом проверить уже нечем. Тогда судим по line, потерям до общих адресов.
    """
    least = 100.0 if line < 0 or any(hop.final for hop in hops) else line
    out = []
    for hop in reversed(hops):
        if hop.address:
            least = min(least, hop.loss)
        out.append(least if hop.address else 0.0)
    return out[::-1]


@dataclass(frozen=True)
class Verdict:
    """where: дома, у провайдера, дальше, всё хорошо или никто не ответил."""

    where: str
    loss: float = 0.0
    ping: float = -1.0
    spread: float = 0.0
    hop: int = 0
    lone: bool = False  # теряет только сам адрес: может быть, он просто отвечает не на каждый пинг


def judge(hops: list[Hop], line: float = -1.0) -> Verdict:
    """Кто виноват. Первые частные адреса это дом, следующие несколько узлов это провайдер."""
    alive = [hop for hop in hops if hop.address and hop.samples]
    if not alive or all(hop.ping < 0 for hop in alive):
        return Verdict(SILENT)
    last = next(hop for hop in reversed(alive) if hop.ping >= 0)
    losses = real_loss(alive, line)
    total = losses[-1]
    if total < NOTABLE:
        first = alive[0]
        if is_private(first.address) and first.ping >= 0 and (first.ping > 15 or first.spread > 8):
            return Verdict(HOME, total, last.ping, first.spread, first.number)  # Wi‑Fi: потерь нет, но всё скачет
        return Verdict(GOOD, total, last.ping, last.spread)
    guilty = next(hop for hop, loss in zip(alive, losses) if loss >= max(NOTABLE, total * 0.5))
    if is_private(guilty.address) and guilty is alive[0]:
        where = HOME
    else:
        outside = [hop for hop in alive if hop is not alive[0] or not is_private(hop.address)]
        where = PROVIDER if outside.index(guilty) < 3 else FAR
    lone = guilty.final and guilty is alive[-1] and 0 <= line < NOTABLE
    return Verdict(FAR if lone else where, total, last.ping, last.spread, guilty.number, lone)


def nearest(address: str) -> tuple[str, int] | None:
    """Как мерить пинг до сервера: он сам (ttl 0) или, если молчит, последний ответивший узел перед ним."""
    pinger = Pinger()
    try:
        if any(pinger.ping(address, 700) >= 0 for _ in range(3)):
            return address, 0
    finally:
        pinger.close()
    hops = [hop for hop in path(address) if hop.address and not is_private(hop.address)]
    return (address, hops[-1].number) if hops else None


def host_name(address: str) -> str:
    """Имя узла, если оно есть: по нему видно, чей это узел."""
    try:
        return socket.gethostbyaddr(address)[0]
    except OSError:
        return ""
