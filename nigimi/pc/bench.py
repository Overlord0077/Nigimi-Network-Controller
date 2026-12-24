"""Замеры скорости. Считает отдельная программа nigimi_bench, исходники лежат в папке native.

На каждый диск она пишет до 768 МБ, читает их обратно и сразу стирает. Папки и файлы человека не открывает.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
from collections.abc import Callable, Iterable

import psutil

from ..core import log, paths
from ..core.i18n import tr
from .facts import Facts

LOG = log.get("bench")
PROGRAM = "nigimi_bench.exe"
LONGEST = 150  # секунд: дольше только зависший диск
DISKS = 3  # больше не проверяем, иначе ждать надоест


class Stopped(Exception):
    """Человек передумал."""


def folders(facts: Facts) -> dict[str, str]:
    """Буква диска и папка на нём для временного файла. По одной на каждый диск внутри компьютера."""
    found = {}
    for drive in facts.drives:
        if drive.outside or not drive.letters or len(found) == DISKS:
            continue
        found[drive.letters[0]] = tempfile.gettempdir() if drive.system else f"{drive.letters[0]}:\\"
    return found


def parse(lines: Iterable[str], letters: list[str], progress: Callable[[float], None] = lambda _share: None) -> dict:
    """Ответы помощника: строки «название число»."""
    found: dict = {"seconds": [], "drives": {}}
    speeds: dict[str, float] = {}
    for line in lines:
        name, _, text = line.strip().partition(" ")
        try:
            value = float(text)
        except ValueError:
            continue
        if name == "at":
            progress(value)
        elif name == "second":
            found["seconds"].append(value)
        elif name in ("single", "cache", "read", "delay", "done"):
            found[name] = value
        else:
            speeds[name] = value
    for number, letter in enumerate(letters):
        if f"load{number}" in speeds:
            found["drives"][letter] = (speeds[f"load{number}"], speeds.get(f"random{number}", 0.0), speeds.get(f"write{number}", 0.0))
    return found


def run(facts: Facts, progress: Callable[[float], None], stopped: Callable[[], bool]) -> dict:
    busy = psutil.cpu_percent(0.7)
    places = folders(facts)
    args = [str(paths.bin_dir() / PROGRAM), *(places.values() or ["-"])]
    try:
        process = subprocess.Popen(args, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, creationflags=0x08000000, text=True,
                                   encoding="ascii", errors="replace", bufsize=1, cwd=os.environ.get("SystemRoot"))
    except OSError as exc:
        LOG.warning("Помощник замеров не запустился: %s", exc)
        raise OSError(tr("pc_no_helper")) from exc
    guard = threading.Timer(LONGEST, process.kill)
    guard.start()

    def step(share: float) -> None:
        if stopped():
            process.kill()  # временный файл Windows сотрёт сама
        else:
            progress(share)

    try:
        found = parse(process.stdout, list(places), step)
        code = process.wait()
    finally:
        guard.cancel()
        if process.poll() is None:
            process.kill()
    if stopped():
        raise Stopped
    if "done" not in found:
        LOG.warning("Замеры оборвались, код %s, успели: %s", code, found)
    return {**found, "busy": busy}
