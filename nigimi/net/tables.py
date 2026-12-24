"""Какие порты какому процессу принадлежат. Берём прямо из таблиц Windows."""

from __future__ import annotations

import ctypes
import struct
from ctypes import wintypes as w

from ..system import winapi

AF_INET, AF_INET6 = 2, 23
TCP_TABLE_OWNER_PID_ALL = 5
UDP_TABLE_OWNER_PID = 1
LISTEN, ESTABLISHED = 2, 5
STATS_REC, STATS_OBS_REC = 5, 6  # что мы сказали о своём окне и что сказала другая сторона
_TCP4 = struct.Struct("<6I")
_TCP6 = struct.Struct("<16sII16sIIII")
_UDP4 = struct.Struct("<3I")
_UDP6 = struct.Struct("<16sIII")


def _port(value: int) -> int:
    return ((value & 0xFF) << 8) | ((value >> 8) & 0xFF)


def _table(func, family: int, kind: int) -> bytes:
    size = w.DWORD(65536)
    for _ in range(6):
        buf = ctypes.create_string_buffer(size.value)
        code = func(buf, ctypes.byref(size), False, family, kind, 0)
        if code == 0:
            return buf.raw[: size.value]
        if code != 122:  # ERROR_INSUFFICIENT_BUFFER
            raise winapi.WinError("Таблица соединений", code)
        size = w.DWORD(size.value + 16384)
    return b""


def _rows(raw: bytes, fmt: struct.Struct):
    if len(raw) < 4:
        return
    count = struct.unpack_from("<I", raw)[0]
    end = min(4 + count * fmt.size, 4 + ((len(raw) - 4) // fmt.size) * fmt.size)
    yield from fmt.iter_unpack(raw[4:end])


def ports_by_pid() -> tuple[dict[int, set[int]], dict[int, set[int]]]:
    """Две таблицы: PID -> локальные порты TCP и PID -> локальные порты UDP."""
    tcp: dict[int, set[int]] = {}
    udp: dict[int, set[int]] = {}
    api = winapi.iphlpapi
    for row in _rows(_table(api.GetExtendedTcpTable, AF_INET, TCP_TABLE_OWNER_PID_ALL), _TCP4):
        if row[0] != LISTEN:  # слушающие порты без соединения не нужны
            tcp.setdefault(row[5], set()).add(_port(row[2]))
    for row in _rows(_table(api.GetExtendedTcpTable, AF_INET6, TCP_TABLE_OWNER_PID_ALL), _TCP6):
        if row[6] != LISTEN:
            tcp.setdefault(row[7], set()).add(_port(row[2]))
    for row in _rows(_table(api.GetExtendedUdpTable, AF_INET, UDP_TABLE_OWNER_PID), _UDP4):
        udp.setdefault(row[2], set()).add(_port(row[1]))
    for row in _rows(_table(api.GetExtendedUdpTable, AF_INET6, UDP_TABLE_OWNER_PID), _UDP6):
        udp.setdefault(row[3], set()).add(_port(row[2]))
    return tcp, udp


class _REC(ctypes.Structure):
    """TCP_ESTATS_REC_ROD_v0"""
    _fields_ = [(name, w.DWORD) for name in (
        "CurRwinSent", "MaxRwinSent", "MinRwinSent", "LimRwin", "DupAckEpisodes", "DupAcksOut", "CeRcvd", "EcnSent",
        "EcnNoncesRcvd", "CurReasmQueue", "MaxReasmQueue")] + [
        ("CurAppRQueue", ctypes.c_size_t), ("MaxAppRQueue", ctypes.c_size_t), ("WinScaleSent", ctypes.c_uint8)]


class _OBS_REC(ctypes.Structure):
    """TCP_ESTATS_OBS_REC_ROD_v0"""
    _fields_ = [("CurRwinRcvd", w.DWORD), ("MaxRwinRcvd", w.DWORD), ("MinRwinRcvd", w.DWORD), ("WinScaleRcvd", ctypes.c_uint8)]


def _scale(row: bytes, tail: str) -> int | None:
    """Сдвиг окна у соединения. None, если Windows не ответила."""
    turn_on, ask = (getattr(winapi.iphlpapi, f"{verb}{tail}ConnectionEStats") for verb in ("SetPerTcp", "GetPerTcp"))
    on, found = ctypes.c_uint8(1), []
    for kind, answer in ((STATS_REC, _REC()), (STATS_OBS_REC, _OBS_REC())):
        if turn_on(row, kind, ctypes.byref(on), 0, 1, 0):
            return None
        if ask(row, kind, None, 0, 0, None, 0, 0, ctypes.byref(answer), 0, ctypes.sizeof(answer)):
            return None
        found.append(answer)
    mine, other = found[0].WinScaleSent, found[1].WinScaleRcvd
    # сдвиг действует, только если его назвали обе стороны
    return mine if mine <= 14 and other <= 14 else 0


def window_scales(ports: set[int], known=()) -> dict[bytes, int | None]:
    """Сдвиг окна у открытых соединений с этих портов, кроме уже известных. Ключ тот же, что у shaper.about."""
    api, out = winapi.iphlpapi, {}
    for state, laddr, lport, raddr, rport, _pid in _rows(
        _table(api.GetExtendedTcpTable, AF_INET, TCP_TABLE_OWNER_PID_ALL), _TCP4
    ):
        if state == ESTABLISHED and _port(lport) in ports:
            key = struct.pack("<II2s2s", laddr, raddr, _port(lport).to_bytes(2, "big"), _port(rport).to_bytes(2, "big"))
            if key not in known:
                out[key] = _scale(struct.pack("<5I", state, laddr, lport, raddr, rport), "")
    for laddr, lscope, lport, raddr, rscope, rport, state, _pid in _rows(
        _table(api.GetExtendedTcpTable, AF_INET6, TCP_TABLE_OWNER_PID_ALL), _TCP6
    ):
        if state == ESTABLISHED and _port(lport) in ports:
            key = laddr + raddr + _port(lport).to_bytes(2, "big") + _port(rport).to_bytes(2, "big")
            if key not in known:
                out[key] = _scale(struct.pack("<I16sII16sII", state, laddr, lscope, lport, raddr, rscope, rport), "6")
    return out


def drop_connections(pids: set[int]) -> int:
    """Рвёт открытые TCP-соединения IPv4 процессов, чтобы глушилка сработала сразу."""
    api = winapi.iphlpapi
    cut = 0
    for state, laddr, lport, raddr, rport, pid in _rows(
        _table(api.GetExtendedTcpTable, AF_INET, TCP_TABLE_OWNER_PID_ALL), _TCP4
    ):
        if pid in pids and state not in (1, 2) and laddr & 0xFF != 127:
            row = struct.pack("<5I", 12, laddr, lport, raddr, rport)  # 12 = удалить соединение
            if api.SetTcpEntry(row) == 0:
                cut += 1
    return cut
