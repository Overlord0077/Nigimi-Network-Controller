"""Железо: планки памяти, диски и драйвер видеокарты. Только чтение."""

from __future__ import annotations

import ctypes
import json
import struct
import time
from ctypes import wintypes as w
from dataclasses import dataclass
from datetime import date

import psutil

from ..core import log
from . import registry, tools, winapi

LOG = log.get("hardware")
DISPLAY = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
KINDS = {0x18: "DDR3", 0x1A: "DDR4", 0x1E: "LPDDR4", 0x22: "DDR5", 0x23: "LPDDR5"}


# --- оперативная память -------------------------------------------------------------------------------

@dataclass(frozen=True)
class Stick:
    """Планка памяти. rated: сколько умеет, speed: на чём работает, в миллионах передач в секунду."""

    size: int  # мегабайты
    kind: str
    rated: int
    speed: int


def parse_sticks(table: bytes) -> list[Stick]:
    """Планки из таблицы SMBIOS, где материнская плата описывает сама себя."""
    out, place = [], 0
    while place + 4 <= len(table):
        kind, length = table[place], table[place + 1]
        if length < 4:
            break
        body = table[place:place + length]
        if kind == 17 and length >= 0x17:
            size = struct.unpack_from("<H", body, 0x0C)[0]
            if size == 0x7FFF and length >= 0x20:
                size = struct.unpack_from("<I", body, 0x1C)[0] & 0x7FFFFFFF
            elif size & 0x8000:
                size = (size & 0x7FFF) // 1024  # старший бит: размер записан в килобайтах
            if size and size != 0xFFFF:
                rated = struct.unpack_from("<H", body, 0x15)[0]
                speed = struct.unpack_from("<H", body, 0x20)[0] if length >= 0x22 else 0
                out.append(Stick(size, KINDS.get(body[0x12], ""), rated, speed or rated))
        place += length
        end = table.find(b"\0\0", place)  # после записи идут её строки, в конце два нуля
        if end < 0 or kind == 127:
            break
        place = end + 2
    return out


def sticks() -> list[Stick]:
    provider = 0x52534D42  # 'RSMB'
    size = winapi.kernel32.GetSystemFirmwareTable(provider, 0, None, 0)
    if not size:
        return []
    data = ctypes.create_string_buffer(size)
    if winapi.kernel32.GetSystemFirmwareTable(provider, 0, data, size) != size:
        return []
    return parse_sticks(data.raw[8:])


# --- диски ----------------------------------------------------------------------------------------------

class _QUERY(ctypes.Structure):
    _fields_ = [("property", ctypes.c_uint32), ("kind", ctypes.c_uint32), ("extra", ctypes.c_ubyte * 4)]


class _SEEK(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("size", ctypes.c_uint32), ("spins", ctypes.c_ubyte)]


def spins(letter: str) -> bool | None:
    """Крутится ли диск внутри: True у жёсткого, False у SSD, None, если Windows не знает."""
    api = winapi.kernel32
    api.CreateFileW.restype = w.HANDLE
    handle = api.CreateFileW(f"\\\\.\\{letter[0]}:", 0, 3, None, 3, 0, None)
    if handle in (None, winapi.INVALID_HANDLE):
        return None
    try:
        query, answer, got = _QUERY(7, 0), _SEEK(), w.DWORD()
        ok = api.DeviceIoControl(w.HANDLE(handle), 0x2D1400, ctypes.byref(query), ctypes.sizeof(query),
                                 ctypes.byref(answer), ctypes.sizeof(answer), ctypes.byref(got), None)
        return bool(answer.spins) if ok and got.value >= ctypes.sizeof(answer) - 3 else None
    finally:
        api.CloseHandle(w.HANDLE(handle))


@dataclass(frozen=True)
class Disk:
    name: str
    healthy: bool


def disks() -> list[Disk]:
    """Диски и их самочувствие, как его видит сама Windows."""
    done = tools.powershell("@(Get-CimInstance -Namespace root/Microsoft/Windows/Storage -ClassName MSFT_PhysicalDisk"
                            " | Select-Object FriendlyName, HealthStatus) | ConvertTo-Json -Compress", 40)
    if done.returncode:
        raise OSError("Windows не рассказала про диски")
    found = json.loads(done.stdout.decode("utf-8", "replace").strip() or "[]")
    return [Disk(str(row.get("FriendlyName") or "").strip(), row.get("HealthStatus") in (0, 5, None))
            for row in (found if isinstance(found, list) else [found])]


# --- видеодрайвер -----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Driver:
    maker: str  # nvidia, amd, intel
    name: str
    made: date


def parse_date(text: str) -> date | None:
    try:
        month, day, year = (int(part) for part in text.split("-"))
        return date(year, month, day)
    except ValueError:
        return None


def driver() -> Driver | None:
    """Драйвер главной видеокарты: отдельная карта важнее встроенной."""
    found = []
    for number in registry.subkeys("HKLM", DISPLAY):
        if not number.isdigit():
            continue
        read = {n: (registry.read("HKLM", f"{DISPLAY}\\{number}", n) or ("",))[0]
                for n in ("ProviderName", "DriverDesc", "DriverDate")}
        made = parse_date(str(read["DriverDate"]))
        maker = next((key for key, words in (("nvidia", ("nvidia",)), ("amd", ("advanced micro", "amd", "ati ")),
                                             ("intel", ("intel",)))
                      if any(word in str(read["ProviderName"]).lower() for word in words)), "")
        if made and maker:
            found.append(Driver(maker, str(read["DriverDesc"]), made))
    order = ("nvidia", "amd", "intel")
    return min(found, key=lambda d: (order.index(d.maker), -d.made.toordinal()), default=None)


# --- питание --------------------------------------------------------------------------------------------------

class _POWER(ctypes.Structure):
    _fields_ = [("cable", ctypes.c_ubyte), ("battery", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                ("saver", ctypes.c_ubyte), ("left", ctypes.c_uint32), ("full", ctypes.c_uint32)]


def guarded() -> bool | None:
    """Работает ли хоть какой-нибудь антивирус. None: Windows не сказала."""
    try:
        ask = ctypes.WinDLL("wscapi").WscGetSecurityProviderHealth
    except OSError:  # на серверной Windows центра безопасности нет
        return None
    health = ctypes.c_int()
    code = ask(4, ctypes.byref(health))
    if code < 0 or (code == 1 and time.time() - psutil.boot_time() < 600):
        return None  # после включения компьютера центр безопасности запускается не сразу
    return health.value != 2


def on_battery() -> bool:
    state = _POWER()
    return bool(winapi.kernel32.GetSystemPowerStatus(ctypes.byref(state))) and state.cable == 0
