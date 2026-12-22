"""Чёрный ящик игры: раз в секунду запоминает, чем занят компьютер, и объясняет, почему залагало.

Файлы и память игры не читает. Смотрит только на то, что Windows и так показывает о себе.
"""

from __future__ import annotations

import json
import os
import statistics
import threading
import time
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, field

from ..core import log, paths

LOG = log.get("blackbox")
MB = 1024 ** 2
GB = 1024 ** 3
FREEZE = 300.0  # кадр дольше этого человек видит как подвисание, миллисекунды
LOADING = 60  # первые секунды игра грузится, подвисания там нормальны
REST = 8  # одно подвисание не считаем несколько раз


@dataclass(frozen=True)
class Sample:
    """Одна секунда. Отрицательные fps, ping и router: ответа не было."""

    at: float = 0.0
    fps: float = -1.0
    low: float = -1.0
    worst: float = 0.0
    cpu: float = 0.0
    core: float = 0.0
    gpu: float = -1.0
    temp: float = 0.0
    hot: bool = False
    vram: float = 0.0
    ram: float = 0.0
    free: float = 16 * GB
    commit: float = 0.0
    paging: float = 0.0
    disk: float = 0.0
    down: float = 0.0
    up: float = 0.0
    ping: float = 0.0
    router: float = 0.0
    playing: bool = True  # окно игры впереди


@dataclass(frozen=True)
class Reason:
    """Чего не хватило. weight: насколько это похоже на правду, больше значит вероятнее."""

    key: str
    weight: int
    facts: dict = field(default_factory=dict)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def judge(samples: list[Sample]) -> list[Reason]:
    """Причины по убыванию вероятности. Пустой список: компьютер и связь ни во что не упёрлись."""
    if not samples:
        return []
    found: list[Reason] = []

    def add(key: str, weight: int, **facts) -> None:
        found.append(Reason(key, weight, facts))

    ram, free = max(s.ram for s in samples), min(s.free for s in samples)
    commit, paging = max(s.commit for s in samples), max(s.paging for s in samples)
    disk = [s.disk for s in samples]
    thirsty = False
    if commit >= 97:
        add("commit", 100, share=round(commit))
        thirsty = True
    elif free < GB or ram >= 94:
        add("memory", 95 if paging >= 500 else 80, share=round(ram), free=free)
        thirsty = True
    elif ram >= 88 and paging >= 500:
        add("memory", 70, share=round(ram), free=free)
        thirsty = True
    vram = max(s.vram for s in samples)
    if vram >= 92:
        add("vram", 75 if vram >= 96 else 55, share=round(vram))
    # когда не хватает памяти, диск занят как раз её подкачкой: это не вторая причина, а та же самая
    if not thirsty and (_mean(disk) >= 85 or (max(disk) >= 98 and _mean(disk) >= 60)):
        add("disk", 70, share=round(max(disk)))
    temp = max(s.temp for s in samples)
    if any(s.hot for s in samples):
        add("heat", 85, temp=round(temp))
    elif temp >= 86:
        add("heat", 60, temp=round(temp))
    gpu = _mean([s.gpu for s in samples if s.gpu >= 0])
    cpu, core = _mean([s.cpu for s in samples]), _mean([s.core for s in samples])
    if cpu >= 88:
        add("cpu", 65, share=round(cpu))
    elif core >= 96 and gpu < 88:
        add("core", 52, share=round(core), cpu=round(cpu))
    if gpu >= 96:
        add("gpu", 50, share=round(gpu))

    routers = [s.router for s in samples]
    lost_home = 100 * sum(1 for r in routers if r < 0) / len(samples)
    answered = [r for r in routers if r >= 0]
    # роутер, который не отвечает вообще никогда, просто не любит пинг
    if answered and len(samples) >= 5 and (lost_home >= 15 or _mean(answered) >= 40):
        add("router", 78, share=round(lost_home), ping=round(_mean(answered)))
    else:
        pings = [s.ping for s in samples if s.ping >= 0]
        lost = 100 * (len(samples) - len(pings)) / len(samples)
        if len(samples) >= 5 and lost >= 12:
            add("loss", 74, share=round(lost))
        elif len(pings) >= 5 and max(pings) - statistics.median(pings) >= 80:
            add("jump", 56, ping=round(max(pings)), usual=round(statistics.median(pings)))
    down, up = _mean([s.down for s in samples]), _mean([s.up for s in samples])
    if down >= 1.5 * MB or up >= 0.5 * MB:
        add("traffic", 60, down=down, up=up)
    return sorted(found, key=lambda reason: -reason.weight)


