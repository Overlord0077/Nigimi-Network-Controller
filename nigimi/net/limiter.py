"""Лимит скорости по программам.

Драйвер отдаёт сюда только пакеты программ с лимитом. Остальной трафик, в том числе
игра, через Nigimi не проходит и задержки не получает. Драйвер загружен ровно столько,
сколько действует хотя бы один лимит.
"""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes as w
from dataclasses import dataclass, field

from ..core import log
from ..system import winapi
from . import divert, shaper, tables

LOG = log.get("limiter")
PRIORITY = 121
BUFFER = 1 << 20
RESYNC = 1.5  # как часто сверяться с таблицей соединений, секунд
SETTLE = 0.01  # не чаще пересобираем фильтр: новые порты приходят пачками
ASK = 0.05  # не чаще спрашиваем Windows об одном и том же соединении
YOUNG = 0.5  # столько секунд верим событию о соединении, даже если в таблице Windows его ещё нет


@dataclass
class App:
    """Программа с лимитом."""

    path: str
    down: shaper.Lane | None = None
    up: shaper.Lane | None = None
    ports: dict[str, set[int]] = field(default_factory=lambda: {"tcp": set(), "udp": set()})


class PidPaths:
    """Помнит, какому exe принадлежит процесс, чтобы не спрашивать Windows каждый раз."""

    def __init__(self, ttl: float = 20.0) -> None:
        self._ttl = ttl
        self._known: dict[int, tuple[str, float]] = {}

    def full(self, pid: int) -> str:
        now = time.monotonic()
        hit = self._known.get(pid)
        if hit and hit[1] > now:
            return hit[0]
        path = winapi.process_path(pid)
        if not path and hit:
            path = hit[0]  # процесс уже закрылся, а его последние байты ещё считаем
        self._known[pid] = (path, now + (self._ttl if path else 2.0))
        if len(self._known) > 4000:
            self._known = {p: v for p, v in self._known.items() if v[1] > now}
        return path

    def get(self, pid: int) -> str:
        return self.full(pid).lower()


