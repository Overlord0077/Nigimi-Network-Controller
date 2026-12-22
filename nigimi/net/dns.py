"""DNS: замер серверов, смена с проверкой и возврат как было."""

from __future__ import annotations

import ctypes
import ipaddress
import random
import socket
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes as w
from dataclasses import dataclass

from ..system import registry, winapi
from ..system.winapi import GUID, WinError

INTERFACES = {4: r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces",
              6: r"SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters\Interfaces"}
NAMES = ("steampowered.com", "discord.com", "youtube.com", "github.com", "cloudflare.com")


@dataclass(frozen=True)
class Server:
    key: str
    name: str
    v4: tuple[str, ...]
    v6: tuple[str, ...] = ()


SERVERS = (
    Server("cloudflare", "Cloudflare", ("1.1.1.1", "1.0.0.1"), ("2606:4700:4700::1111", "2606:4700:4700::1001")),
    Server("google", "Google", ("8.8.8.8", "8.8.4.4"), ("2001:4860:4860::8888", "2001:4860:4860::8844")),
    Server("quad9", "Quad9", ("9.9.9.9", "149.112.112.112"), ("2620:fe::fe", "2620:fe::9")),
    Server("adguard", "AdGuard", ("94.140.14.14", "94.140.15.15"), ("2a10:50c0::ad1:ff", "2a10:50c0::ad2:ff")),
    Server("opendns", "OpenDNS", ("208.67.222.222", "208.67.220.220"), ("2620:119:35::35", "2620:119:53::53")),
    Server("yandex", "Яндекс", ("77.88.8.8", "77.88.8.1"), ("2a02:6b8::feed:0ff", "2a02:6b8:0:1::feed:0ff")),
)


# --- замер ---------------------------------------------------------------------------

def question(name: str, number: int) -> bytes:
    """Обычный запрос «какой адрес у сайта»."""
    head = struct.pack(">6H", number, 0x0100, 1, 0, 0, 0)
    body = b"".join(bytes([len(part)]) + part.encode() for part in name.split("."))
    return head + body + b"\0" + struct.pack(">2H", 1, 1)


def ask(server: str, name: str, timeout: float = 1.2) -> float:
    """Сколько миллисекунд сервер отвечал. -1, если не ответил."""
    family = socket.AF_INET6 if ":" in server else socket.AF_INET
    number = random.randrange(1, 65535)
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        try:
            started = time.perf_counter()
            sock.connect((server, 53))
            sock.send(question(name, number))
            while True:
                reply = sock.recv(1500)
                if len(reply) >= 12 and struct.unpack(">H", reply[:2])[0] == number:
                    if reply[3] & 0x0F or not struct.unpack(">H", reply[6:8])[0]:
                        return -1.0
                    return (time.perf_counter() - started) * 1000
        except OSError:
            return -1.0


