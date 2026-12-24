"""Уши для проверок: записывает, что на самом деле слышно в микрофоне."""

import array
import ctypes
import math
import statistics
import time
from ctypes import c_uint32
from ctypes import wintypes as w

from nigimi.sound import devices
from nigimi.sound.com import GUID, POINTER, Method, Thing
from nigimi.sound.mixer import FORMAT

CONVERT = 0x80000000 | 0x08000000  # пусть Windows сама приведёт звук к нашему виду
TALK = 3


class _Client(Thing):
    IID = "{726778cd-f60a-4eda-82de-e47610cd78aa}"
    begin = Method(3, ctypes.c_int, w.DWORD, ctypes.c_longlong, ctypes.c_longlong, POINTER, POINTER)
    size = Method(4, POINTER)
    start = Method(10)
    stop = Method(11)
    service = Method(14, POINTER, POINTER)
    about = Method(16, POINTER)


class _Capture(Thing):
    IID = "{c8adbd64-e71e-48a0-a4de-185c395cd317}"
    take = Method(3, POINTER, POINTER, POINTER, POINTER, POINTER)
    give = Method(4, w.UINT)
    ready = Method(5, POINTER)


class _About(ctypes.Structure):
    _fields_ = [("size", c_uint32), ("offload", c_uint32), ("category", ctypes.c_int), ("options", ctypes.c_int)]


class Ears:
    """Открытый микрофон. Так же его открывает игра или Discord."""

    def __init__(self, ident, talk=False):
        self.client = devices.Open(ident).side(_Client)
        if talk:
            self.client.about(ctypes.byref(_About(ctypes.sizeof(_About), 0, TALK, 0)))
        form = FORMAT.pcm(48000, 1)
        self.client.begin(0, CONVERT, 10_000_000, 0, ctypes.byref(form), None)
        found = POINTER()
        self.client.service(ctypes.byref(GUID.of(_Capture.IID)), ctypes.byref(found))
        self.capture = _Capture(found.value)
        self.client.start()

    def hear(self, seconds):
        """Отсчёты за столько секунд."""
        out, until = array.array("h"), time.perf_counter() + seconds
        while time.perf_counter() < until:
            size, data, flags = w.UINT(), POINTER(), w.DWORD()
            self.capture.ready(ctypes.byref(size))
            if not size.value:
                time.sleep(0.003)
                continue
            self.capture.take(ctypes.byref(data), ctypes.byref(size), ctypes.byref(flags), None, None)
            out.frombytes(b"\0" * (size.value * 2) if flags.value & 2 else ctypes.string_at(data, size.value * 2))
            self.capture.give(size.value)
        return out

    def close(self):
        self.client.stop()
        self.capture.close()
        self.client.close()


def strength(samples, hertz, rate=48000):
    """Насколько громко звучит именно эта нота: от 0 до 1."""
    if not samples:
        return 0.0
    turn = 2 * math.pi * hertz / rate
    real = sum(v * math.cos(turn * n) for n, v in enumerate(samples))
    image = sum(v * math.sin(turn * n) for n, v in enumerate(samples))
    return 2 * math.hypot(real, image) / len(samples) / 32767


def loudness(samples, hertz, step=2400):
    """То же по кусочкам в 50 мс, берётся средний: громкость верна, даже если Windows у GitHub на миг порвала звук."""
    return statistics.median(strength(samples[n:n + step], hertz) for n in range(0, len(samples) - step + 1, step))


def envelope(samples, step=480):
    """Громкость по сотым долям секунды: видно начало, конец и обрывы."""
    return [max((abs(v) for v in samples[n:n + step]), default=0) / 32767 for n in range(0, len(samples) - step, step)]


def pitch(samples, low=200, high=1500, rate=48000):
    """Самая громкая нота и насколько звук чистый: 1 значит, что кроме неё ничего нет."""
    part = samples[:24000]
    best = max(range(low, high, 10), key=lambda hertz: strength(part[:4800], hertz, rate))
    best = max((best + step for step in range(-10, 11)), key=lambda hertz: strength(part, hertz, rate))
    power = math.sqrt(sum(v * v for v in part) / max(1, len(part))) * math.sqrt(2) / 32767
    return best, strength(part, best, rate) / power if power else 0.0


def clicks(samples, hertz, rate=48000):
    """Где звук рвётся: чистая нота всегда продолжается так, как подсказывают два прошлых отсчёта."""
    turn = 2 * math.cos(2 * math.pi * hertz / rate)
    odd = [n for n in range(2, len(samples)) if abs(samples[n] - turn * samples[n - 1] + samples[n - 2]) > 700]
    out = []
    for n in odd:
        if not out or n - out[-1] > 200:
            out.append(n)
    return out