class Limiter:
    def __init__(self, on_fail=None) -> None:
        self._on_fail = on_fail or (lambda text: None)
        self._lock = threading.Lock()
        self._wake = threading.Condition(self._lock)
        self._dirty = threading.Event()
        self._apps: dict[str, App] = {}
        self._owner: dict[tuple[str, int], App] = {}
        self._seen: dict[tuple[str, int], float] = {}
        self._scales: dict[bytes, int | None] = {}  # соединение -> сдвиг окна TCP, None: узнать не вышло
        self._asked: dict[bytes, float] = {}
        self._handles: list[divert.Handle] = []
        self._current = ""
        self._watch: divert.Handle | None = None
        self._sender: divert.Handle | None = None
        self._receivers: list[threading.Thread] = []
        self._threads: list[threading.Thread] = []
        self._running = False
        self._paths = PidPaths()
        self.rebuilds = 0

    @property
    def active(self) -> bool:
        return self._running

    # --- управление ------------------------------------------------------------------

    def apply(self, rules: dict[str, tuple[int, int]]) -> None:
        """rules: путь к exe в нижнем регистре -> (загрузка, отдача) в байтах за секунду, 0 = без лимита."""
        rules = {p: r for p, r in rules.items() if r[0] or r[1]}
        if not rules:
            self.stop()
            return
        released = []
        with self._lock:
            for path in list(self._apps):
                if path not in rules:
                    app = self._apps.pop(path)
                    for lane in (app.down, app.up):
                        released += lane.flush() if lane else []
            for path, (down, up) in rules.items():
                app = self._apps.setdefault(path, App(path))
                for side, rate in (("down", down), ("up", up)):
                    lane = getattr(app, side)
                    if rate and lane:
                        lane.set_rate(rate)
                    elif rate:
                        setattr(app, side, shaper.Lane(rate))
                    elif lane:
                        released += lane.flush()
                        setattr(app, side, None)
        if not self._running:
            self._start()
        self._send(released)
        self._resync()
        self._learn()  # до первого же пакета: иначе сервер успеет прислать мегабайты вперёд
        self._rebuild()

    def _start(self) -> None:
        # канал событий открываем первым: он же проверяет, что драйвер вообще запускается
        self._watch = divert.Handle("event == BIND or event == CONNECT or event == ACCEPT", divert.LAYER_SOCKET, 0,
                                    divert.FLAG_SNIFF | divert.FLAG_RECV_ONLY)
        try:
            self._sender = divert.Handle("false", divert.LAYER_NETWORK, PRIORITY, divert.FLAG_SEND_ONLY)
        except Exception:
            self._watch.close()
            self._watch = None
            raise
        self._running = True
        self._current = ""
        for name, job in (("ports", self._watch_ports), ("keeper", self._keep), ("sender", self._deliver)):
            thread = threading.Thread(target=self._guard, args=(job,), name=f"limit-{name}", daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self) -> None:
        if not self._running:
            return
        with self._wake:
            self._running = False
            waiting = []
            for app in self._apps.values():
                for lane in (app.down, app.up):
                    waiting += lane.flush() if lane else []
            self._apps.clear()
            self._owner.clear()
            self._scales.clear()
            self._asked.clear()
            self._wake.notify_all()
        self._dirty.set()
        self._send(waiting)
        handles, self._handles = self._handles, []
        if self._watch:
            self._watch.shutdown(divert.SHUTDOWN_BOTH)
        for handle in handles:
            handle.shutdown(divert.SHUTDOWN_RECV)  # остаток очереди драйвера уйдёт без задержки
        me = threading.current_thread()
        for thread in self._threads + self._receivers:
            if thread is not me:
                thread.join(3)
        self._threads.clear()
        self._receivers.clear()
        for handle in (*handles, self._watch, self._sender):
            if handle:
                handle.close()
        self._watch = self._sender = None
        self._current = ""
        divert.unload_driver()

    def _guard(self, job, *args) -> None:
        """Если поток упал, лимит снимается целиком: лучше без лимита, чем программа без сети."""
        try:
            job(*args)
        except Exception as exc:  # noqa: BLE001
            if self._running:
                LOG.exception("Лимитер остановлен")
                self._on_fail(str(exc))
                threading.Thread(target=self.stop, name="limit-stop", daemon=True).start()

    def counters(self) -> dict[str, dict[str, int]]:
        with self._lock:
            return {
                app.path: {
                    "down": app.down.passed if app.down else 0, "up": app.up.passed if app.up else 0,
                    "dropped": sum(lane.dropped for lane in (app.down, app.up) if lane),
                    "ports": len(app.ports["tcp"]) + len(app.ports["udp"]),
                }
                for app in self._apps.values()
            }

    # --- порты -------------------------------------------------------------------------

    def _watch_ports(self) -> None:
        """Сразу узнаёт о новых соединениях программ с лимитом."""
        handle, lib = self._watch, divert.dll()
        addr = divert.ADDRESS()
        while self._running:
            size, got = w.UINT(divert.ADDRESS_SIZE), w.UINT()
            if not lib.WinDivertRecvEx(handle.raw, None, 0, ctypes.byref(got), 0, ctypes.byref(addr),
                                       ctypes.byref(size), None):
                if self._running and ctypes.get_last_error() != divert.ERROR_NO_DATA:
                    raise winapi.WinError("Канал событий закрылся", ctypes.get_last_error())
                return
            info = addr.data.Socket
            proto = {6: "tcp", 17: "udp"}.get(info.Protocol)
            port = info.LocalPort
            if not proto or not port:
                continue
            app = self._apps.get(self._paths.get(info.ProcessId))
            if app is None:
                continue
            with self._lock:
                self._seen[(proto, port)] = time.monotonic()
                if port in app.ports[proto]:
                    continue
                app.ports[proto].add(port)
                self._owner[(proto, port)] = app
            self._dirty.set()

    def _resync(self) -> None:
        """Сверяет порты с таблицами Windows: добавляет пропущенные, убирает закрытые."""
        since = time.monotonic() - YOUNG
        tcp, udp = tables.ports_by_pid()
        fresh: dict[str, dict[str, set[int]]] = {}
        for proto, table in (("tcp", tcp), ("udp", udp)):
            for pid, ports in table.items():
                path = self._paths.get(pid)
                if path in self._apps:
                    fresh.setdefault(path, {"tcp": set(), "udp": set()})[proto] |= ports - {0}
        with self._lock:
            changed = False
            # соединение могло открыться, пока читали таблицу: такое не выбрасываем
            self._seen = {key: at for key, at in self._seen.items() if at > since}
            for path, app in self._apps.items():
                ports = fresh.get(path, {"tcp": set(), "udp": set()})
                for proto, known in app.ports.items():
                    ports[proto] |= {port for port in known if (proto, port) in self._seen}
                if ports != app.ports:
                    app.ports = ports
                    changed = True
            if changed:
                self._owner = {(proto, port): app for app in self._apps.values()
                               for proto, ports in app.ports.items() for port in ports}
            ours = {port for proto, port in self._owner if proto == "tcp"}
            for known in (self._scales, self._asked):
                for key in [key for key in known if int.from_bytes(key[-4:-2], "big") not in ours]:
                    del known[key]
        if changed:
            self._dirty.set()

    def _learn(self) -> None:
        """Узнаёт у Windows, как читать окно TCP у соединений, которые качают с лимитом."""
        with self._lock:
            ports = {port for app in self._apps.values() if app.down for port in app.ports["tcp"]}
            known = set(self._scales)
        if not ports:
            return
        found = tables.window_scales(ports, known)
        with self._lock:
            self._scales.update(found)
            for key in found:
                self._asked.pop(key, None)

    def _keep(self) -> None:
        """Следит, чтобы фильтр драйвера соответствовал портам."""
        synced = built = time.monotonic()
        while self._running:
            if self._dirty.wait(RESYNC):
                # новое соединение ловим сразу: пока фильтра нет, оно качает без лимита
                time.sleep(max(0.0, built + SETTLE - time.monotonic()))
                self._dirty.clear()
            if not self._running:
                return
            if self._asked:
                self._learn()
            self._rebuild()
            built = time.monotonic()
            if built - synced >= RESYNC:
                self._resync()
                synced = time.monotonic()

    def _filters(self) -> list[str]:
        items: list[shaper.Span] = []
        for app in self._apps.values():
            for proto, ports in app.ports.items():
                if app.down:
                    items += shaper.spans("in", proto, ports)
                if app.up or (app.down and proto == "tcp"):  # в наших ответах уменьшаем окно
                    items += shaper.spans("out", proto, ports)
        return [shaper.filter_text(part) for part in shaper.chunks(items)]

    def _rebuild(self) -> None:
        with self._lock:
            texts = self._filters() if self._running else []
        key = "\n".join(texts)
        if key == self._current or not self._running:
            return
        fresh = []
        try:
            for text in texts:
                handle = divert.Handle(text, divert.LAYER_NETWORK, PRIORITY)
                handle.tune(8192, 2000, 16 << 20)
                fresh.append(handle)
        except Exception:
            for handle in fresh:
                handle.close()
            raise
        # новые каналы уже ловят пакеты, старые дочитывают остаток и закрываются сами
        old, self._handles, self._current = self._handles, fresh, key
        self.rebuilds += 1
        self._receivers = [t for t in self._receivers if t.is_alive()]
        for handle in fresh:
            thread = threading.Thread(target=self._guard, args=(self._receive, handle), name="limit-recv", daemon=True)
            thread.start()
            self._receivers.append(thread)
        for handle in old:
            handle.shutdown(divert.SHUTDOWN_RECV)

    # --- пакеты ------------------------------------------------------------------------

    def _receive(self, handle: divert.Handle) -> None:
        lib = divert.dll()
        data = bytearray(BUFFER)
        addrs = bytearray(divert.ADDRESS_SIZE * divert.BATCH)
        data_ptr = (ctypes.c_char * len(data)).from_buffer(data)
        addr_ptr = (ctypes.c_char * len(addrs)).from_buffer(addrs)
        step = divert.ADDRESS_SIZE
        try:
            while True:
                got, size = w.UINT(), w.UINT(len(addrs))
                if not lib.WinDivertRecvEx(handle.raw, data_ptr, len(data), ctypes.byref(got), 0, addr_ptr,
                                           ctypes.byref(size), None):
                    code = ctypes.get_last_error()
                    if code == divert.ERROR_NO_DATA or not self._running or handle not in self._handles:
                        return
                    raise winapi.WinError("Приём пакетов прервался", code)
                self._sort(data, got.value, addrs, size.value // step)
        finally:
            if handle not in self._handles:
                handle.close()

    def _sort(self, data: bytearray, total: int, addrs: bytearray, count: int) -> None:
        """Раскладывает пачку: что отпустить сразу, что придержать, что выбросить."""
        step = divert.ADDRESS_SIZE
        now = time.perf_counter()
        ready: list[tuple[bytes, bytes]] = []
        waiting = False
        at = 0
        with self._wake:
            for i in range(count):
                size = shaper.packet_length(data, at, total)
                if not size:
                    size = total - at
                    if size <= 0:
                        break
                addr = bytes(addrs[i * step:(i + 1) * step])
                outbound = bool(addr[divert.FLAGS_OFFSET] & divert.OUTBOUND_BIT)
                about = shaper.about(data, at, outbound)
                app = self._owner.get(about[0]) if about else None
                lane = (app.up if outbound else app.down) if app else None
                item = (bytes(data[at:at + size]), addr)
                at += size
                if app and app.down and outbound and about[0][0] == "tcp":
                    item = self._calm(item, app.down, now, about[1], about[3])
                if lane is None:
                    ready.append(item)
                    continue
                verdict = lane.offer(now, size, item, about[1], about[2], self._scales.get(about[1]) is not None)
                if verdict == shaper.SEND:
                    ready.append(item)
                elif verdict == shaper.WAIT:
                    waiting = True
            if waiting:
                self._wake.notify_all()
        self._send(ready)

    def _calm(self, item: tuple[bytes, bytes], lane: shaper.Lane, now: float, key: bytes, head: int) -> tuple[bytes, bytes]:
        """Говорит серверу, что места у нас немного. Тогда он шлёт ровно, а не мегабайтами вперёд."""
        packet, addr = item
        scale = self._scales.get(key)
        if scale is None:
            if key not in self._scales and self._asked.get(key, 0.0) <= now:
                self._asked[key] = now + ASK
                self._dirty.set()
            return item
        smaller = shaper.narrow(packet, head, scale, lane.window())
        if smaller is None:
            return item
        flags = addr[divert.FLAGS_OFFSET] & ~divert.TCP_SUM_BIT  # сумму пересчитает драйвер
        return smaller, addr[:divert.FLAGS_OFFSET] + bytes([flags]) + addr[divert.FLAGS_OFFSET + 1:]

    def _deliver(self) -> None:
        """Отправляет придержанные пакеты, когда подходит их время."""
        while True:
            with self._wake:
                if not self._running:
                    return
                now = time.perf_counter()
                ready, nearest = [], None
                for app in self._apps.values():
                    for lane in (app.down, app.up):
                        if lane is None:
                            continue
                        ready += lane.due(now)
                        at = lane.next_time()
                        if at is not None and (nearest is None or at < nearest):
                            nearest = at
                if not ready:
                    self._wake.wait(None if nearest is None else max(0.001, nearest - now))
                    continue
            self._send(ready)

    def _send(self, items: list[tuple[bytes, bytes]]) -> None:
        if not items:
            return
        lib, handle = divert.dll(), self._sender
        if handle is None:
            return
        for start in range(0, len(items), divert.BATCH):
            part = items[start:start + divert.BATCH]
            data = b"".join(p for p, _ in part)
            addrs = b"".join(a for _, a in part)
            sent = w.UINT()
            if lib.WinDivertSendEx(handle.raw, data, len(data), ctypes.byref(sent), 0, addrs, len(addrs), None):
                continue
            for packet, addr in part:  # один плохой пакет не должен топить остальные
                lib.WinDivertSendEx(handle.raw, packet, len(packet), ctypes.byref(sent), 0, addr, len(addr), None)
