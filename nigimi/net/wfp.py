"""Глушилка: закрывает программе сеть встроенным фильтром Windows, без своего драйвера.

Правила живут в «динамическом сеансе». Как только программа закрылась, пусть даже
аварийно, Windows сама их стирает. Поэтому приложение не останется без интернета навсегда,
как это было в версии 2.0.
"""

from __future__ import annotations

import ctypes
import hashlib
import struct
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes as w

from ..system import winapi
from ..system.winapi import GUID, WinError


class DISPLAY(ctypes.Structure):
    _fields_ = [("name", w.LPCWSTR), ("description", w.LPCWSTR)]


class BLOB(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


class SESSION(ctypes.Structure):
    _fields_ = [
        ("sessionKey", GUID), ("displayData", DISPLAY), ("flags", ctypes.c_uint32),
        ("txnWaitTimeoutInMSec", ctypes.c_uint32), ("processId", ctypes.c_uint32), ("sid", ctypes.c_void_p),
        ("username", w.LPCWSTR), ("kernelMode", ctypes.c_int32),
    ]


class SUBLAYER(ctypes.Structure):
    _fields_ = [
        ("subLayerKey", GUID), ("displayData", DISPLAY), ("flags", ctypes.c_uint32),
        ("providerKey", ctypes.c_void_p), ("providerData", BLOB), ("weight", ctypes.c_uint16),
    ]


class _VALUE(ctypes.Union):
    _fields_ = [("uint8", ctypes.c_uint8), ("uint16", ctypes.c_uint16), ("uint32", ctypes.c_uint32),
                ("ptr", ctypes.c_void_p)]


class VALUE(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("v", _VALUE)]


class CONDITION(ctypes.Structure):
    _fields_ = [("fieldKey", GUID), ("matchType", ctypes.c_uint32), ("value", VALUE)]


class ACTION(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("filterType", GUID)]


class _CONTEXT(ctypes.Union):
    _fields_ = [("raw", ctypes.c_uint64), ("key", GUID)]


class FILTER(ctypes.Structure):
    _fields_ = [
        ("filterKey", GUID), ("displayData", DISPLAY), ("flags", ctypes.c_uint32),
        ("providerKey", ctypes.c_void_p), ("providerData", BLOB), ("layerKey", GUID), ("subLayerKey", GUID),
        ("weight", VALUE), ("numFilterConditions", ctypes.c_uint32),
        ("filterCondition", ctypes.POINTER(CONDITION)), ("action", ACTION), ("context", _CONTEXT),
        ("reserved", ctypes.c_void_p), ("filterId", ctypes.c_uint64), ("effectiveWeight", VALUE),
    ]


LAYERS = (
    "c38d57d1-05a7-4c33-904f-7fbceee60e82",  # исходящие соединения IPv4
    "4a72393b-319f-44bc-84c3-ba54dcb3b6b4",  # исходящие соединения IPv6
    "e1cd9fe7-f4b5-4273-96c0-592e487b8650",  # входящие соединения IPv4
    "a3b42c97-9f04-4672-b87e-cee9c483257f",  # входящие соединения IPv6
)
OUTGOING, INCOMING = LAYERS[:2], LAYERS[2:]
CONDITION_APP = "d78e1e87-8644-4ea5-9437-d809ecefc971"
CONDITION_USER = "af043a0a-b34d-4f86-979c-c90371af6e66"
CONDITION_REMOTE_PORT = "c35a604d-d22b-4e1a-91b4-68f674ee674b"
CONDITION_LOCAL_PORT = "0c1ba1af-5765-453f-af22-a8f791ac775b"
SESSION_DYNAMIC = 0x1
ACTION_BLOCK = 0x1001
TYPE_UINT8, TYPE_UINT16, TYPE_BLOB, TYPE_DESCRIPTOR = 1, 2, 12, 14
FILES_PORT, NEIGHBOURS_PORT = 80, 7680  # сами файлы обновлений и обмен ими с соседними компьютерами


class _USTRING(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_uint16), ("MaximumLength", ctypes.c_uint16), ("Buffer", ctypes.c_void_p)]


def _downcase(text: str) -> str:
    """Нижний регистр по правилам ядра Windows, включая кириллицу."""
    raw = ctypes.create_unicode_buffer(text)
    out = ctypes.create_unicode_buffer(len(text) + 1)
    size = len(text.encode("utf-16-le"))
    source = _USTRING(size, size + 2, ctypes.addressof(raw))
    target = _USTRING(0, size + 2, ctypes.addressof(out))
    if ctypes.WinDLL("ntdll").RtlDowncaseUnicodeString(ctypes.byref(target), ctypes.byref(source), False):
        return text.lower()
    return out.value


