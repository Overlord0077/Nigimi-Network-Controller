"""Замер кадров через PresentMon от Intel: тот же способ, что у CapFrameX. В игру ничего не внедряется."""

from __future__ import annotations

import csv
import io
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass

from ..core import log, paths
from . import winapi

LOG = log.get("fps")
SESSION = "NigimiFps"
LIVE_SESSION = "NigimiLive"
# нам нужен только момент вызова Present. Остальное грузит процессор и на части систем прячет кадры
LIGHT = ("--v1_metrics", "--no_console_stats", "--no_track_gpu", "--no_track_input", "--no_track_display")


@dataclass(frozen=True)
class Frames:
    """Итог одного отрезка замера."""

    fps: float = 0.0
    low: float = 0.0  # средний FPS худшего процента кадров
    count: int = 0


def summarize(times: list[float]) -> Frames:
    """times: миллисекунды между кадрами."""
    times = [t for t in times if t > 0]
    if len(times) < 20:
        return Frames(count=len(times))
    worst = sorted(times, reverse=True)[: max(1, len(times) // 100)]
    return Frames(1000 * len(times) / sum(times), 1000 * len(worst) / sum(worst), len(times))


def parse(text: str) -> list[float]:
    """Времена кадров главного окна. Если окон несколько, берётся то, где кадров больше."""
    chains: dict[str, list[float]] = {}
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        try:
            chains.setdefault(row.get("SwapChainAddress") or "", []).append(float(row["msBetweenPresents"]))
        except (KeyError, TypeError, ValueError):
            continue
    return max(chains.values(), key=len, default=[])


def _present_mon(pid: int, session: str, *more: str) -> subprocess.Popen:
    return subprocess.Popen(
        [str(paths.bin_dir() / "PresentMon.exe"), "--process_id", str(pid), "--output_stdout", "--session_name",
         session, "--stop_existing_session", *LIGHT, *more],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, bufsize=0,
        creationflags=0x08000000 if winapi.WINDOWS else 0)


class Recorder:
    """Запись кадров одного процесса на заданное время."""

    def __init__(self, pid: int, seconds: float) -> None:
        self._proc = _present_mon(pid, SESSION, "--timed", str(int(seconds)), "--terminate_after_timed")
        self._seconds = seconds

    def finish(self) -> Frames:
        try:
            out, err = self._proc.communicate(timeout=self._seconds + 20)
        except subprocess.TimeoutExpired:
            self.cancel()
            raise OSError("PresentMon не ответил") from None
        frames = summarize(parse(out.decode("utf-8", "replace")))
        if not frames.count and self._proc.returncode:
            LOG.warning("PresentMon: код %s, %s", self._proc.returncode, err.decode("utf-8", "replace")[:400])
        return frames

    def cancel(self) -> None:
        if self._proc.poll() is None:
            self._proc.kill()
            self._proc.communicate()


@dataclass(frozen=True)
class Now:
    """Что с кадрами прямо сейчас. fps < 0: игра кадров не рисует или PresentMon ещё молчит."""

    fps: float = -1.0
    low: float = -1.0  # средний FPS худшего процента кадров за последние полминуты
    worst: float = 0.0  # самый долгий кадр за последнюю секунду, миллисекунды


class Flow:
    """Копит времена кадров построчно и считает по последним секундам. Без Windows, поэтому легко проверить."""

    KEEP = 30_000.0  # столько миллисекунд помним для «1% худших»
    QUIET = 2.0  # столько секунд тишины значит, что кадров нет

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._columns: tuple[int, int] | None = None
        self._chains: dict[str, deque[float]] = {}
        self._sums: dict[str, float] = {}
        self._seen: dict[str, float] = {}
        self._fresh: dict[str, float] = {}  # самый долгий кадр с прошлого вопроса
        self._lock = threading.Lock()

    def feed(self, line: str) -> None:
        cells = line.strip().split(",")
        if self._columns is None:
            if "msBetweenPresents" in cells and "SwapChainAddress" in cells:
                self._columns = cells.index("SwapChainAddress"), cells.index("msBetweenPresents")
            return
        chain_at, time_at = self._columns
        try:
            chain, spent = cells[chain_at], float(cells[time_at])
        except (IndexError, ValueError):
            return
        if spent <= 0:
            return
        with self._lock:
            times = self._chains.setdefault(chain, deque())
            times.append(spent)
            total = self._sums.get(chain, 0.0) + spent
            while len(times) > 1 and total - times[0] > self.KEEP:
                total -= times.popleft()
            self._sums[chain] = total
            self._seen[chain] = self._clock()
            self._fresh[chain] = max(self._fresh.get(chain, 0.0), spent)

    def read(self) -> Now:
        with self._lock:
            now = self._clock()
            alive = [c for c, seen in self._seen.items() if now - seen < self.QUIET]
            for chain in [c for c, seen in self._seen.items() if now - seen > 60]:
                for store in (self._chains, self._sums, self._seen, self._fresh):
                    store.pop(chain, None)
            best, picked = [], ""
            for chain in alive:  # окон бывает несколько, игра там, где кадров больше
                recent, spent = [], 0.0
                for value in reversed(self._chains[chain]):
                    recent.append(value)
                    spent += value
                    if spent >= 1000:
                        break
                if len(recent) > len(best):
                    best, picked = recent, chain
            worst = self._fresh.get(picked, 0.0)
            self._fresh.clear()
            if not best:
                return Now(worst=worst)
            history = list(self._chains[picked])
        slow = sorted(history, reverse=True)[: max(1, len(history) // 100)]
        low = 1000 * len(slow) / sum(slow) if len(history) >= 100 else -1.0
        return Now(1000 * len(best) / sum(best), low, worst)


class Live:
    """Постоянный счётчик кадров игры. Пока он включён, рядом работает один маленький процесс PresentMon."""

    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.flow = Flow()
        self._proc = _present_mon(pid, LIVE_SESSION, "--terminate_on_proc_exit")
        self._stopped = False
        for job in (self._pump, self._drain):
            threading.Thread(target=job, name="fps", daemon=True).start()

    def _pump(self) -> None:
        tail = b""
        try:
            while chunk := self._proc.stdout.read(65536):
                *lines, tail = (tail + chunk).split(b"\n")
                for line in lines:
                    self.flow.feed(line.decode("utf-8", "replace"))
        except (OSError, ValueError):
            pass
        code = self._proc.wait()
        if code and not self._stopped:
            LOG.warning("Счётчик кадров закончил с кодом %s", code)

    def _drain(self) -> None:
        """Предупреждения PresentMon надо вычитывать, иначе он встанет на полной трубе."""
        try:
            text = self._proc.stderr.read().decode("utf-8", "replace").strip()
        except (OSError, ValueError):
            return
        if text and not self._stopped:
            LOG.info("PresentMon: %s", text[:400])

    @property
    def alive(self) -> bool:
        return self._proc.poll() is None

    def read(self) -> Now:
        return self.flow.read()

    def stop(self) -> None:
        self._stopped = True
        if self.alive:
            self._proc.terminate()
        try:
            self._proc.wait(3)
        except subprocess.TimeoutExpired:
            self._proc.kill()