@dataclass
class Event:
    """Подвисание, которое заметил ящик, или вопрос человека «почему лагает»."""

    at: float
    asked: bool
    worst: float
    fps: float
    reasons: list[Reason]
    blame: dict = field(default_factory=dict)  # кто качал и кто занял память, если успели узнать


@dataclass
class Session:
    """Одна игра от запуска до выхода."""

    name: str
    started: float
    seconds: int = 0
    fps: float = 0.0
    low: float = 0.0
    freezes: int = 0
    reason: str = ""


class Box:
    """Держит последние минуты и сам замечает подвисания."""

    KEEP = 300

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lock = threading.RLock()
        self._samples: deque[Sample] = deque(maxlen=self.KEEP)
        self.events: deque[Event] = deque(maxlen=40)
        self.session: Session | None = None
        self._sums = [0, 0.0, 0, 0.0]
        self._why: Counter[str] = Counter()
        self._calm = 0

    def begin(self, name: str) -> None:
        with self._lock:
            self.session = Session(name, self._clock())
            self._samples.clear()
            self.events.clear()
            self._sums = [0, 0.0, 0, 0.0]
            self._why.clear()
            self._calm = 0

    def end(self) -> Session | None:
        """Итог игры. None, если играли слишком мало или кадры не считались."""
        with self._lock:
            done, self.session = self.session, None
            if done is None or done.seconds < 180 or not self._sums[0]:
                return None
            return done

    def add(self, sample: Sample) -> Event | None:
        """Запоминает секунду. Возвращает событие, если в эту секунду игра подвисла."""
        with self._lock:
            if self.session is None:
                return None
            self._samples.append(sample)
            if not sample.playing:
                self._calm = 4  # сразу после возвращения в игру кадр всегда длинный
                return None
            self.session.seconds += 1
            if sample.fps > 0:
                self._sums[0] += 1
                self._sums[1] += sample.fps
            if sample.low > 0:
                self._sums[2] += 1
                self._sums[3] += sample.low
            self.session.fps = self._sums[1] / self._sums[0] if self._sums[0] else 0.0
            self.session.low = self._sums[3] / self._sums[2] if self._sums[2] else 0.0
            if self._calm > 0:
                self._calm -= 1
                return None
            if sample.worst < FREEZE or self.session.seconds < LOADING:
                return None
            self._calm = REST
            recent = [s for s in self._samples if s.playing][-5:]
            event = Event(sample.at, False, sample.worst, sample.fps, judge(recent))
            self.events.appendleft(event)
            self.session.freezes += 1
            self._why[event.reasons[0].key if event.reasons else "game"] += 1
            self.session.reason = self._why.most_common(1)[0][0]
            return event

    def ask(self, seconds: int = 15) -> Event:
        """Человек спросил сам: разбираем последние секунды."""
        with self._lock:
            recent = list(self._samples)[-seconds:]
            frames = [s.fps for s in recent if s.fps > 0]
            event = Event(self._clock(), True, max((s.worst for s in recent), default=0.0),
                          _mean(frames) if frames else -1.0, judge(recent))
            self.events.appendleft(event)
            return event

    def latest(self) -> Sample | None:
        with self._lock:
            return self._samples[-1] if self._samples else None


class History:
    """Итоги последних игр: видно, стало ли лучше после новых настроек."""

    KEEP = 60

    def __init__(self) -> None:
        self._path = paths.user_dir() / "sessions.json"
        self.rows: list[dict] = []
        try:
            stored = json.loads(self._path.read_text(encoding="utf-8"))
            self.rows = [row for row in stored if isinstance(row, dict) and {"name", "started", "fps"} <= row.keys()]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError):
            LOG.warning("Итоги прошлых игр не прочитались, начинаю заново")

    def add(self, session: Session) -> None:
        self.rows = [vars(session).copy(), *self.rows][: self.KEEP]
        self._save()

    def clear(self) -> None:
        self.rows = []
        self._save()

    def _save(self) -> None:
        temp = self._path.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps(self.rows, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temp, self._path)
        except OSError:
            LOG.exception("Итоги игр не сохранились")
