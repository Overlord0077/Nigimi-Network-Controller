"""Замер кадров через PresentMon от Intel: тот же способ, что у CapFrameX. В игру ничего не внедряется."""

from __future__ import annotations

import csv
import io
import subprocess
from dataclasses import dataclass

from ..core import log, paths
from . import winapi

LOG = log.get("fps")
SESSION = "NigimiFps"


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


class Recorder:
    """Запись кадров одного процесса на заданное время."""

    def __init__(self, pid: int, seconds: float) -> None:
        self._proc = subprocess.Popen(
            [str(paths.bin_dir() / "PresentMon.exe"), "--process_id", str(pid), "--output_stdout", "--timed",
             str(int(seconds)), "--terminate_after_timed", "--v1_metrics", "--no_console_stats", "--session_name",
             SESSION, "--stop_existing_session",
             # нам нужен только момент вызова Present. Остальное грузит процессор и на части систем прячет кадры
             "--no_track_gpu", "--no_track_input", "--no_track_display"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
            creationflags=0x08000000 if winapi.WINDOWS else 0)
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
