"""Читает звуковые файлы тем, что уже есть в Windows: mp3, wav, m4a, aac, wma, flac."""

from __future__ import annotations

import ctypes
from ctypes import wintypes as w

from ..core.i18n import tr
from . import com
from .com import GUID, POINTER, VARIANT, Method, Thing

VERSION = 0x00020070
EVERY, AUDIO, SOURCE = 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFF
FAILED, FINISHED, CHANGED = 0x1, 0x2, 0x20
TICKS = 10_000_000  # в секунде: Media Foundation считает сотнями наносекунд
MAJOR, SUBTYPE = "{48eba18e-f8c9-4687-bf11-0a74c9f96a8f}", "{f7e34c9a-42e8-4714-b74b-cb29d72c35e5}"
KIND_AUDIO, KIND_PCM = "{73647561-0000-0010-8000-00aa00389b71}", "{00000001-0000-0010-8000-00aa00389b71}"
CHANNELS, RATE = "{37e48bf5-645e-4c5b-89de-ada9e29b696a}", "{5faeeae7-0290-4c31-9e8a-c534f68d9dba}"
BITS = "{f2deb57f-40fa-4764-aa33-ed4f2d1ff669}"
LENGTH = "{6c990d33-bb8e-477a-8598-0d5d96fcd88a}"


class NoCodecs(OSError):
    """В Windows N нет проигрывателя: его ставят отдельно."""


class BadSound(OSError):
    """Файл не похож на звук или Windows такой формат не знает."""


class _Type(Thing):
    number = Method(7, POINTER, POINTER)
    set_number = Method(21, POINTER, w.UINT)
    set_guid = Method(24, POINTER, POINTER)


class _Buffer(Thing):
    lock = Method(3, POINTER, POINTER, POINTER)
    unlock = Method(4)


class _Sample(Thing):
    whole = Method(41, POINTER)


class _Reader(Thing):
    IID = "{70ae66f2-c809-4e4f-8915-bdcb406b7993}"
    pick = Method(4, w.DWORD, w.BOOL)
    kind = Method(6, w.DWORD, POINTER)
    set_kind = Method(7, w.DWORD, POINTER, POINTER)
    seek = Method(8, POINTER, POINTER)
    sample = Method(9, w.DWORD, w.DWORD, POINTER, POINTER, POINTER, POINTER)
    about = Method(12, w.DWORD, POINTER, POINTER)


def _api(name: str):
    try:
        return ctypes.WinDLL(name)
    except OSError as exc:
        raise NoCodecs(tr("snd_no_codecs")) from exc


class Decoder:
    """Открытый файл. read() отдаёт куски 16-битного звука, seek() перематывает."""

    def __init__(self, path: str) -> None:
        self._mf, self._rw = _api("mfplat"), _api("mfreadwrite")
        self._reader: _Reader | None = None
        com.check(self._mf.MFStartup(VERSION, 0), "Media Foundation")
        try:
            self._open(path)
        except NoCodecs:
            self.close()
            raise
        except OSError as exc:
            self.close()
            raise BadSound(tr("snd_bad")) from exc

    def _open(self, path: str) -> None:
        stream, reader = POINTER(), POINTER()
        # через поток, а не по адресу: решётка и проценты в имени файла тогда ничего не значат
        com.check(self._mf.MFCreateFile(1, 0, 0, ctypes.c_wchar_p(path), ctypes.byref(stream)), "Файл звука")
        with Thing(stream.value):
            com.check(self._rw.MFCreateSourceReaderFromByteStream(stream, None, ctypes.byref(reader)), "Формат звука")
        self._reader = _Reader(reader.value)
        self._reader.pick(EVERY, False)
        self._reader.pick(AUDIO, True)
        made = POINTER()
        com.check(self._mf.MFCreateMediaType(ctypes.byref(made)), "Формат звука")
        with _Type(made.value) as wanted:
            wanted.set_guid(self._id(MAJOR), self._id(KIND_AUDIO))
            wanted.set_guid(self._id(SUBTYPE), self._id(KIND_PCM))
            wanted.set_number(self._id(BITS), 16)
            self._reader.set_kind(AUDIO, None, wanted.address)
        self._learn()
        value = VARIANT()
        try:
            self._reader.about(SOURCE, self._id(LENGTH), ctypes.byref(value))
            self.length = (value.read() or 0) / TICKS
        except OSError:
            self.length = 0.0

    @staticmethod
    def _id(text: str):
        return ctypes.byref(GUID.of(text))

    def _learn(self) -> None:
        found = POINTER()
        self._reader.kind(AUDIO, ctypes.byref(found))
        with _Type(found.value) as now:
            self.rate, self.channels = self._number(now, RATE), self._number(now, CHANNELS)

    def _number(self, kind: _Type, name: str) -> int:
        value = w.UINT()
        kind.number(self._id(name), ctypes.byref(value))
        return value.value

    def read(self) -> bytes | None:
        """Следующий кусок. None, когда файл кончился."""
        while True:
            flags, when, found = w.DWORD(), ctypes.c_longlong(), POINTER()
            self._reader.sample(AUDIO, 0, None, ctypes.byref(flags), ctypes.byref(when), ctypes.byref(found))
            with _Sample(found.value) as sample:
                if flags.value & FAILED:
                    raise BadSound(tr("snd_bad"))
                if sample:
                    return self._bytes(sample)
                if flags.value & FINISHED:
                    return None

    @staticmethod
    def _bytes(sample: _Sample) -> bytes:
        found, data, size = POINTER(), POINTER(), w.DWORD()
        sample.whole(ctypes.byref(found))
        with _Buffer(found.value) as buffer:
            buffer.lock(ctypes.byref(data), None, ctypes.byref(size))
            try:
                return ctypes.string_at(data, size.value)
            finally:
                buffer.unlock()

    def seek(self, second: float) -> None:
        nothing = GUID()
        value = VARIANT.number(int(second * TICKS))
        self._reader.seek(ctypes.byref(nothing), ctypes.byref(value))

    def close(self) -> None:
        if self._reader:
            self._reader.close()
            self._reader = None
        if self._mf:
            self._mf.MFShutdown()
            self._mf = None

    def __enter__(self) -> "Decoder":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()
