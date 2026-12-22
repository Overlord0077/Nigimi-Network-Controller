"""Игровой режим: включает набор временных настроек и потом возвращает всё как было.

Каждый шаг проверяет сам себя. Если шаг не получился, это видно в списке, а остальные
продолжают работать. Перед изменением шаг записывает в журнал, что было. Если во время игры
человек сам поменял ту же настройку, его выбор остаётся и после неё. Саму игру программа
не трогает: античиты этого не любят.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from ..core import log
from ..core.i18n import explain, tr
from . import memory, power, procs, registry, services

LOG = log.get("gamemode")
# оптимизация доставки, фоновая передача и сам центр обновления: их останавливаем до конца игры
UPDATE_SERVICES = ("DoSvc", "BITS", "wuauserv")
# а интернет закрываем ещё и тем, кто умеет их разбудить
FENCED_SERVICES = (*UPDATE_SERVICES, "UsoSvc", "InstallService", "WaaSMedicSvc")
GAME_BAR = r"Software\Microsoft\GameBar"
WAIT, OK, SKIP, FAIL = "wait", "ok", "skip", "fail"


class GameMode:
    """Шаги идут по порядку, откат в обратном. Все вызовы из рабочего потока, не из окна."""

    STEPS = ("power", "windows", "eco", "memory", "updates", "net")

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
        self._lean: dict[int, tuple[str, int]] = {}
        self._fence = None
        self._keeper: services.Keeper | None = None
        self.active = False
        self.since = 0.0

    # --- включение ------------------------------------------------------------------------

    def start(self) -> None:
        with self._lock:
            if self.active:
                return
            self.recover()
            # в прошлый раз вернулось не всё: исходное состояние лежит в той записи, его не затираем
            stuck = self._journal.active("session", "game")
            self._before = {**(stuck["before"] if stuck else {}), "calmed": [], "lean": []}
            self._entry = self._journal.open("session", "game", self._before)
            self.active, self.since = True, time.time()
            for step in self.STEPS:
                self._run(step)

    def _remember(self, **state: Any) -> None:
        """Записывает исходное состояние до изменения. Записанное раньше не затирает."""
        self._before = {**state, **self._before}
        self._journal.amend(self._entry, before=self._before)

    def _run(self, step: str) -> None:
        if not self._config[f"game_{step}"]:
            self._on_step(step, SKIP, tr("step_off"))
            return
        self._on_step(step, WAIT, "")
        try:
            state, detail = getattr(self, f"_on_{step}")()
        except Exception as exc:  # noqa: BLE001
            LOG.exception("Шаг %s не получился", step)
            state, detail = FAIL, explain(exc)
        self._on_step(step, state, detail)

    def _on_power(self) -> tuple[str, str]:
        self._remember(power=power.snapshot())
        chosen = power.boost()
        self._before.pop("boosted", None)
        self._remember(boosted=power.snapshot())
        if chosen == power.OVERLAY_BEST:
            return OK, tr("step_power_overlay")
        return OK, power.name(chosen)

    def _on_windows(self) -> tuple[str, str]:
        self._remember(game_bar=registry.read("HKCU", GAME_BAR, "AutoGameModeEnabled"))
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

    def _on_memory(self) -> tuple[str, str]:
        self.lean_new()
        if not self._lean:
            return SKIP, tr("step_eco_none")
        return OK, tr("step_memory_ok", n=len({exe for exe, _ in self._lean.values()}))

    def lean_new(self) -> int:
        """Фоновым программам Windows урезает память первыми, а у игры не забирает до последнего."""
        with self._lock:
            if not self.active or not self._config["game_memory"]:
                return 0
            done = 0
            for row in self.background():
                for pid in row["pids"] if row["eco"] else ():
                    before = 0 if pid in self._lean else memory.importance(pid)
                    if before > memory.VERY_LOW and memory.set_importance(pid, memory.VERY_LOW):
                        self._lean[pid] = (row["exe"], before)
                        memory.let_go(pid)
                        done += 1
            if done:
                self._before["lean"] = [[pid, exe, before] for pid, (exe, before) in self._lean.items()]
                self._journal.amend(self._entry, before=self._before)
            return done

    def keep(self) -> None:
        """Раз в несколько секунд во время игры: успокаивает фоновые программы, запущенные уже после старта."""
        self.calm_new()
        self.lean_new()

    @property
    def woken(self) -> int:
        """Сколько раз Windows пыталась запустить обновления посреди игры."""
        return self._keeper.woken if self._keeper else 0

    def _close_road(self) -> bool:
        """Загрузкам Windows интернет закрывает её же фильтр. Упадёт программа, исчезнет и он."""
        from ..net import wfp

        self._fence = wfp.Muter()
        try:
            self._fence.add_downloads()
            for name in FENCED_SERVICES:
                self._fence.add_service(name)
            return True
        except OSError as exc:
            LOG.warning("Службы обновления остались с интернетом: %s", exc)
            self._open_road()
            return False

    def _open_road(self) -> None:
        if self._keeper is not None:
            LOG.info("Обновления просыпались во время игры: %s", self._keeper.woken)
            self._keeper.close()
            self._keeper = None
        if self._fence is not None:
            self._fence.close()
            self._fence = None

    def _on_updates(self) -> tuple[str, str]:
        fenced = self._close_road()
        names = [name for name in UPDATE_SERVICES if services.running(name)]
        left = self._before.pop("services", [])
        self._remember(services=[name for name in UPDATE_SERVICES if name in names or name in left])
        stopped, stuck = [], []
        for name in names:
            try:
                (stopped if services.stop(name) else stuck).append(name)
            except OSError as exc:
                LOG.warning("Служба %s: %s", name, exc)
                stuck.append(name)
        self._keeper = services.Keeper(UPDATE_SERVICES)
        if fenced and not stuck:
            return OK, tr("step_updates_fenced")
        if not names:
            return SKIP, tr("step_updates_none")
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
            problems = self._revert(self._before, self._calmed, self._lean)
            self._calmed, self._lean = {}, {}
            if not problems:
                self._journal.close(self._entry)
            for step in self.STEPS:
                self._on_step(step, "", "")
            return problems

    def _revert(self, before: dict, calmed: dict[int, tuple[str, int]], lean: dict[int, tuple[str, int]]) -> list[str]:
        problems = []

        def attempt(title: str, job: Callable[[], Any]) -> None:
            try:
                job()
            except Exception as exc:  # noqa: BLE001
                LOG.exception("Не вернулось: %s", title)
                problems.append(f"{title}: {explain(exc)}")

        def windows() -> None:
            now = registry.read("HKCU", GAME_BAR, "AutoGameModeEnabled")
            if now and now[0] == 1:
                registry.restore("HKCU", GAME_BAR, "AutoGameModeEnabled", before["game_bar"])

        def plan() -> None:
            if "boosted" not in before or power.snapshot() == before["boosted"]:
                power.restore(before["power"])

        attempt(tr("step_updates"), self._open_road)
        attempt(tr("step_net"), lambda: self._net_rules(None))
        for name in before.get("services", []):
            attempt(name, lambda name=name: services.start(name))
        alive = procs.by_exe()
        for pid, (exe, was) in calmed.items():
            if pid in alive.get(exe, []):
                procs.wake(pid, was)
        for pid, (exe, was) in lean.items():
            if pid in alive.get(exe, []):
                memory.set_importance(pid, was)
        if "game_bar" in before:
            attempt(tr("step_windows"), windows)
        if before.get("power"):
            attempt(tr("step_power"), plan)
        return problems

    def original_power(self) -> dict:
        """План питания, который стоял до игры. Вне игры это просто нынешний."""
        with self._lock:
            return (self.active and self._before.get("power")) or power.snapshot()

    def keep_power(self) -> None:
        """Человек сам выбрал план во время игры: после неё возвращать нечего."""
        with self._lock:
            if self.active and self._before.get("power"):
                self._before["power"] = None
                self._journal.amend(self._entry, before=self._before)

    def recover(self) -> bool:
        """После сбоя: если остался незакрытый игровой режим, возвращает настройки."""
        with self._lock:
            entry = self._journal.active("session", "game")
            if not entry or self.active:
                return False
            before = entry["before"] or {}
            calmed, lean = ({int(pid): (exe, was) for pid, exe, was in before.get(name, [])} for name in ("calmed", "lean"))
            if not self._revert(before, calmed, lean):
                self._journal.close(entry["id"])
            return True
