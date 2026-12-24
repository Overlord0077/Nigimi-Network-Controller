"""Выводит звук в выбранное устройство через XAudio2: он сам смешивает, меняет громкость и не заикается."""

from __future__ import annotations

import ctypes
from ctypes import c_uint16, c_uint32
from ctypes import wintypes as w

from ..core import log
from . import com, devices
from .com import POINTER, Method, Thing

LOG = log.get("mixer")
ENDPOINT = "\\\\?\\SWD#MMDEVAPI#{}#{{e6327cad-dcec-4949-ae8a-991e976a79d2}}"
RATE = 48000
GAME = 6  # для Windows это звук игры
END = 0x40  # последний кусок звука
BLOCKS = 48  # столько кусков может ждать в очереди


class FORMAT(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", c_uint16), ("channels", c_uint16), ("rate", c_uint32), ("bytes", c_uint32), ("block", c_uint16),
                ("bits", c_uint16), ("extra", c_uint16)]

    @classmethod
    def pcm(cls, rate: int, channels: int) -> "FORMAT":
        return cls(1, channels, rate, rate * channels * 2, channels * 2, 16, 0)


class BUFFER(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("flags", c_uint32), ("size", c_uint32), ("data", POINTER), ("play_from", c_uint32),
                ("play_length", c_uint32), ("loop_from", c_uint32), ("loop_length", c_uint32), ("loops", c_uint32),
                ("mark", POINTER)]


class STATE(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("mark", POINTER), ("queued", c_uint32), ("played", ctypes.c_uint64)]


class _Voice(Thing):
    counted = False
    set_volume = Method(12, ctypes.c_float, w.UINT)
    destroy = Method(18, result=None)

    def __init__(self, address: int | None, engine: "_Engine") -> None:
        super().__init__(address)
        self._engine = engine  # вместе с двигателем Windows убирает и его голоса, трогать их после этого нельзя

    def close(self) -> None:
        if self.address and self._engine:
            self.destroy()
        self.address = 0


class _Source(_Voice):
    start = Method(19, w.UINT, w.UINT)
    stop = Method(20, w.UINT, w.UINT)
    submit = Method(21, POINTER, POINTER)
    flush = Method(22)
    state = Method(25, POINTER, w.UINT, result=None)
    set_speed = Method(26, ctypes.c_float, w.UINT)


class _Engine(Thing):
    source = Method(5, POINTER, POINTER, w.UINT, ctypes.c_float, POINTER, POINTER, POINTER)
    master = Method(7, POINTER, w.UINT, w.UINT, w.UINT, w.LPCWSTR, POINTER, ctypes.c_int)
    begin = Method(8)
    halt = Method(9, result=None)


class Output:
    """Одно устройство вывода. Пустой номер: то, что выбрано в Windows, и дальше вслед за ним.

    full: звук идёт в микрофон, и громкость в микшере Windows для него всегда полная.
    """

    def __init__(self, ident: str = "", full: bool = False) -> None:
        self.ident, self._full = ident, full
        self._api = ctypes.WinDLL("xaudio2_9")
        found = POINTER()
        com.check(self._api.XAudio2Create(ctypes.byref(found), 0, 1), "XAudio2")
        self._engine = _Engine(found.value)
        self.stay_loud()  # просить надо до первого звука
        self._master: _Voice | None = None
        try:
            # слишком громкий звук приглушает сама Windows, поэтому усиление не хрипит
            self._engine.master(ctypes.byref(found), 2, RATE, 0, ENDPOINT.format(ident) if ident else None, None, GAME)
        except OSError:
            self.close()
            raise
        self._master = _Voice(found.value, self._engine)

    def stay_loud(self) -> None:
        try:
            devices.stay_loud(self.ident or devices.main(devices.PLAY), self._full)
        except OSError:
            LOG.warning("Windows не дала отключить приглушение на время связи")

    def voice(self, rate: int, channels: int) -> "Voice":
        return Voice(self._engine, rate, channels)

    def volume(self, value: float) -> None:
        self._master.set_volume(value, 0)

    def close(self) -> None:
        if self._master:
            self._master.close()
            self._master = None
        self._engine.close()


class Voice:
    """Один играющий звук на одном устройстве."""

    def __init__(self, engine: _Engine, rate: int, channels: int) -> None:
        found, form = POINTER(), FORMAT.pcm(rate, channels)
        engine.source(ctypes.byref(found), ctypes.byref(form), 0, 2.0, None, None, None)
        self._voice = _Source(found.value, engine)
        self._kept: list = []  # XAudio2 читает память сам, поэтому держим её, пока звук не доиграл

    def add(self, data: ctypes.Array, last: bool = False) -> None:
        block = BUFFER(END if last else 0, len(data), ctypes.addressof(data))
        self._voice.submit(ctypes.byref(block), None)
        self._kept.append(data)
        del self._kept[:-BLOCKS - 4]

    def queued(self) -> int:
        return self._state(0x100).queued  # без подсчёта сыгранного выходит быстрее

    def played(self) -> int:
        """Сколько отсчётов уже прозвучало."""
        return self._state(0).played

    def _state(self, flags: int) -> STATE:
        state = STATE()
        self._voice.state(ctypes.byref(state), flags)
        return state

    def volume(self, value: float) -> None:
        self._voice.set_volume(value, 0)

    def speed(self, ratio: float) -> None:
        self._voice.set_speed(ratio, 0)

    def start(self) -> None:
        self._voice.start(0, 0)

    def stop(self) -> None:
        self._voice.stop(0, 0)

    def flush(self) -> None:
        self._voice.flush()

    def close(self) -> None:
        self._voice.close()
        self._kept.clear()