def native_id(path: str) -> bytes:
    """Имя программы в том виде, в каком его видит фильтр Windows.

    Системная FwpmGetAppIdFromFileName0 оставляет большие русские буквы большими, а фильтр
    сравнивает с маленькими. Правило для C:\\Users\\Иван\\... добавлялось и молча не работало.
    Поэтому имя считаем ещё и сами (поймано проверкой на Windows Server 2025).
    """
    device = ctypes.create_unicode_buffer(1024)
    if not winapi.kernel32.QueryDosDeviceW(path[:2], device, 1024):
        raise WinError(f"Не нашла диск {path[:2]}", ctypes.get_last_error())
    return (_downcase(device.value + path[2:]) + "\0").encode("utf-16-le")


def _conditions(*parts: tuple[str, int, int]) -> ctypes.Array:
    """Поле, вид значения и само значение. Разные поля Windows понимает как «и», одинаковые как «или»."""
    conds = (CONDITION * len(parts))()
    for cond, (field, kind, value) in zip(conds, parts):
        cond.fieldKey = GUID.of(field)
        cond.value.type = kind
        if kind == TYPE_UINT16:
            cond.value.v.uint16 = value
        else:
            cond.value.v.ptr = value
    return conds


@contextmanager
def _app(path: str) -> Iterator[int]:
    """Имя программы для правила. Живёт, пока правило добавляется."""
    own = native_id(path)
    data = ctypes.create_string_buffer(own, len(own))
    blob = BLOB(len(own), ctypes.addressof(data))
    yield ctypes.addressof(blob)


@contextmanager
def _owners(*sids: str) -> Iterator[int]:
    """Пропуск, по которому фильтр узнаёт, от чьего имени открыто соединение."""
    convert = winapi.advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = [w.LPCWSTR, w.DWORD, ctypes.c_void_p, ctypes.c_void_p]
    descriptor, size = ctypes.c_void_p(), w.DWORD()
    text = "O:SYG:SYD:" + "".join(f"(A;;CCRC;;;{sid})" for sid in sids)
    if not convert(text, 1, ctypes.byref(descriptor), ctypes.byref(size)):
        raise WinError("Пропуск для фильтра", ctypes.get_last_error())
    try:
        blob = BLOB(size.value, descriptor.value)
        yield ctypes.addressof(blob)
    finally:
        winapi.kernel32.LocalFree(descriptor)


def service_sid(name: str) -> str:
    """Личный номер службы. Все службы живут в одинаковых svchost.exe, отличить их можно только по нему."""
    digest = hashlib.sha1(name.upper().encode("utf-16-le")).digest()
    return "S-1-5-80-" + "-".join(map(str, struct.unpack("<5I", digest)))


