"""Сетевой помощник: отдельный процесс, который держит глушилку и лимиты.

Если окно программы упадёт или его закроют через диспетчер задач, канал связи порвётся,
и помощник снимет все ограничения. Если упадёт сам помощник, Windows сотрёт правила
глушилки, а драйвер лимита перестанет перехватывать пакеты.
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import Counter, defaultdict, deque

from .. import __version__
from ..core import log
from ..system import winapi

LOG = log.get("engine")
KEY_NAME = "NIGIMI_ENGINE_KEY"


def pack(message: dict) -> bytes:
    return json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def unpack(raw: bytes) -> dict:
    return json.loads(raw.decode("utf-8"))


class Engine:
    def __init__(self, conn) -> None:
        from .etw import NetTrace
        from .limiter import Limiter, PidPaths

        self._conn = conn
        self._send_lock = threading.Lock()
        self._work = threading.Lock()
        self._muter = None
        self._limiter = Limiter(self._limiter_failed)
        self._paths = PidPaths()
        self._trace = NetTrace(self._paths.full)
        self._recent: deque[tuple[float, dict, dict]] = deque(maxlen=2)
        self._watching = False
        self._alive = True
        self._muted: dict[str, str] = {}

    # --- связь ---------------------------------------------------------------------------

    def _post(self, message: dict) -> None:
        try:
            with self._send_lock:
                self._conn.send_bytes(pack(message))
        except (OSError, EOFError, ValueError):
            self._alive = False

    def _limiter_failed(self, text: str) -> None:
        self._post({"ev": "limiter-failed", "error": text})

    def run(self) -> None:
        ticker = threading.Thread(target=self._tick, name="ticker", daemon=True)
        ticker.start()
        try:
            while self._alive:
                message = unpack(self._conn.recv_bytes())
                if message.get("op") == "quit":
                    break
                self._handle(message)
        except (EOFError, OSError):
            LOG.info("Окно закрылось, снимаю все ограничения")
        finally:
            self._alive = False
            self.close()

    def _handle(self, message: dict) -> None:
        reply = {"id": message.get("id"), "ok": True}
        try:
            action = {"hello": self._hello, "apply": self._apply, "watch": self._watch}[message["op"]]
            reply["data"] = action(message)
        except Exception as exc:  # noqa: BLE001
            LOG.exception("Команда %s не выполнена", message.get("op"))
            reply["ok"] = False
            reply["error"] = str(exc)
        self._post(reply)

    # --- команды ---------------------------------------------------------------------------

    def _hello(self, _message: dict) -> dict:
        return {"version": __version__, "admin": winapi.is_admin(), "pid": os.getpid()}

    def _apply(self, message: dict) -> dict:
        """Приводит сеть к нужному виду. rules: [{path, mute, down, up}], скорость в байтах за секунду."""
        with self._work:
            errors: dict[str, str] = {}
            mute, limit = {}, {}
            for rule in message.get("rules", []):
                path = rule["path"]
                if rule.get("mute"):
                    mute[path.lower()] = path
                elif rule.get("down") or rule.get("up"):
                    limit[path.lower()] = (int(rule.get("down") or 0), int(rule.get("up") or 0))
            self._apply_mute(mute, errors)
            try:
                self._limiter.apply(limit)
            except Exception as exc:  # noqa: BLE001
                LOG.exception("Лимит не включился")
                for path in limit:
                    errors[path] = str(exc)
                self._limiter.stop()
            return {
                "muted": sorted(self._muted), "limited": sorted(self._limiter.counters()) if self._limiter.active else [],
                "driver": self._limiter.active, "errors": errors,
            }

    def _apply_mute(self, wanted: dict[str, str], errors: dict[str, str]) -> None:
        from . import tables
        from .wfp import Muter

        if wanted and self._muter is None:
            self._muter = Muter()
        for key in [k for k in self._muted if k not in wanted]:
            self._muter.remove(self._muted.pop(key))
        fresh = set()
        for key, path in wanted.items():
            if key in self._muted:
                continue
            try:
                self._muter.add(path)
                self._muted[key] = path
                fresh.add(key)
            except OSError as exc:
                errors[key] = str(exc)
        if fresh:
            pids = {pid for pid in winapi.processes() if self._paths.get(pid) in fresh}
            tables.drop_connections(pids)
        if not self._muted and self._muter:
            self._muter.close()
            self._muter = None

    def _watch(self, message: dict) -> dict:
        self._watching = bool(message.get("on"))
        if self._watching:
            self._trace.start()
        else:
            self._trace.stop()
            self._recent.clear()
        return {"on": self._trace.running}

    # --- скорость -----------------------------------------------------------------------------

    def _tick(self) -> None:
        last = time.monotonic()
        while self._alive:
            time.sleep(0.88)
            if self._watching:
                self._trace.flush()
            time.sleep(0.12)
            now = time.monotonic()
            span, last = now - last, now
            if not self._watching:
                continue
            try:
                self._post({"ev": "rates", "apps": self._rates(span), "events": self._trace.seen})
            except Exception:  # noqa: BLE001
                LOG.exception("Скорость не посчиталась")

    def _rates(self, span: float) -> list[dict]:
        from . import tables

        # Windows отдаёт события пачками то густо, то пусто, поэтому считаем среднее за две секунды
        self._recent.append((span, *self._trace.take()))
        span = sum(part[0] for part in self._recent)
        up = sum((Counter(part[1]) for part in self._recent), Counter())
        down = sum((Counter(part[2]) for part in self._recent), Counter())
        tcp, udp = tables.ports_by_pid()
        names = winapi.processes()
        apps: dict[str, dict] = defaultdict(lambda: {"down": 0, "up": 0, "links": 0, "pids": 0, "name": ""})
        for pid in set(up) | set(down) | set(tcp) | set(udp):
            path = self._paths.full(pid)
            key = path.lower() or f"pid:{names.get(pid, ('?', 0))[0]}"
            app = apps[key]
            app["path"] = path
            app["name"] = path.rsplit("\\", 1)[-1] if path else names.get(pid, ("System", 0))[0]
            app["down"] += down.get(pid, 0)
            app["up"] += up.get(pid, 0)
            app["links"] += len(tcp.get(pid, ()))
            app["pids"] += 1
        for app in apps.values():
            app["down"] = int(app["down"] / span)
            app["up"] = int(app["up"] / span)
        return list(apps.values())

    def close(self) -> None:
        with self._work:
            for job in (self._limiter.stop, self._trace.stop, self._muter.close if self._muter else None):
                try:
                    if job:
                        job()
                except Exception:  # noqa: BLE001
                    LOG.exception("Не всё закрылось чисто")
            self._muter = None
            self._muted.clear()


def main(address: str) -> int:
    from multiprocessing.connection import Client

    key = bytes.fromhex(os.environ.pop(KEY_NAME, ""))
    if not key:
        return 2
    log.setup("engine")
    LOG.info("Помощник запущен, версия %s", __version__)
    conn = Client(address, authkey=key)
    Engine(conn).run()
    return 0
