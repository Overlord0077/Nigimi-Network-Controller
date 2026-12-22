"""Игровой режим: включает набор временных настроек и потом возвращает всё как было.

Каждый шаг проверяет сам себя. Если шаг не получился, это видно в списке, а остальные
продолжают работать. Саму игру программа не трогает: античиты этого не любят.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from ..core import log
from ..core.i18n import tr
from . import power, procs, registry, services

LOG = log.get("gamemode")
UPDATE_SERVICES = ("DoSvc", "BITS", "wuauserv")
GAME_BAR = r"Software\Microsoft\GameBar"
WAIT, OK, SKIP, FAIL = "wait", "ok", "skip", "fail"


class GameMode:
    """Шаги идут по порядку, откат в обратном. Все вызовы из рабочего потока, не из окна."""

    STEPS = ("power", "windows", "eco", "updates", "net")

    def __init__(self, config, journal, net_rules: Callable[[list[dict] | None], dict],
                 on_step: Callable[[str, str, str], None]) -> None:
        self._config = config
        self._journal = journal
        self._net_rules = net_rules
        self._on_step = on_step
        self._lock = threading.RLock()
        self._entry = ""
        self._before: dict[str, Any] = {}
        self._calmed: dict[int, tuple[str, int]] = {}
        self.active = False
        self.since = 0.0

    # --- включение ------------------------------------------------------------------------

    def start(self) -> None:
        with self._lock:
            if self.active:
                return
            self._before = {
                "power": power.snapshot(),
                "services": [name for name in UPDATE_SERVICES if services.running(name)],
                "game_bar": registry.read("HKCU", GAME_BAR, "AutoGameModeEnabled"),
                "calmed": [],
            }
            self._entry = self._journal.open("session", "game", self._before)
            self.active, self.since = True, time.time()
            for step in self.STEPS:
                self._run(step)

    def _run(self, step: str) -> None:
        if not self._config[f"game_{step}"]:
            self._on_step(step, SKIP, tr("step_off"))
            return
        self._on_step(step, WAIT, "")
        try:
            state, detail = getattr(self, f"_on_{step}")()
        except Exception as exc:  # noqa: BLE001
            LOG.exception("Шаг %s не получился", step)
            state, detail = FAIL, str(exc)
        self._on_step(step, state, detail)

    def _on_power(self) -> tuple[str, str]:
        chosen = power.boost()
        if chosen == power.OVERLAY_BEST:
            return OK, tr("step_power_overlay")
        return OK, power.name(chosen)

    def _on_windows(self) -> tuple[str, str]:
        registry.write("HKCU", GAME_BAR, "AutoGameModeEnabled", 1, registry.DWORD)
        return OK, tr("step_windows_ok")

    def background(self) -> list[dict]:
        """Фоновые программы, которые сейчас запущены, и что с ними делать."""
        own = self._config["background"]
        out = []
        for exe, pids in procs.by_exe().items():
            known = procs.KNOWN.get(exe)
            if exe in procs.UNTOUCHABLE or (known is None and exe not in own):
                continue
            title, net = known or (exe, procs.FREE)
            choice = own.get(exe, {})
            out.append({"exe": exe, "name": choice.get("name", title), "pids": pids,
                        "eco": choice.get("eco", True), "net": choice.get("net", net)})
        return sorted(out, key=lambda row: row["name"].lower())

    def _on_eco(self) -> tuple[str, str]:
        done = self.calm_new()
        if not done and not self._calmed:
            return SKIP, tr("step_eco_none")
        return OK, tr("step_eco_ok", n=len({exe for exe, _ in self._calmed.values()}))

    def calm_new(self) -> int:
        """Успокаивает фоновые программы, в том числе запущенные уже во время игры."""
        with self._lock:
            if not self.active or not self._config["game_eco"]:
                return 0
            done = 0
            for row in self.background():
                if not row["eco"]:
                    continue
                for pid in row["pids"]:
                    if pid in self._calmed:
                        continue
                    before = procs.calm(pid)
                    if before:
                        self._calmed[pid] = (row["exe"], before)
                        done += 1
            if done:
                self._before["calmed"] = [[pid, exe, before] for pid, (exe, before) in self._calmed.items()]
                self._journal.amend(self._entry, before=self._before)
            return done

    def _on_updates(self) -> tuple[str, str]:
        names = self._before["services"]
        if not names:
            return SKIP, tr("step_updates_none")
        stopped, stuck = [], []
        for name in names:
            try:
                (stopped if services.stop(name) else stuck).append(name)
            except OSError as exc:
                LOG.warning("Служба %s: %s", name, exc)
                stuck.append(name)
        if not stopped:
            return FAIL, tr("step_updates_fail")
        return OK, tr("step_updates_ok", n=len(stopped)) if not stuck else tr("step_updates_part", n=len(stopped), all=len(names))

    def _on_net(self) -> tuple[str, str]:
        from . import winapi

        rules = []
        for row in self.background():
            if row["net"] == procs.FREE:
                continue
            for path in {winapi.process_path(pid) for pid in row["pids"]} - {""}:
                rules.append({"path": path, "mute": row["net"] == procs.MUTE,
                              "down": 256 * 1024 if row["net"] == procs.LIMIT else 0, "up": 0})
        if not rules:
            return SKIP, tr("step_net_none")
        result = self._net_rules(rules)
        held = len(result.get("muted", [])) + len(result.get("limited", []))
        if result.get("errors") and not held:
            return FAIL, next(iter(result["errors"].values()))
        return OK, tr("step_net_ok", n=len({rule["path"].lower() for rule in rules}))

    # --- выключение -----------------------------------------------------------------------

    def stop(self) -> list[str]:
        """Возвращает всё назад. Список того, что вернуть не вышло (в норме пустой)."""
        with self._lock:
            if not self.active:
                return []
            self.active = False
            problems = self._revert(self._before, self._calmed)
            self._calmed = {}
            if not problems:
                self._journal.close(self._entry)
            for step in self.STEPS:
                self._on_step(step, "", "")
            return problems

    def _revert(self, before: dict, calmed: dict[int, tuple[str, int]]) -> list[str]:
        problems = []

        def attempt(title: str, job: Callable[[], Any]) -> None:
            try:
                job()
            except Exception as exc:  # noqa: BLE001
                LOG.exception("Не вернулось: %s", title)
                problems.append(f"{title}: {exc}")

        attempt(tr("step_net"), lambda: self._net_rules(None))
        for name in before.get("services", []):
            attempt(name, lambda name=name: services.start(name))
        alive = procs.by_exe()
        for pid, (exe, was) in calmed.items():
            if pid in alive.get(exe, []):
                procs.wake(pid, was)
        attempt(tr("step_windows"),
                lambda: registry.restore("HKCU", GAME_BAR, "AutoGameModeEnabled", before.get("game_bar")))
        attempt(tr("step_power"), lambda: power.restore(before.get("power") or {}))
        return problems

    def recover(self) -> bool:
        """После сбоя: если остался незакрытый игровой режим, возвращает настройки."""
        entry = self._journal.active("session", "game")
        if not entry or self.active:
            return False
        before = entry["before"] or {}
        calmed = {int(pid): (exe, was) for pid, exe, was in before.get("calmed", [])}
        if not self._revert(before, calmed):
            self._journal.close(entry["id"])
        return True
