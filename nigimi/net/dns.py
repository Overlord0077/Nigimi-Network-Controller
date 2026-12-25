"""DNS: замер серверов, смена с проверкой и возврат как было.

Спросить сервер можно двумя способами: обычным и зашифрованным (doh.py). Обычный быстрее на первом вопросе,
зашифрованный проходит там, где провайдер или мобильный оператор не выпускает чужие DNS.
"""

from __future__ import annotations

import ctypes
import ipaddress
import random
import socket
import struct
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from ..core.i18n import tr
from ..system import registry, winapi
from ..system.winapi import GUID, WinError
from . import doh

INTERFACES = {4: r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces",
              6: r"SYSTEM\CurrentControlSet\Services\Tcpip6\Parameters\Interfaces"}
NAMES = ("steampowered.com", "discord.com", "youtube.com", "github.com", "cloudflare.com")
NOBODY = "192.0.2.1"  # адрес из учебников, сервера там нет. Если оттуда пришёл ответ, это отвечает сам провайдер


PLAIN, SECURE = "plain", "secure"
# сколько ждать ответа и после скольких промахов подряд больше не ждать: на мобильном интернете дорога долгая, пакеты теряются
WAIT = {PLAIN: 1.5, SECURE: 5.0}
PATIENCE = {PLAIN: 2, SECURE: 1}


@dataclass(frozen=True)
class Server:
    key: str
    name: str
    v4: tuple[str, ...]
    v6: tuple[str, ...]
    doh: str  # сюда идут зашифрованные вопросы


SERVERS = (
    Server("cloudflare", "Cloudflare", ("1.1.1.1", "1.0.0.1"), ("2606:4700:4700::1111", "2606:4700:4700::1001"),
           "https://cloudflare-dns.com/dns-query"),
    Server("google", "Google", ("8.8.8.8", "8.8.4.4"), ("2001:4860:4860::8888", "2001:4860:4860::8844"),
           "https://dns.google/dns-query"),
    Server("quad9", "Quad9", ("9.9.9.9", "149.112.112.112"), ("2620:fe::fe", "2620:fe::9"), "https://dns.quad9.net/dns-query"),
    Server("adguard", "AdGuard", ("94.140.14.14", "94.140.15.15"), ("2a10:50c0::ad1:ff", "2a10:50c0::ad2:ff"),
           "https://dns.adguard-dns.com/dns-query"),
    Server("opendns", "OpenDNS", ("208.67.222.222", "208.67.220.220"), ("2620:119:35::35", "2620:119:53::53"),
           "https://doh.opendns.com/dns-query"),
    Server("yandex", "Yandex", ("77.88.8.8", "77.88.8.1"), ("2a02:6b8::feed:0ff", "2a02:6b8:0:1::feed:0ff"),
           "https://common.dot.dns.yandex.net/dns-query"),
)
TEMPLATES = {ipaddress.ip_address(address): server.doh for server in SERVERS for address in (*server.v4, *server.v6)}


def template(address: str) -> str:
    """Куда этому серверу слать зашифрованные вопросы. Пусто: не знаем, есть ли у него такое."""
    return TEMPLATES.get(ipaddress.ip_address(address), "")


# --- замер ---------------------------------------------------------------------------

def question(name: str, number: int) -> bytes:
    """Обычный запрос «какой адрес у сайта»."""
    head = struct.pack(">6H", number, 0x0100, 1, 0, 0, 0)
    body = b"".join(bytes([len(part)]) + part.encode() for part in name.split("."))
    return head + body + b"\0" + struct.pack(">2H", 1, 1)


def ask(server: str, name: str, timeout: float = WAIT[PLAIN]) -> float:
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


@dataclass(frozen=True)
class Reply:
    """Как сервер отвечает отсюда. ms меньше нуля: молчит."""

    ms: float = -1.0
    loss: float = 100.0

    @property
    def good(self) -> bool:
        return self.ms >= 0 and self.loss < 50


