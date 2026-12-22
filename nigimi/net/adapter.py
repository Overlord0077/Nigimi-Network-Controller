"""Через что идёт интернет: кабель, Wi‑Fi или VPN."""

from __future__ import annotations

import ctypes
import re
import struct
from ctypes import wintypes as w
from dataclasses import dataclass

from ..core import log
from ..system import winapi
from ..system.winapi import GUID
from .ping import gateway

LOG = log.get("adapter")
CABLE, WIFI, VPN, MOBILE, OTHER = "cable", "wifi", "vpn", "mobile", "other"
TYPES = {6: CABLE, 71: WIFI, 23: VPN, 131: VPN, 243: MOBILE, 244: MOBILE}
TUNNELS = re.compile(r"vpn|wireguard|wintun|tap-|tap0|warp|amnezia|openvpn|tunnel|zerotier|hamachi|radmin|nordlynx|"
                     r"proton|outline|sing-box|xray|v2ray|tun2socks", re.I)


class _ROW(ctypes.Structure):
    _fields_ = [
        ("Luid", ctypes.c_uint64), ("Index", ctypes.c_uint32), ("Guid", GUID), ("Alias", ctypes.c_uint16 * 257),
        ("Description", ctypes.c_uint16 * 257), ("PhysicalAddressLength", ctypes.c_uint32),
        ("PhysicalAddress", ctypes.c_ubyte * 32), ("PermanentAddress", ctypes.c_ubyte * 32),
        ("Mtu", ctypes.c_uint32), ("Type", ctypes.c_uint32), ("TunnelType", ctypes.c_uint32),
        ("MediaType", ctypes.c_uint32), ("PhysicalMediumType", ctypes.c_uint32), ("AccessType", ctypes.c_uint32),
        ("DirectionType", ctypes.c_uint32), ("Flags", ctypes.c_ubyte), ("OperStatus", ctypes.c_uint32),
        ("AdminStatus", ctypes.c_uint32), ("MediaConnectState", ctypes.c_uint32), ("NetworkGuid", GUID),
        ("ConnectionType", ctypes.c_uint32), ("Send", ctypes.c_uint64), ("Receive", ctypes.c_uint64),
        ("Counters", ctypes.c_uint64 * 18),
    ]


@dataclass(frozen=True)
class Adapter:
    kind: str = OTHER
    name: str = ""
    mbit: int = 0  # скорость самого соединения, а не тарифа
    signal: int = -1  # Wi‑Fi: 0–100, -1 если неизвестно


def kind_of(number: int, name: str) -> str:
    """Часть VPN притворяется обычной сетевой картой, поэтому смотрим ещё и на название."""
    return VPN if TUNNELS.search(name) else TYPES.get(number, OTHER)


def _text(raw) -> str:
    return bytes(raw).decode("utf-16-le", "replace").split("\0", 1)[0]


def current() -> Adapter | None:
    """Адаптер, через который сейчас идёт интернет. None: интернета нет."""
    _router, index = gateway()
    if not index:
        return None
    row = _ROW()
    row.Index = index
    if winapi.iphlpapi.GetIfEntry2(ctypes.byref(row)):
        return None
    name = _text(row.Description)
    kind = kind_of(row.Type, f"{name} {_text(row.Alias)}")
    speed = min(row.Send, row.Receive)
    return Adapter(kind, name, 0 if speed >= 2 ** 63 else round(speed / 1_000_000), wifi_signal() if kind == WIFI else -1)


def wifi_signal() -> int:
    """Качество Wi‑Fi в процентах. Новые Windows без разрешения на геопозицию его не говорят."""
    try:
        api = ctypes.WinDLL("wlanapi")
    except OSError:
        return -1
    handle, version = w.HANDLE(), w.DWORD()
    if api.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(handle)):
        return -1
    listing, data = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        if api.WlanEnumInterfaces(handle, None, ctypes.byref(listing)):
            return -1
        count = struct.unpack("<I", ctypes.string_at(listing.value, 4))[0]
        for number in range(count):  # заголовок 8 байт, затем записи по 532 байта, номер карты в начале
            card = GUID.from_buffer_copy(ctypes.string_at(listing.value + 8 + number * 532, 16))
            size = w.DWORD()
            if api.WlanQueryInterface(handle, ctypes.byref(card), 7, None, ctypes.byref(size), ctypes.byref(data), None):
                continue
            raw = ctypes.string_at(data.value, size.value)
            api.WlanFreeMemory(data)
            if len(raw) >= 580:
                return min(100, struct.unpack_from("<I", raw, 576)[0])
        return -1
    finally:
        if listing.value:
            api.WlanFreeMemory(listing)
        api.WlanCloseHandle(handle, None)
