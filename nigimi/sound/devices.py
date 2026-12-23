"""Микрофоны и наушники: какие есть, какой основной, как громко сейчас звучит."""

from __future__ import annotations

import ctypes
import threading
from collections.abc import Callable
from ctypes import wintypes as w
from dataclasses import dataclass

from ..core import log
from . import com
from .com import KEY, POINTER, VARIANT, Method, Thing

LOG = log.get("devices")
PLAY, RECORD = 0, 1
ROLES = (0, 1, 2)  # обычный, музыка и фильмы, связь. Discord берёт «связь», игры чаще «обычный»
ACTIVE, DISABLED = 0x1, 0x2
NOT_FOUND = 0x80070490
NAME = KEY.of("{a45c254e-df1c-4efd-8020-67d146a850e0}", 14)
LISTEN = "{24dbb0fc-9311-4b3d-9cf0-18ff155639d4}"
LISTEN_TO, LISTEN_ON = KEY.of(LISTEN, 0), KEY.of(LISTEN, 1)


class _Store(Thing):
    IID = "{886d8eeb-8cf2-4446-8d02-cdba1dbdcf99}"
    get = Method(5, POINTER, POINTER)
    put = Method(6, POINTER, POINTER)
    commit = Method(7)


class _Device(Thing):
    IID = "{d666063f-1587-4e43-81f1-b948e807363f}"
    activate = Method(3, POINTER, w.DWORD, POINTER, POINTER)
    store = Method(4, w.DWORD, POINTER)
    ident = Method(5, POINTER)
    state = Method(6, POINTER)


class _List(Thing):
    IID = "{0bd7a1be-7a1a-44db-8397-cc5392387b5e}"
    count = Method(3, POINTER)
    item = Method(4, w.UINT, POINTER)


class _Catalog(Thing):
    IID = "{a95664d2-9614-4f35-a746-de8db63617e6}"
    every = Method(3, ctypes.c_int, w.DWORD, POINTER)
    main = Method(4, ctypes.c_int, ctypes.c_int, POINTER)
    get = Method(5, w.LPCWSTR, POINTER)


class _Meter(Thing):
    IID = "{c02216f6-8c67-4b5b-9d00-d008e73e0064}"
    peak = Method(3, POINTER)


class _Volume(Thing):
    IID = "{5cdf2c82-841e-4546-9722-0cf74078229a}"
    set_mute = Method(14, w.BOOL, POINTER)
    get_mute = Method(15, POINTER)


class _Sessions(Thing):
    IID = "{77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f}"
    session = Method(3, POINTER, w.DWORD, POINTER)


class _Session(Thing):
    IID = "{bfb7ff88-7239-4fc9-8fa2-07c950be9c6d}"
    set_ducking = Method(16, w.BOOL)


class _Share(Thing):
    IID = "{87ce5498-68d6-44e5-9215-6da47ef883d8}"
    set_volume = Method(3, ctypes.c_float, POINTER)
    set_mute = Method(5, w.BOOL, POINTER)


class _Policy(Thing):
    """То, чем пользуется сама панель «Звук». Меняет основное устройство и его свойства."""

    IID = "{f8679f50-850a-41cf-9c72-430f290290c8}"
    get = Method(11, w.LPCWSTR, w.BOOL, POINTER, POINTER)
    put = Method(12, w.LPCWSTR, w.BOOL, POINTER, POINTER)
    choose = Method(13, w.LPCWSTR, ctypes.c_int)
    show = Method(14, w.LPCWSTR, w.BOOL)


@dataclass(frozen=True)
class Device:
    ident: str
    name: str
    flow: int


def _catalog() -> _Catalog:
    return com.make("{bcde0395-e52f-467c-8e3d-c4579291692e}", _Catalog, "Список звуковых устройств")


def _policy() -> _Policy:
    return com.make("{870af99c-171d-4f9e-af0d-e63df40c2bc9}", _Policy, "Настройки звука")


def _name(device: _Device) -> str:
    found = POINTER()
    device.store(0, ctypes.byref(found))
    with _Store(found.value) as store:
        value = VARIANT()
        store.get(ctypes.byref(NAME), ctypes.byref(value))
        try:
            return value.read() or ""
        finally:
            value.clear()


def _ident(device: _Device) -> str:
    text = POINTER()
    device.ident(ctypes.byref(text))
    return com.take_text(text)


def every(flow: int, states: int = ACTIVE) -> list[Device]:
    """Устройства: наушники и колонки (PLAY) или микрофоны (RECORD). Обычно только включённые."""
    out, found, count = [], POINTER(), w.UINT()
    with _catalog() as catalog:
        catalog.every(flow, states, ctypes.byref(found))
        with _List(found.value) as listed:
            listed.count(ctypes.byref(count))
            for number in range(count.value):
                one = POINTER()
                listed.item(number, ctypes.byref(one))
                with _Device(one.value) as device:
                    try:
                        out.append(Device(_ident(device), _name(device), flow))
                    except OSError:
                        continue  # устройство выдернули, пока мы его читали
    return out