class Muter:
    """Держит сеанс фильтрации и правила по путям программ."""

    def __init__(self) -> None:
        self._api = ctypes.WinDLL("fwpuclnt")
        for name in ("FwpmEngineOpen0", "FwpmEngineClose0", "FwpmSubLayerAdd0", "FwpmFilterAdd0",
                     "FwpmFilterDeleteById0", "FwpmGetAppIdFromFileName0"):
            getattr(self._api, name).restype = w.DWORD
        self._api.FwpmFilterDeleteById0.argtypes = [w.HANDLE, ctypes.c_uint64]
        self._api.FwpmEngineClose0.argtypes = [w.HANDLE]
        self._engine = w.HANDLE()
        # свой слой у каждого сеанса: игровой режим и сетевой помощник держат правила одновременно, а в чужой
        # временный слой Windows ничего добавлять не даёт
        self._layer = str(uuid.uuid4())
        self._rules: dict[str, list[int]] = {}

    @property
    def paths(self) -> list[str]:
        return list(self._rules)

    def _open(self) -> None:
        if self._engine:
            return
        session = SESSION()
        session.displayData = DISPLAY("Nigimi", "Временные правила Nigimi")
        session.flags = SESSION_DYNAMIC
        engine = w.HANDLE()
        code = self._api.FwpmEngineOpen0(None, 10, None, ctypes.byref(session), ctypes.byref(engine))
        if code:
            raise WinError("Фильтр Windows не открылся", code)
        layer = SUBLAYER()
        layer.subLayerKey = GUID.of(self._layer)
        layer.displayData = DISPLAY("Nigimi", "Глушилка")
        layer.weight = 0xFFFF
        code = self._api.FwpmSubLayerAdd0(engine, ctypes.byref(layer), None)
        if code:
            self._api.FwpmEngineClose0(engine)
            raise WinError("Слой фильтра не создан", code)
        self._engine = engine

    def windows_id(self, path: str) -> bytes:
        """Имя программы, как его считает сама Windows (нужно для проверок)."""
        blob = ctypes.POINTER(BLOB)()
        code = self._api.FwpmGetAppIdFromFileName0(w.LPCWSTR(path), ctypes.byref(blob))
        if code:
            raise WinError(f"Не нашла файл {path}", code)
        try:
            return ctypes.string_at(blob.contents.data, blob.contents.size)
        finally:
            self._api.FwpmFreeMemory0(ctypes.byref(blob))

    def add(self, path: str) -> bool:
        """Закрывает сеть программе. True, если правило новое."""
        key = path.lower()
        if key in self._rules:
            return False
        self._open()
        blob = ctypes.POINTER(BLOB)()
        code = self._api.FwpmGetAppIdFromFileName0(w.LPCWSTR(path), ctypes.byref(blob))
        if code:
            raise WinError(f"Не нашла файл {path}", code)
        try:
            with _app(path) as own:
                both = [(CONDITION_APP, TYPE_BLOB, name) for name in (ctypes.cast(blob, ctypes.c_void_p).value, own)]
                self._rules[key] = self._block(_conditions(*both), "Программа заглушена")
        finally:
            self._api.FwpmFreeMemory0(ctypes.byref(blob))
        return True

    def add_service(self, name: str) -> bool:
        """Закрывает сеть одной службе Windows, не трогая остальные. Только то, что она открывает от своего имени."""
        key = f"service:{name.lower()}"
        if key in self._rules:
            return False
        self._open()
        with _owners(service_sid(name)) as owner:
            self._rules[key] = self._block(_conditions((CONDITION_USER, TYPE_DESCRIPTOR, owner)), "Служба Windows ждёт конца игры")
        return True

    def add_downloads(self) -> bool:
        """Закрывает загрузки, которые Windows ведёт сама: обновления, магазин, фоновая передача.

        Оптимизация доставки, BITS и центр обновления выходят в сеть от имени того, кто попросил, поэтому
        правило по службе их не видит (поймано проверкой на Windows Server 2025). Узнаём их сразу по трём
        приметам: общий процесс служб, чужое имя и порт, по которому Windows качает файлы. Вход в учётную
        запись и Xbox идёт другим портом, а DNS и проверка интернета работают от своего имени: их не задевает.
        """
        if "downloads" in self._rules:
            return False
        self._open()
        title = "Загрузки Windows ждут конца игры"
        with _app(winapi.system_exe("svchost.exe")) as app, _owners("SY", "IU", winapi.own_sid()) as owner:
            services = (CONDITION_APP, TYPE_BLOB, app)
            numbers = self._block(_conditions(
                services, (CONDITION_USER, TYPE_DESCRIPTOR, owner),
                (CONDITION_REMOTE_PORT, TYPE_UINT16, FILES_PORT), (CONDITION_REMOTE_PORT, TYPE_UINT16, NEIGHBOURS_PORT)), title, OUTGOING)
            self._rules["downloads"] = numbers
            numbers += self._block(_conditions(services, (CONDITION_LOCAL_PORT, TYPE_UINT16, NEIGHBOURS_PORT)), title, INCOMING)
        return True

    def _block(self, conds, title: str, layers: tuple[str, ...] = LAYERS) -> list[int]:
        """Одно и то же запрещающее правило на всех слоях. Либо встают все, либо ни одного."""
        added: list[int] = []
        try:
            for layer in layers:
                rule = FILTER()
                rule.displayData = DISPLAY("Nigimi", title)
                rule.layerKey = GUID.of(layer)
                rule.subLayerKey = GUID.of(self._layer)
                rule.weight.type = TYPE_UINT8
                rule.weight.v.uint8 = 15
                rule.numFilterConditions = len(conds)
                rule.filterCondition = conds
                rule.action.type = ACTION_BLOCK
                number = ctypes.c_uint64()
                code = self._api.FwpmFilterAdd0(self._engine, ctypes.byref(rule), None, ctypes.byref(number))
                if code:
                    raise WinError("Правило не добавилось", code)
                added.append(number.value)
        except Exception:
            for number in added:
                self._api.FwpmFilterDeleteById0(self._engine, number)
            raise
        return added

    def remove(self, path: str) -> bool:
        numbers = self._rules.pop(path.lower(), None)
        if numbers is None:
            return False
        for number in numbers:
            self._api.FwpmFilterDeleteById0(self._engine, number)
        return True

    def close(self) -> None:
        """Закрывает сеанс: Windows сама убирает все правила."""
        if self._engine:
            self._api.FwpmEngineClose0(self._engine)
        self._engine = w.HANDLE()
        self._rules.clear()


def supported() -> bool:
    return winapi.WINDOWS
