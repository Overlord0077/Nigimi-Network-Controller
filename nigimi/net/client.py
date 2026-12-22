"""Сторона окна: запускает сетевого помощника и передаёт ему, что должно быть включено."""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from multiprocessing.connection import Listener

from ..core import log, paths
from ..core.i18n import tr
from .engine import KEY_NAME, pack, unpack

LOG = log.get("client")
IDLE = 25.0  # через сколько секунд без дела помощник закрывается


class EngineError(RuntimeError):
    pass


class EngineClient:
    """Помощник живёт, пока есть ограничения или кто-то смотрит на скорость."""

    def __init__(self, on_event: Callable[[dict], None] | None = None) -> None:
        self._on_event = on_event or (lambda message: None)
        self._lock = threading.RLock()
        self._conn = None
        self._proc: subprocess.Popen | None = None
        self._waiting: dict[int, dict] = {}
        self._next = 1
        self._rules: list[dict] = []
        self._watch = False
        self._idle: threading.Timer | None = None
        self._closing = False

    @property
    def alive(self) -> bool:
        return self._conn is not None and self._proc is not None and self._proc.poll() is None

    @property
    def pid(self) -> int:
        return self._proc.pid if self._proc else 0

    def _spawn(self) -> None:
        key = secrets.token_bytes(32)
        family = "AF_PIPE" if sys.platform == "win32" else "AF_UNIX"
        listener = Listener(family=family, authkey=key)
        try:
            env = dict(os.environ, **{KEY_NAME: key.hex()})
            flags = 0x08000000 if sys.platform == "win32" else 0  # без окна консоли
            self._proc = subprocess.Popen(paths.command("--engine", listener.address), env=env, creationflags=flags,
                                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL, cwd=str(paths.app_dir()))
            box: dict = {}

            def accept() -> None:
                try:
                    box["conn"] = listener.accept()
                except Exception as exc:  # noqa: BLE001
                    box["error"] = exc

            thread = threading.Thread(target=accept, name="accept", daemon=True)
            thread.start()
            until = time.monotonic() + 25
            while thread.is_alive() and time.monotonic() < until and self._proc.poll() is None:
                thread.join(0.05)
            if "conn" not in box:
                self._proc.kill()
                LOG.error("Помощник не запустился: %s, код %s", box.get("error"), self._proc.poll())
                raise EngineError(tr("err_engine_start"))
            self._conn = box["conn"]
        finally:
            listener.close()
        threading.Thread(target=self._read, args=(self._conn, self._proc), name="engine-read", daemon=True).start()

    def _read(self, conn, proc) -> None:
        try:
            while True:
                message = unpack(conn.recv_bytes())
                if "ev" in message:
                    self._on_event(message)
                    continue
                slot = self._waiting.pop(message.get("id"), None)
                if slot:
                    slot["reply"] = message
                    slot["done"].set()
        except (EOFError, OSError, ValueError, TypeError):
            pass
        with self._lock:
            mine = conn is self._conn
            if mine:
                self._conn = None
            waiting, self._waiting = (self._waiting, {}) if mine else ({}, self._waiting)
        for slot in waiting.values():
            slot["done"].set()
        if mine and not self._closing and (self._rules or self._watch):
            LOG.warning("Помощник закрылся сам, код %s", proc.poll())
            self._on_event({"ev": "lost"})

    def _ask(self, op: str, timeout: float = 20.0, **args) -> dict:
        with self._lock:
            if self._closing:
                raise EngineError(tr("err_closing"))
            if not self.alive:
                self._spawn()
            number, self._next = self._next, self._next + 1
            slot = {"done": threading.Event(), "reply": None}
            self._waiting[number] = slot
            self._conn.send_bytes(pack({"id": number, "op": op, **args}))
        if not slot["done"].wait(timeout) or slot["reply"] is None:
            self._waiting.pop(number, None)
            raise EngineError(tr("err_engine_silent"))
        if not slot["reply"]["ok"]:
            raise EngineError(slot["reply"].get("error") or tr("err_engine"))
        return slot["reply"]["data"]

    # --- то, чем пользуется программа ------------------------------------------------------

    def hello(self) -> dict:
        return self._ask("hello")

    def apply(self, rules: list[dict]) -> dict:
        """Включает ровно эти ограничения, все остальные снимает."""
        with self._lock:
            self._rules = [dict(rule) for rule in rules]
            idle = not rules and not self.alive
        if idle:
            return {"muted": [], "limited": [], "driver": False, "errors": {}}
        result = self._ask("apply", rules=rules)
        self._schedule_idle()
        return result

    def watch(self, on: bool) -> bool:
        with self._lock:
            self._watch = on
            idle = not on and not self.alive
        if idle:
            return False
        result = self._ask("watch", on=on)["on"]
        self._schedule_idle()
        return result

    def restore(self) -> dict:
        """После сбоя помощника поднимает его заново с теми же правилами."""
        result = self._ask("apply", rules=self._rules)
        if self._watch:
            self._ask("watch", on=True)
        return result

    def _schedule_idle(self) -> None:
        if self._idle:
            self._idle.cancel()
            self._idle = None
        if not self._rules and not self._watch:
            self._idle = threading.Timer(IDLE, self._stop_idle)
            self._idle.daemon = True
            self._idle.start()

    def _stop_idle(self) -> None:
        with self._lock:
            if self._rules or self._watch or not self.alive:
                return
            self._quit()

    def _quit(self) -> None:
        conn, proc = self._conn, self._proc
        self._conn = None
        if conn:
            try:
                conn.send_bytes(pack({"op": "quit"}))
            except (OSError, ValueError):
                pass
        if proc:
            try:
                proc.wait(6)
            except subprocess.TimeoutExpired:
                proc.kill()
        if conn:
            conn.close()

    def close(self) -> None:
        with self._lock:
            self._closing = True
            if self._idle:
                self._idle.cancel()
            self._rules, self._watch = [], False
            self._quit()