def alive(ident: str) -> bool:
    """Подключено ли устройство прямо сейчас."""
    found, state = POINTER(), w.DWORD()
    with _catalog() as catalog:
        catalog.get(ident, ctypes.byref(found))
    with _Device(found.value) as device:
        device.state(ctypes.byref(state))
    return state.value == ACTIVE


def main(flow: int, role: int = 0) -> str:
    """Номер основного устройства. Пусто, если ни одного нет."""
    found = POINTER()
    with _catalog() as catalog:
        try:
            catalog.main(flow, role, ctypes.byref(found))
        except OSError as exc:
            if getattr(exc, "code", 0) == NOT_FOUND:
                return ""
            raise
        with _Device(found.value) as device:
            return _ident(device)


def mains(flow: int) -> list[str]:
    """Основные устройства по ролям: их запоминаем, чтобы вернуть."""
    return [main(flow, role) for role in ROLES]


def choose(ident: str, roles: tuple[int, ...] = ROLES) -> None:
    """Делает устройство основным."""
    with _policy() as policy:
        for role in roles:
            policy.choose(ident, role)


def enable(ident: str, on: bool = True) -> None:
    """Включает устройство, которое выключили в панели «Звук»."""
    with _policy() as policy:
        policy.show(ident, on)


class Open:
    """Открытое устройство: из него берут громкость и замер."""

    def __init__(self, ident: str) -> None:
        found = POINTER()
        with _catalog() as catalog:
            catalog.get(ident, ctypes.byref(found))
        self._device = _Device(found.value)

    def side(self, kind: type[Thing]):
        found = POINTER()
        self._device.activate(ctypes.byref(com.GUID.of(kind.IID)), 0x17, None, ctypes.byref(found))
        return kind(found.value)


class Watcher:
    """Следит за громкостью устройства в своём потоке, пока открыта страница."""

    def __init__(self, ident: str, told: Callable[[float], None]) -> None:
        self.ident = ident
        self._stop = threading.Event()
        threading.Thread(target=self._loop, args=(ident, told), name="level", daemon=True).start()

    def _loop(self, ident: str, told: Callable[[float], None]) -> None:
        try:
            with com.apartment():
                meter = Meter(ident)
                while not self._stop.wait(0.08):
                    told(meter.read())
                meter.close()
        except OSError:
            LOG.info("За громкостью больше не следим: устройство отключили")

    def close(self) -> None:
        self._stop.set()


class Meter:
    """Насколько громко сейчас на устройстве: от 0 до 1."""

    def __init__(self, ident: str) -> None:
        self._meter = Open(ident).side(_Meter)

    def read(self) -> float:
        value = ctypes.c_float()
        self._meter.peak(ctypes.byref(value))
        return value.value

    def close(self) -> None:
        self._meter.close()


def muted(ident: str) -> bool:
    value = w.BOOL()
    with Open(ident).side(_Volume) as volume:
        volume.get_mute(ctypes.byref(value))
    return bool(value.value)


def mute(ident: str, on: bool) -> None:
    with Open(ident).side(_Volume) as volume:
        volume.set_mute(on, None)


def stay_loud(ident: str, full: bool = False) -> None:
    """Когда включается голосовой чат, Windows глушит остальные звуки на 80%. Наши звуки просим не трогать.

    full: заодно вернуть полную громкость в микшере Windows, если её убавила другая программа.
    """
    found = POINTER()
    with Open(ident).side(_Sessions) as sessions:
        sessions.session(None, 0, ctypes.byref(found))
    with Thing(found.value) as plain, plain.ask(_Session) as session:
        session.set_ducking(True)
        if full:
            with plain.ask(_Share) as share:
                share.set_volume(1.0, None)
                share.set_mute(False, None)


def listening(ident: str) -> tuple[bool, str]:
    """Галочка «Прослушивать с данного устройства»: стоит ли она и куда идёт звук."""
    out = []
    with _policy() as policy:
        for key in (LISTEN_ON, LISTEN_TO):
            value = VARIANT()
            policy.get(ident, False, ctypes.byref(key), ctypes.byref(value))
            out.append(value.read())
            value.clear()
    return bool(out[0]), out[1] or ""


def listen(ident: str, on: bool, to: str = "") -> None:
    """Ставит или снимает эту галочку."""
    with _policy() as policy:
        value = VARIANT.words(to) if to else VARIANT()
        policy.put(ident, False, ctypes.byref(LISTEN_TO), ctypes.byref(value))
        value = VARIANT.yes(on)
        policy.put(ident, False, ctypes.byref(LISTEN_ON), ctypes.byref(value))
