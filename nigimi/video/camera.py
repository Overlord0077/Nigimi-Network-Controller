"""Камера: отдельная программа nigimi_cam снимает игру, окно или экран. Здесь её запуск, приказы и ответы.

Исходники лежат в папке native/cam, там же описано, какими словами с ней говорят.
"""

from __future__ import annotations

import os
import queue
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass

from ..core import log, paths

LOG = log.get("camera")
PROGRAM = "nigimi_cam.exe"
NO_WINDOW = 0x08000000
GAME, DESK, MUSIC, MIC = PARTS = ("game", "desk", "music", "mic")  # игра, остальной компьютер, музыка Nigimi, голос
MOST = 8 << 20  # столько музыки может ждать отправки. Больше значит, что камера зависла
PATIENCE = 12.0  # столько секунд даём дописать файл
OFTEN = {"beat", "loud", "picture"}  # такие ответы в журнал не пишем
Heard = Callable[[str, str, bytes], None]


@dataclass(frozen=True)
class Plan:
    """Что снимать и как. Слова те же, что у самой камеры."""

    window: int = 0
    screen: str = ""
    game: bool = False  # это окно игры: снимаем без рамки и следим, не чёрное ли оно
    program: int = 0  # чей звук считать звуком игры
    height: int = 0  # 0: как на экране
    fps: int = 60
    rate: int = 8000  # килобит в секунду, больше не тратим
    calm: int = 0  # чётче этого не сжимаем: глаз не заметит, а файл раздует
    tone: int = 128  # килобит в секунду на звук
    keep: int = 0  # столько последних секунд помнить
    ring: str = ""  # в каком файле
    cursor: bool = True
    mic: str = ""  # пусто: тот, что выбран в Windows
    clean: bool = True  # убирать из голоса шум
    levels: tuple[float, ...] = (1.0, 1.0, 1.0, 0.0)  # громкость в порядке PARTS

    def words(self) -> list[str]:
        out = [f"{name}={int(value) if isinstance(value, bool) else value}" for name, value in vars(self).items()
               if name != "levels" and value != ""]
        return out + [f"level_{part}={value:.3f}" for part, value in zip(PARTS, self.levels)]


class Helper:
    """Один запуск камеры. Приказы можно отдавать ещё до open: они подождут.

    heard зовут из читающего потока: слово ответа, остаток строки и картинка, если она была. Когда программа закрылась,
    приходит слово end и её код. Пишем тоже из отдельного потока: зависшая камера не должна остановить ни окно, ни музыку.
    """

    def __init__(self, what: str, words: list[str], heard: Heard) -> None:
        self._command = [str(paths.bin_dir() / PROGRAM), what, f"parent={os.getpid()}", *words]
        self._heard = heard
        self._orders: queue.SimpleQueue[bytes | None] = queue.SimpleQueue()
        self._waiting = 0
        self._lock = threading.Lock()
        self._leaving = False
        self._process: subprocess.Popen | None = None
        self._over = threading.Event()  # программы больше нет

    def open(self) -> None:
        with self._lock:
            if self._leaving:  # передумали раньше, чем запустили
                self._over.set()
                return
            try:
                self._process = subprocess.Popen(self._command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                 creationflags=NO_WINDOW)
            except OSError:
                self._leaving = True
                self._over.set()
                raise
        threading.Thread(target=self._read, name="camera", daemon=True).start()
        threading.Thread(target=self._write, name="camera orders", daemon=True).start()

    def order(self, text: str, data: bytes = b"") -> None:
        whole = text.encode() + b"\n" + data
        with self._lock:
            if self._leaving or data and self._waiting > MOST:
                return
            self._waiting += len(whole)
        self._orders.put(whole)

    def leave(self) -> None:
        """Просит закрыться и не ждёт. Начатый файл камера сначала допишет."""
        self.order("quit")
        with self._lock:
            self._leaving = True
        self._orders.put(None)

    def close(self) -> None:
        """Просит закрыться и ждёт, пока всё допишется."""
        self.leave()
        if self._process and not self._over.wait(PATIENCE + 2):
            self._process.kill()

    @property
    def leaving(self) -> bool:
        return self._leaving

    # --- потоки -------------------------------------------------------------------------------

    def _write(self) -> None:
        while (data := self._orders.get()) is not None:
            with self._lock:
                self._waiting -= len(data)
            try:
                self._process.stdin.write(data)
                self._process.stdin.flush()
            except (OSError, ValueError):
                break  # уже закрылась, об этом расскажет читающий поток
        if not self._over.wait(PATIENCE):
            LOG.warning("Камера не закрылась сама")
            self._process.kill()

    def _read(self) -> None:
        stream = self._process.stdout
        for line in stream:
            text = line.decode("utf-8", "replace").strip()
            what, _, rest = text.partition(" ")
            data = b""
            if what == "picture":
                size = int(rest.rpartition(" ")[2])
                data = stream.read(size)
                if len(data) < size:
                    break
            if what not in OFTEN:
                LOG.info("Камера: %s", text)
            if what != "end":  # это слово скажем сами, когда программы уже не будет
                self._heard(what, rest, data)
        code = self._process.wait()
        self._over.set()
        with self._lock:
            self._leaving = True
        self._orders.put(None)
        if code:
            LOG.warning("Камера закрылась с кодом %s", code)
        self._heard("end", str(code), b"")


class Camera(Helper):
    """Одна съёмка. Пока она идёт, можно сколько угодно раз начинать и заканчивать файл."""

    def __init__(self, plan: Plan, heard: Heard) -> None:
        super().__init__("film", plan.words(), heard)

    def start(self, path: str) -> None:
        self.order(f"start {path}")

    def stop(self) -> None:
        self.order("stop")

    def save(self, seconds: int, path: str) -> None:
        """Последние секунды отдельным файлом. Съёмке это не мешает."""
        self.order(f"save {seconds} {path}")

    def look(self, on: bool) -> None:
        """Присылать ли маленькую картинку того, что видно, и громкость звуков."""
        self.order(f"look {int(on)}")

    def level(self, part: str, value: float) -> None:
        self.order(f"level {part} {value:.3f}")

    def program(self, pid: int) -> None:
        self.order(f"program {pid}")

    # --- музыка идёт сюда прямо из проигрывателя --------------------------------------------------

    def sing(self, wait: float, rate: int, channels: int, gain: float, data: bytes) -> None:
        """Кусок музыки, который человек услышит через wait секунд."""
        self.order(f"music {wait * 1000:.2f} {rate} {channels} {gain:.4f} {len(data)}", data)

    def hush(self) -> None:
        self.order("music")


class Pictures(Helper):
    """Маленькие картинки окон и экранов: по ним выбирают, что снимать."""

    def __init__(self, heard: Heard) -> None:
        super().__init__("pics", [], heard)

    def ask(self, kind: str, key: str) -> None:
        self.order(f"{kind} {key}")


def about() -> dict[str, str]:
    """Что умеет этот компьютер: gpu и card это названия, у card прочерк, если видеокарта видео не сжимает."""
    done = subprocess.run([str(paths.bin_dir() / PROGRAM), "about"], capture_output=True, timeout=30, creationflags=NO_WINDOW)
    lines = done.stdout.decode("utf-8", "replace").splitlines()
    return {what: rest for what, _, rest in (line.strip().partition(" ") for line in lines)}