def measure(address: str, way: str, names: Iterable[str] = NAMES) -> Reply:
    """Спрашивает сервер про каждый сайт. Если первые вопросы остались без ответа, остальных не задаёт."""
    link = template(address) if way == SECURE else ""
    if way == SECURE and not link:
        return Reply()
    times: list[float] = []
    for name in names:
        times.append(doh.ask(address, link, name, WAIT[way]) if link else ask(address, name))
        if len(times) >= PATIENCE[way] and max(times) < 0:
            break
    good = sorted(t for t in times if t >= 0)
    return Reply(good[len(good) // 2], 100.0 * (len(times) - len(good)) / len(times)) if good else Reply()


def ways(addresses: Iterable[str]) -> list[str]:
    """Какими способами до этих серверов вообще есть смысл достучаться."""
    return [PLAIN, SECURE] if doh.CAN and any(map(template, addresses)) else [PLAIN]


def stolen() -> bool:
    """Перехватывает ли провайдер обычные вопросы: тогда до чужого сервера они не доходят, что ни поставь."""
    return any(ask(NOBODY, name, 0.8) >= 0 for name in NAMES[:2])


def measure_all(servers: dict[str, list[str]], told: Callable[[str, str, Reply], None]) -> bool:
    """Меряет всех сразу и рассказывает про каждого, как только он ответил. servers: ключ -> адреса, главный первым.

    Возвращает, перехватывает ли провайдер обычные вопросы.
    """
    def one(key: str, way: str) -> tuple[str, str, Reply]:
        reply = Reply()
        for address in servers[key]:  # главный адрес молчит, а запасной отвечает: такое бывает
            if (reply := measure(address, way)).good:
                break
        return key, way, reply

    jobs = [(key, way) for key, addresses in servers.items() for way in ways(addresses)]
    with ThreadPoolExecutor(max_workers=len(jobs) + 1) as pool:
        thief = pool.submit(stolen)
        for job in as_completed([pool.submit(one, *job) for job in jobs]):
            told(*job.result())
        return thief.result()


def reach(addresses: list[str]) -> dict[str, list[str]]:
    """Быстрая проверка перед сменой: способ -> адреса, которые так отвечают."""
    jobs = [(way, address) for way in ways(addresses) for address in addresses]
    with ThreadPoolExecutor(max_workers=len(jobs) + 1) as pool:
        thief = pool.submit(stolen)
        good = pool.map(lambda job: measure(job[1], job[0], NAMES[:3]).good, jobs)
        found: dict[str, list[str]] = {PLAIN: [], SECURE: []}
        for (way, address), fine in zip(jobs, good):
            if fine:
                found[way].append(address)
        if found[SECURE] and thief.result():
            found[PLAIN] = []  # ответил бы не этот сервер, а провайдер
        return found


# --- смена --------------------------------------------------------------------------------

class _LINK(ctypes.Structure):  # DNS_DOH_SERVER_SETTINGS
    _fields_ = [("Template", ctypes.c_wchar_p), ("Flags", ctypes.c_uint64)]


class _SERVER(ctypes.Structure):  # DNS_SERVER_PROPERTY
    _fields_ = [("Version", ctypes.c_uint32), ("Index", ctypes.c_uint32), ("Type", ctypes.c_int), ("Link", ctypes.POINTER(_LINK))]


class SETTINGS(ctypes.Structure):  # DNS_INTERFACE_SETTINGS3, а до поля ProfileNameServer то же самое, что первая версия
    _fields_ = [
        ("Version", ctypes.c_uint32), ("Flags", ctypes.c_uint64), ("Domain", ctypes.c_wchar_p),
        ("NameServer", ctypes.c_wchar_p), ("SearchList", ctypes.c_wchar_p), ("RegistrationEnabled", ctypes.c_uint32),
        ("RegisterAdapterName", ctypes.c_uint32), ("EnableLLMNR", ctypes.c_uint32),
        ("QueryAdapterName", ctypes.c_uint32), ("ProfileNameServer", ctypes.c_wchar_p),
        ("Unconstrained", ctypes.c_uint32), ("ExtraSearchList", ctypes.c_wchar_p), ("Count", ctypes.c_uint32),
        ("Servers", ctypes.POINTER(_SERVER)), ("ProfileCount", ctypes.c_uint32), ("ProfileServers", ctypes.c_void_p),
    ]


IPV6, NAMESERVER, DOH = 0x1, 0x2, 0x1000
Links = dict[str, tuple[str, int]]  # адрес сервера -> куда слать зашифрованные вопросы и с какими условиями


def adapter() -> str:
    """Код сетевого адаптера, через который идёт интернет, вида {GUID}."""
    from .ping import gateway

    _, index = gateway()
    if not index:
        raise OSError(tr("err_offline"))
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


def _links(card: str, family: int) -> Links:
    """Какие из прописанных вручную серверов Windows спрашивает зашифрованно."""
    data = SETTINGS(Version=3, Flags=NAMESERVER | DOH | (IPV6 if family == 6 else 0))
    api = winapi.iphlpapi.GetInterfaceDnsSettings
    api.argtypes = [GUID, ctypes.POINTER(SETTINGS)]
    if api(GUID.of(card), ctypes.byref(data)):
        return {}
    servers = [part for part in (data.NameServer or "").replace(",", " ").split() if part]
    found = {}
    for one in data.Servers[:data.Count] if data.Count and data.Servers else ():
        if one.Type == 1 and one.Link and one.Link.contents.Flags and one.Index < len(servers):
            found[servers[one.Index]] = (one.Link.contents.Template or "", one.Link.contents.Flags)
    winapi.iphlpapi.FreeInterfaceDnsSettings(ctypes.byref(data))
    return found


def manual(card: str) -> dict:
    """Серверы, прописанные вручную, и какие из них зашифрованы. Пустые списки: всё выдаёт роутер."""
    found: dict = {"v4": _stored(card, 4, "NameServer"), "v6": _stored(card, 6, "NameServer")}
    if doh.CAN and (links := _links(card, 4) | _links(card, 6)):
        found["doh"] = {address: list(link) for address, link in links.items()}
    return found


def current(card: str) -> list[str]:
    """Какие серверы IPv4 действуют сейчас."""
    return _stored(card, 4, "NameServer") or _stored(card, 4, "DhcpNameServer")


def given(card: str) -> list[str]:
    """Что выдал роутер или провайдер, даже если сейчас стоит другое."""
    return _stored(card, 4, "DhcpNameServer")


def _set(card: str, family: int, servers: list[str], links: dict | None = None) -> None:
    api = winapi.iphlpapi.SetInterfaceDnsSettings
    api.argtypes = [GUID, ctypes.POINTER(SETTINGS)]
    data = SETTINGS(Version=1, Flags=NAMESERVER | (IPV6 if family == 6 else 0), NameServer=",".join(servers))
    if doh.CAN:  # так заодно стирается шифрование, которое осталось от прошлых серверов
        data.Version, data.Flags = 3, data.Flags | DOH
        chosen = [(number, *links[address]) for number, address in enumerate(servers) if links and address in links]
        pages = (_LINK * len(chosen))(*[_LINK(page or None, flags) for _number, page, flags in chosen])
        rows = (_SERVER * len(chosen))(*[_SERVER(1, number, 1, ctypes.pointer(pages[at]))
                                         for at, (number, _page, _flags) in enumerate(chosen)])
        if chosen:
            data.Count, data.Servers = len(chosen), rows
    code = api(GUID.of(card), ctypes.byref(data))
    if code:
        raise WinError(f"DNS IPv{family} не сменился", code)
    # адреса IPv6 Windows записывает по-своему, поэтому сравниваем сами адреса, а не буквы
    if [*map(ipaddress.ip_address, _stored(card, family, "NameServer"))] != [*map(ipaddress.ip_address, servers)]:
        raise OSError(f"Windows не приняла DNS IPv{family}")


def flush() -> bool:
    """Чистит кэш DNS."""
    return bool(ctypes.WinDLL("dnsapi").DnsFlushResolverCache())


def works(timeout: float = 8.0) -> bool:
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


class Silent(OSError):
    """Сервер отсюда не отвечает. Настройки остались прежними."""


class Broken(OSError):
    """Сервер отвечает, но сайты через него не открылись. Прежние настройки вернулись."""


def apply(card: str, v4: list[str], v6: list[str], secure: bool = False, told: Callable[[], None] = lambda: None) -> str:
    """Ставит серверы и возвращает способ, которым их теперь спрашивает Windows.

    Сначала сама спрашивает сервер и, если он молчит, ничего не трогает. secure: по возможности шифровать вопросы.
    told: сервер ответил, начинаю менять. Если сайты перестали открываться, возвращает прежние серверы.
    """
    found = reach(v4)
    order = [way for way in ((SECURE, PLAIN) if secure else (PLAIN, SECURE)) if found[way]]
    if not order:
        raise Silent("сервер не ответил")
    told()
    before = manual(card)
    try:
        for way in order:
            servers = sorted(v4, key=lambda address: address not in found[way])  # первым тот, кто отвечает
            links = {address: (template(address), doh.ENABLE | doh.FALLBACK) for address in (*servers, *v6) if template(address)}
            _set(card, 4, servers, links if way == SECURE else None)
            # чужой IPv6-сервер от роутера отвечал бы вперемешку с нашим, поэтому меняем оба
            if v6 and has_ipv6(card):
                _set(card, 6, v6, links if way == SECURE else None)
            if works():
                return way
        raise Broken("сайты не открылись")
    except OSError:
        restore(card, before)
        raise


def restore(card: str, before: dict) -> None:
    links = before.get("doh")
    _set(card, 4, before.get("v4", []), links)
    if before.get("v6") or _stored(card, 6, "NameServer"):
        _set(card, 6, before.get("v6", []), links)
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