def measure(server: str, rounds: int = 2) -> tuple[float, float]:
    """(типичное время ответа, потери в процентах)."""
    times = [ask(server, name) for _ in range(rounds) for name in NAMES]
    good = sorted(t for t in times if t >= 0)
    loss = 100.0 * (len(times) - len(good)) / len(times)
    return (good[len(good) // 2] if good else -1.0), loss


def measure_all(servers: dict[str, str]) -> dict[str, tuple[float, float]]:
    """Меряет всех сразу. servers: ключ -> адрес."""
    with ThreadPoolExecutor(max_workers=max(1, len(servers))) as pool:
        return dict(zip(servers, pool.map(measure, servers.values())))


# --- смена --------------------------------------------------------------------------------

class SETTINGS(ctypes.Structure):
    _fields_ = [
        ("Version", ctypes.c_uint32), ("Flags", ctypes.c_uint64), ("Domain", ctypes.c_wchar_p),
        ("NameServer", ctypes.c_wchar_p), ("SearchList", ctypes.c_wchar_p), ("RegistrationEnabled", ctypes.c_uint32),
        ("RegisterAdapterName", ctypes.c_uint32), ("EnableLLMNR", ctypes.c_uint32),
        ("QueryAdapterName", ctypes.c_uint32), ("ProfileNameServer", ctypes.c_wchar_p),
    ]


def adapter() -> str:
    """Код сетевого адаптера, через который идёт интернет, вида {GUID}."""
    from .ping import gateway

    _, index = gateway()
    if not index:
        raise OSError("Нет подключения к интернету")
    luid, guid = ctypes.c_uint64(), GUID()
    code = winapi.iphlpapi.ConvertInterfaceIndexToLuid(index, ctypes.byref(luid))
    code = code or winapi.iphlpapi.ConvertInterfaceLuidToGuid(ctypes.byref(luid), ctypes.byref(guid))
    if code:
        raise WinError("Сетевой адаптер не найден", code)
    return "{" + str(guid).upper() + "}"


def _stored(card: str, family: int, name: str) -> list[str]:
    value = registry.read("HKLM", f"{INTERFACES[family]}\\{card}", name)
    text = value[0] if value and isinstance(value[0], str) else ""
    return [part for part in text.replace(",", " ").split() if part]


def manual(card: str) -> dict[str, list[str]]:
    """Серверы, прописанные вручную. Пустые списки: всё выдаёт роутер."""
    return {"v4": _stored(card, 4, "NameServer"), "v6": _stored(card, 6, "NameServer")}


def current(card: str) -> list[str]:
    """Какие серверы IPv4 действуют сейчас."""
    return _stored(card, 4, "NameServer") or _stored(card, 4, "DhcpNameServer")


def _set(card: str, family: int, servers: list[str]) -> None:
    api = winapi.iphlpapi.SetInterfaceDnsSettings
    api.argtypes = [GUID, ctypes.POINTER(SETTINGS)]
    data = SETTINGS()
    data.Version = 1
    data.Flags = 0x2 | (0x1 if family == 6 else 0)
    data.NameServer = ",".join(servers)
    code = api(GUID.of(card), ctypes.byref(data))
    if code:
        raise WinError(f"DNS IPv{family} не сменился", code)
    if _stored(card, family, "NameServer") != servers:
        raise OSError(f"Windows не приняла DNS IPv{family}")


def flush() -> bool:
    """Чистит кэш DNS."""
    return bool(ctypes.WinDLL("dnsapi").DnsFlushResolverCache())


def works(timeout: float = 5.0) -> bool:
    """Открываются ли сайты через системный DNS."""
    def look(name: str) -> bool:
        try:
            return bool(socket.getaddrinfo(name, 443, type=socket.SOCK_STREAM))
        except OSError:
            return False

    flush()
    pool = ThreadPoolExecutor(max_workers=3)
    try:
        jobs = [pool.submit(look, name) for name in NAMES[:3]]
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            if any(job.done() and job.result() for job in jobs):
                return True
            if all(job.done() for job in jobs):
                return False
            time.sleep(0.05)
        return False
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def has_ipv6(card: str) -> bool:
    return bool(_stored(card, 6, "NameServer") or _stored(card, 6, "Dhcpv6DNSServers")) or _global_v6()


def _global_v6() -> bool:
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as sock:
            sock.connect(("2606:4700:4700::1111", 53))
            return ipaddress.ip_address(sock.getsockname()[0].split("%")[0]).is_global
    except OSError:
        return False


def apply(card: str, v4: list[str], v6: list[str]) -> None:
    """Ставит серверы. Если сайты перестали открываться, возвращает прежние и сообщает об этом."""
    before = manual(card)
    try:
        _set(card, 4, v4)
        # чужой IPv6-сервер от роутера отвечал бы вперемешку с нашим, поэтому меняем оба
        if v6 and has_ipv6(card):
            _set(card, 6, v6)
        if not works():
            raise OSError("Сайты через этот DNS не открываются")
    except OSError:
        restore(card, before)
        raise


def restore(card: str, before: dict[str, list[str]]) -> None:
    _set(card, 4, before.get("v4", []))
    if before.get("v6") or _stored(card, 6, "NameServer"):
        _set(card, 6, before.get("v6", []))
    flush()


def valid(text: str) -> list[str]:
    """Адреса из строки, которую ввёл человек. Ошибка, если это не адреса."""
    out = []
    for part in text.replace(",", " ").replace(";", " ").split():
        address = ipaddress.ip_address(part)
        if address.is_unspecified or address.is_multicast:
            raise ValueError(part)
        out.append(str(address))
    return out
