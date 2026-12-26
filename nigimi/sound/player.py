"""Проигрыватель: один файл сразу в два места, человеку в наушники и остальным в микрофон."""

from __future__ import annotations

import ctypes
import queue
import threading
import time
from array import array
from collections import deque
from collections.abc import Callable
from typing import Any

from ..core import log
from ..core.i18n import tr
from ..system import winapi
from . import com
from .decode import Decoder
from .mixer import Output, Voice

LOG = log.get("player")
ME, THEM = "me", "them"
CHUNK = 0.2  # секунд звука в одном куске
AHEAD = 7  # столько кусков держим в запасе: даже тяжёлая игра не заставит звук заикаться
TELL = 0.25  # как часто рассказывать, где мы сейчас
STUCK = 1.5  # звук не идёт дольше этого: наушники выдернули
IDLE = 60.0  # после такой тишины отпускаем наушники: открытые, они не дают компьютеру уснуть
EVEN = 0.14  # к такой громкости подтягиваем все записи
QUIETEST, LOUDEST = 0.15, 4.0


def loudness(value: float) -> float:
    """Ползунок -> усиление. До 100% тише плавно, как слышит ухо, выше просто громче."""
    return value * value if value <= 1 else value


def even_out(decoder: Decoder) -> float:
    """Во сколько раз изменить громкость, чтобы тихая и громкая записи звучали одинаково."""
    length = decoder.length
    spots = (0.0,) if length < 6 else tuple(length * part for part in (0.1, 0.3, 0.5, 0.7))
    span = max(1.0, min(length, 6.0)) if len(spots) == 1 else 0.7
    powers = []
    for spot in spots:
        if spot:
            decoder.seek(spot)
        need = int(decoder.rate * span) * decoder.channels * 2
        while need > 0 and (data := decoder.read()):
            need -= len(data)
            some = array("h", data[:len(data) // 2 * 2])[::7]  # каждого седьмого отсчёта хватает
            if some:
                powers.append(sum(value * value for value in some) / len(some))
    # тишину между словами не считаем: иначе запись с паузами вышла бы громче остальных
    loud = sorted(powers, reverse=True)[:max(1, len(powers) // 2)]
    level = (sum(loud) / len(loud)) ** 0.5 / 32768 if loud else 0.0
    return min(LOUDEST, max(QUIETEST, EVEN / level)) if level > 0.0005 else 1.0


def front(data: bytes, channels: int) -> bytes:
    """Из записи для кинотеатра берём только левый и правый."""
    samples = array("h", data[:len(data) // (channels * 2) * channels * 2])
    out = array("h", bytes(len(samples) // channels * 4))
    out[0::2], out[1::2] = samples[0::channels], samples[1::channels]
    return out.tobytes()


class Player:
    """Живёт в своём потоке. Методы можно звать откуда угодно, ответы приходят в told."""

    def __init__(self, told: Callable[[dict[str, Any]], None]) -> None:
        self._told = told
        self._tasks: queue.Queue[tuple] = queue.Queue()
        self._where: dict[str, str | None] = {ME: "", THEM: None}  # None: туда не играем, "": основное устройство
        self._volume = {ME: 1.0, THEM: 1.0}
        self._outs: dict[str, Output] = {}
        self._voices: dict[str, Voice] = {}
        self._decoder: Decoder | None = None
        self._path = ""
        self._gain = 1.0
        self._base = 0.0
        self._spare = b""
        self._ended = self._paused = False
        self._camera = None  # идёт съёмка: музыка нужна и ей
        self._coming: deque[tuple[int, int, bytes]] = deque()  # что ещё не дослушано: с какого отсчёта, по какой и сам звук
        self._queued = self._given = 0  # до какого отсчёта звук поставлен в очередь и до какого его получила камера
        self._moved = (0.0, 0.0)  # где были и когда это заметили
        self._told_at = 0.0
        self._tries = 0
        self._quiet_since = time.monotonic()
        self._thread = threading.Thread(target=self._loop, name="player", daemon=True)
        self._thread.start()

    # --- зовут снаружи ------------------------------------------------------------------------

    def play(self, path: str, gain: float = 0.0, wait: float = 0.0) -> None:
        """gain: уже известное выравнивание, 0 — посчитать. wait: сколько подождать, пока игра услышит рацию."""
        self._tasks.put(("play", path, gain, wait))

    def pause(self, on: bool) -> None:
        self._tasks.put(("pause", on))

    def seek(self, second: float) -> None:
        self._tasks.put(("seek", second))

    def stop(self) -> None:
        self._tasks.put(("stop",))

    def volume(self, side: str, value: float) -> None:
        self._tasks.put(("volume", side, value))

    def route(self, side: str, ident: str | None) -> None:
        self._tasks.put(("route", side, ident))

    def film(self, camera) -> None:
        """Отдаёт музыку ещё и камере, чистой и ровно в тот момент, когда её слышит человек. None: съёмка кончилась."""
        self._tasks.put(("film", camera))

    def close(self) -> None:
        self._tasks.put(("close",))
        self._thread.join(4)

    # --- поток --------------------------------------------------------------------------------

    def _loop(self) -> None:
        winapi.kernel32.SetThreadPriority(ctypes.c_void_p(winapi.kernel32.GetCurrentThread()), 1)
        with com.apartment():
            while True:
                playing = self._decoder is not None and not self._paused
                try:
                    task = self._tasks.get(timeout=0.1 if playing else (1.0 if self._outs else None))
                except queue.Empty:
                    task = None
                if task and task[0] == "close":
                    break
                try:
                    if task:
                        getattr(self, f"_do_{task[0]}")(*task[1:])
                    self._step()
                except Exception as exc:  # noqa: BLE001
                    LOG.exception("Звук не играет: %s", self._path)
                    self._finish(error=exc)
            self._finish(silent=True)
            self._release()

    def _do_play(self, path: str, gain: float, wait: float) -> None:
        self._forget()
        self._path, self._paused, self._tries = path, False, 0
        began = time.monotonic()
        self._decoder = Decoder(path)
        if not gain:
            gain = even_out(self._decoder)
            self._told({"path": path, "gain": gain, "length": self._decoder.length})
        self._gain = gain
        self._from(0.0)
        time.sleep(min(1.0, max(0.0, wait - (time.monotonic() - began))))
        self._go()

    def _do_pause(self, on: bool) -> None:
        if self._decoder is None or on == self._paused:
            return
        self._paused = on
        for voice in self._voices.values():
            voice.stop() if on else voice.start()
        self._hush()
        self._sing()
        self._moved = (-1.0, time.monotonic())
        self._say()

    def _do_seek(self, second: float) -> None:
        if self._decoder is not None:
            self._from(min(max(0.0, second), max(0.0, self._decoder.length - 0.05)))
            if not self._paused:
                self._go()
            self._say()

    def _do_stop(self) -> None:
        if self._decoder is not None:
            self._finish()

    def _do_volume(self, side: str, value: float) -> None:
        self._volume[side] = value
        if side in self._voices:
            self._voices[side].volume(self._gain * loudness(value))

    def _do_route(self, side: str, ident: str | None) -> None:
        if self._where[side] == ident:
            return
        at = self._position()
        self._where[side] = ident
        self._mute()
        if out := self._outs.pop(side, None):
            out.close()
        if self._decoder is not None:
            self._from(at)
            if not self._paused:
                self._go()

    def _do_film(self, camera) -> None:
        self._hush()
        self._camera = camera
        self._sing()

    # --- звук ---------------------------------------------------------------------------------

    def _from(self, second: float) -> None:
        """Готовит звук с нужного места, но ещё не запускает."""
        self._mute()
        decoder = self._decoder
        decoder.seek(second)
        self._base, self._spare, self._ended = second, b"", False
        for side, ident in self._where.items():
            if ident is None:
                continue
            if side not in self._outs:
                self._outs[side] = Output(ident, full=side == THEM)
            else:
                self._outs[side].stay_loud()
            voice = self._voices[side] = self._outs[side].voice(decoder.rate, min(2, decoder.channels))
            voice.volume(self._gain * loudness(self._volume[side]))
        self._fill()

    def _go(self) -> None:
        for voice in self._voices.values():
            voice.start()
        self._sing()
        self._moved = (-1.0, time.monotonic())
        self._say()

    def _fill(self) -> None:
        while not self._ended and min((voice.queued() for voice in self._voices.values()), default=AHEAD) < AHEAD:
            data = self._chunk()
            if data:
                block = ctypes.create_string_buffer(data, len(data))
                for voice in self._voices.values():
                    voice.add(block)
                start, self._queued = self._queued, self._queued + len(data) // (2 * min(2, self._decoder.channels))
                self._coming.append((start, self._queued, data))

    # --- музыка для видео -----------------------------------------------------------------------

    def _sing(self) -> None:
        """Рассказывает камере, что прозвучит дальше."""
        if self._paused or not self._voices:
            return
        heard = next(iter(self._voices.values())).played()
        while self._coming and self._coming[0][1] <= heard:
            self._coming.popleft()
        if self._camera is None:
            return
        rate, channels = self._decoder.rate, min(2, self._decoder.channels)
        for start, end, data in self._coming:
            if start >= self._given:
                self._camera.sing((start - heard) / rate, rate, channels, self._gain, data)
                self._given = end

    def _hush(self) -> None:
        """Музыка прервалась: то, что камера получила наперёд, больше не прозвучит."""
        if self._camera is not None and self._given:
            self._camera.hush()
        self._given = 0

    def _chunk(self) -> bytes:
        decoder = self._decoder
        frame = decoder.channels * 2
        size = int(decoder.rate * CHUNK) * frame
        parts, have = [self._spare], len(self._spare)
        while have < size:
            data = decoder.read()
            if data is None:
                self._ended = True
                break
            parts.append(data)
            have += len(data)
        whole = b"".join(parts)
        size = min(size, len(whole) // frame * frame)
        whole, self._spare = whole[:size], whole[size:]
        return front(whole, decoder.channels) if decoder.channels > 2 else whole

    def _position(self) -> float:
        voice = next(iter(self._voices.values()), None)
        if voice is None or self._decoder is None:
            return 0.0
        return self._base + voice.played() / self._decoder.rate

    def _step(self) -> None:
        now = time.monotonic()
        if self._decoder is None:
            if self._outs and now - self._quiet_since > IDLE:
                self._release()
            return
        if self._paused:
            return
        self._fill()
        self._sing()
        if self._ended and not any(voice.queued() for voice in self._voices.values()):
            self._finish(ended=True)
            return
        at = self._position()
        if at != self._moved[0]:
            self._moved = (at, now)
            self._tries = 0 if at > self._base + 1 else self._tries
        elif now - self._moved[1] > STUCK:
            self._again(at)
        if now - self._told_at >= TELL:
            self._say()

    def _again(self, at: float) -> None:
        """Устройство пропало: открываем заново. Основное устройство Windows к этому времени уже сменила."""
        self._tries += 1
        if self._tries > 3:
            raise OSError(tr("snd_no_phones"))
        LOG.info("Звук встал, открываю устройства заново")
        self._mute()
        self._release()
        self._from(at)
        self._go()

    def _say(self) -> None:
        self._told_at = time.monotonic()
        length = self._decoder.length
        self._told({"path": self._path, "at": min(self._position(), length or 1e9), "length": length,
                    "paused": self._paused, "playing": True})

    def _finish(self, error: Exception | None = None, silent: bool = False, ended: bool = False) -> None:
        """ended: запись доиграла сама, её никто не останавливал."""
        path = self._path
        self._forget()
        if path and not silent:
            self._told({"path": path, "playing": False, "error": error, "ended": ended})

    def _forget(self) -> None:
        self._mute()
        if self._decoder:
            self._decoder.close()
        self._decoder, self._path, self._spare = None, "", b""
        self._quiet_since = time.monotonic()

    def _mute(self) -> None:
        self._hush()
        self._coming.clear()
        self._queued = 0
        for voice in self._voices.values():
            try:
                voice.close()
            except OSError:
                LOG.warning("Голос не закрылся")
        self._voices.clear()

    def _release(self) -> None:
        for out in self._outs.values():
            out.close()
        self._outs.clear()
