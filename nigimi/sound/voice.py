"""Голос: отдельная программа nigimi_voice берёт микрофон, убирает шум и отдаёт в виртуальный микрофон.

Раньше голос передавала сама Windows галочкой «Прослушивать с данного устройства», но она несла
всё подряд: дыхание, клавиатуру, гул. Исходники помощника лежат в папке native.
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from collections.abc import Callable

from ..core import log, paths
from ..core.i18n import tr
from .cable import Cable

LOG = log.get("voice")
PROGRAM = "nigimi_voice.exe"
DENIED = "80070005"  # человек запретил программам слушать микрофон
TAKEN = "8889000a"  # другая программа забрала микрофон себе целиком
READY = 8.0  # дольше этого микрофон не открывается


class Voice:
    """Живёт, пока включён саундпад."""

    def __init__(self, mic: str, cable: Cable, back: list[str]) -> None:
        self.mic = mic
        self._args = [str(paths.bin_dir() / PROGRAM), str(os.getpid()), mic, cable.entry, cable.exit, *back]
        self._orders: dict[str, float] = {}
        self._lock = threading.Lock()
        self._news = threading.Condition(self._lock)
        self._said = ""
        self._closed = False
        self.ended: Callable[[], None] = lambda: None  # помощник закрылся сам
        self._process: subprocess.Popen | None = None

    def open(self) -> None:
        """Запускает и ждёт, пока голос пойдёт."""
        self._launch()
        until = time.monotonic() + READY
        with self._news:
            while not self._said and self._alive() and time.monotonic() < until:
                self._news.wait(0.2)
            said = self._said
        if said != "ready":
            self.close()
            raise OSError(_trouble(said))

    def order(self, what: str, value: float) -> None:
        """clean: убирать ли шум. volume: громкость голоса. duck: во сколько раз тише, пока играет звук."""
        with self._lock:
            if self._orders.get(what) != value:
                self._orders[what] = value
                self._write(f"{what} {value:.3f}")

    def alive(self) -> bool:
        """Голос идёт. Микрофон выдернули: помощник работает и ждёт, но голоса нет."""
        return self._alive() and self._said == "ready"

    def running(self) -> bool:
        return self._alive()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._write("quit")
        if self._process:
            try:
                self._process.wait(3)
            except subprocess.TimeoutExpired:
                self._process.kill()

    def rescue(self) -> str:
        """Команда для автозапуска: вернуть обычный микрофон, если компьютер выключился вместе с нами."""
        exit_, back = self._args[4], self._args[5:]
        # строка автозапуска не длиннее 260 знаков, поэтому номера без общего начала
        return " ".join([f'"{self._args[0]}"', "--back", *(ident[ident.rfind("{"):] or "-" for ident in (exit_, *back))])

    # --- внутри -------------------------------------------------------------------------------

    def _alive(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def _launch(self) -> None:
        try:
            process = subprocess.Popen(self._args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=0x08000000,
                                       text=True, encoding="ascii", errors="replace", bufsize=1)
        except OSError as exc:
            LOG.warning("Помощник голоса не запустился: %s", exc)
            raise OSError(tr("snd_voice_lost")) from exc
        self._process = process
        threading.Thread(target=self._read, args=(process,), name="voice", daemon=True).start()

    def _write(self, line: str) -> None:
        try:
            if self._process and self._process.stdin:
                self._process.stdin.write(line + "\n")
                self._process.stdin.flush()
        except (OSError, ValueError):
            pass  # помощник уже закрылся, это заметит читающий поток

    def _read(self, process: subprocess.Popen) -> None:
        for line in process.stdout:
            with self._news:
                self._said = line.strip()
                self._news.notify_all()
            LOG.info("Голос: %s", line.strip())
        code = process.wait()
        with self._news:
            self._news.notify_all()
            closed = self._closed
        if not closed:
            LOG.warning("Помощник голоса закрылся сам, код %s", code)
            self.ended()


def _trouble(said: str) -> str:
    if DENIED in said:
        return tr("snd_voice_denied")
    if TAKEN in said:
        return tr("snd_voice_taken")
    return tr("snd_voice_silent")
