from __future__ import annotations

import threading
import time

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ...core import log
from ...core.i18n import explain, tr
from ...net import adapter, peers, ping, route
from ..models import DictListModel
from .base import Jobs

LOG = log.get("link")
FIRST, AGAIN = 20_000, 120_000  # когда искать сервер игры: сразу после запуска и потом время от времени
SELDOM = 300_000  # сервера всё нет, значит игра без сети: каждый раз ждём вдвое дольше, но не дольше этого


class Link(QObject):
    """Связь: пинг до сервера игры и проверка, на каком участке теряются пакеты."""

    changed = Signal()
    toast = Signal(str, str)

    def __init__(self, jobs: Jobs, stats, game, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._stats = stats
        self._game = game
        self._pid = 0
        self._wait = FIRST
        self._server = ""
        self._ttl = 0
        self._stop = threading.Event()
        self._state = {"state": "idle", "progress": 0.0, "text": ""}
        self._result: dict = {}
        self._adapter: adapter.Adapter | None = None
        self._hops = DictListModel({"key": 0, "who": "", "address": "", "ping": -1.0, "loss": 0.0, "bad": False,
                                    "silent": False}, "key", self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._find)
        game.changed.connect(self.on_game)

    # --- сервер игры ------------------------------------------------------------------------------

    def on_game(self) -> None:
        now = self._game.current
        pid = now[0] if now else 0
        if pid == self._pid:
            return
        self._pid = pid
        self._aim("", 0)
        self._timer.stop()
        self._wait = FIRST
        if pid:
            self._timer.start(FIRST)

    def _aim(self, server: str, ttl: int) -> None:
        self._server, self._ttl = server, ttl
        self._stats.pings.aim(server, ttl)
        self.changed.emit()

    def _find(self) -> None:
        """Раз в пару минут смотрит, с каким адресом игра говорит сейчас: в CS2 сервер меняется каждый матч."""
        pid, known = self._pid, self._server
        if not pid:
            return

        def look() -> tuple[str, int] | None:
            server = peers.peek(3.0, self._stop.is_set).server(pid)
            if not server or server == known:
                return (known, self._ttl) if known else None
            return route.nearest(server)

        def done(found: tuple[str, int] | None) -> None:
            if pid != self._pid:
                return
            if found and found[0] != self._server:
                self._aim(*found)
            self._wait = FIRST if self._server else min(2 * self._wait, SELDOM)
            self._timer.start(AGAIN if self._server else self._wait)

        def fail(_error: Exception) -> None:
            if pid == self._pid:
                self._timer.start(AGAIN)

        self._jobs.run(look, done, fail)

    # --- проверка ------------------------------------------------------------------------------------

    @Slot()
    def check(self) -> None:
        if self._state["state"] == "running":
            return
        self._stop.clear()
        self._set(state="running", progress=0.0, text=tr("link_step_path"))
        target = self._server or self._stats.pings.target or ping.TARGETS[0]
        self._jobs.run(lambda: self._walk(target), self._done, self._failed)

    @Slot()
    def cancel(self) -> None:
        self._stop.set()

    def _set(self, **values) -> None:
        self._state = {**self._state, **values}
        self.changed.emit()

    def _walk(self, target: str) -> dict:
        shown = [0.0]

        def progress(share: float) -> None:
            if share - shown[0] >= 0.02:
                shown[0] = share
                self._jobs.ui(lambda: self._set(progress=0.15 + 0.85 * share, text=tr("link_step_loss")))

        card = adapter.current()
        hops = route.path(target, self._stop.is_set)
        line = route.measure(target, hops, progress=progress, stopped=self._stop.is_set)
        if self._stop.is_set():
            raise InterruptedError
        return {"target": target, "game": target == self._server, "hops": hops, "verdict": route.judge(hops, line),
                "line": line, "card": card, "at": time.time()}

    def _done(self, result: dict) -> None:
        self._result, self._adapter = result, result["card"]
        self._show_hops()
        self._set(state="done", progress=1.0, text="")

    def _failed(self, error: Exception) -> None:
        self._set(state="done" if self._result else "idle", progress=0.0, text="")
        if not isinstance(error, InterruptedError):
            self.toast.emit("bad", explain(error))

    def _who(self, hop: route.Hop, first: bool) -> str:
        if hop.final:
            return tr("link_server") if self._result["game"] else tr("link_internet")
        if first and ping.is_private(hop.address):
            return tr("link_router")
        return tr("link_node", n=hop.number)

    def _show_hops(self) -> None:
        hops = self._result.get("hops", [])
        losses = route.real_loss(hops, self._result.get("line", -1.0))
        alive = [hop for hop in hops if hop.address]
        self._hops.reset([{"key": hop.number, "who": self._who(hop, bool(alive) and hop is alive[0]) if hop.address
                           else tr("link_quiet"), "address": hop.address, "ping": hop.ping, "loss": loss,
                           "bad": bool(hop.address) and loss >= route.NOTABLE, "silent": not hop.address}
                          for hop, loss in zip(hops, losses)])

    def relabel(self) -> None:
        if self._result:
            self._show_hops()
        self.changed.emit()

    # --- слова ------------------------------------------------------------------------------------------

    def _verdict(self) -> dict:
        """Вывод простыми словами: что с дорогой и что делать."""
        found: route.Verdict | None = self._result.get("verdict")
        if found is None:
            return {}
        where = found.where
        if where == route.HOME and self._adapter and self._adapter.kind == adapter.WIFI:
            where = "wifi"
        elif self._adapter and self._adapter.kind == adapter.VPN and where != route.SILENT:
            where = "vpn"
        tone = {"good": "ok", "silent": "warn", "vpn": "warn"}.get(where, "bad")
        values = {"loss": round(found.loss), "ping": max(0, round(found.ping)), "spread": round(found.spread)}
        if where == route.FAR and found.lone:
            where, tone = "lone", "warn"
        return {"title": tr(f"link_{where}", **values), "text": tr(f"link_{where}_text", **values), "tone": tone}

    def _report(self) -> str:
        """Отчёт для поддержки провайдера: только цифры, без имён компьютера и человека."""
        if not self._result:
            return ""
        when = time.strftime("%d.%m.%Y %H:%M", time.localtime(self._result["at"]))
        lines = [tr("link_report_head", when=when, target=self._result["target"])]
        for hop in self._result["hops"]:
            if hop.address:
                numbers = tr("link_report_hop", loss=round(hop.loss), ping=round(hop.ping) if hop.ping >= 0 else "-")
                lines.append(f"{hop.number:>2}  {hop.address:<16} {numbers}")
            else:
                lines.append(f"{hop.number:>2}  *")
        found = self._result["verdict"]
        lines.append(tr("link_report_total", loss=round(found.loss)))
        return "\n".join(lines)

    def _card(self) -> dict:
        if self._adapter is None:
            return {}
        return {"kind": self._adapter.kind, "name": self._adapter.name, "mbit": self._adapter.mbit,
                "signal": self._adapter.signal, "title": tr(f"link_by_{self._adapter.kind}")}

    def close(self) -> None:
        self._timer.stop()
        self._stop.set()

    server = Property(str, lambda self: self._server, notify=changed)
    near = Property(bool, lambda self: self._ttl > 0, notify=changed)
    state = Property(str, lambda self: self._state["state"], notify=changed)
    progress = Property(float, lambda self: self._state["progress"], notify=changed)
    text = Property(str, lambda self: self._state["text"], notify=changed)
    verdict = Property("QVariantMap", _verdict, notify=changed)
    report = Property(str, _report, notify=changed)
    card = Property("QVariantMap", _card, notify=changed)
    forGame = Property(bool, lambda self: bool(self._result.get("game")), notify=changed)
    hops = Property(QObject, lambda self: self._hops, constant=True)
