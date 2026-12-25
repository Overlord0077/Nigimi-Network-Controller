from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from ...core import log
from ...core.i18n import explain, tr
from ...pc import chart
from ...system import profiles
from ..models import DictListModel
from .base import Jobs

LOG = log.get("profiles")
GB = 1024 ** 3
LEVELS = {"level": ("lv_normal", "lv_high", "lv_very", "lv_ultra"), "shadow": ("lv_off", "lv_normal", "lv_high", "lv_very"),
          "low": ("lv_low", "lv_medium", "lv_high", "lv_very"), "two": ("lv_low", "lv_high"),
          "corners": ("lv_off", "lv_low", "lv_medium", "lv_high"),
          "soft": ("lv_sharp", "lv_soft", "lv_soft", "lv_soft")}
# строки, которые называются не так, как первая настройка в их группе
WORDS = {"Shadow_SoftShadows": "soft", "MotionBlurStrength": "share", "AnisotropicFiltering": "times"}
# второстепенные строки: рядом с названием группы пишем, о чём именно речь, иначе «Тени: выкл» обманет
PARTS = {"Shadow_SoftShadows": "soft", "Shadow_LongShadows": "long", "UltraShadows_Enabled": "sharp",
         "Shadow_ParticleShadows": "smoke", "Shadow_Distance": "distance", "DoF": "back", "MotionBlurStrength": "motion",
         "Lighting_FogVolumes": "fog", "MaxLodScale": "extra", "AnisotropicFiltering": "angle", "SSAO": "corners",
         "PedVarietyMultiplier": "people", "VehicleVarietyMultiplier": "cars", "TXAA_Enabled": "txaa"}


def word(kind: str, text: str) -> str:
    """Значение из файла словами из меню игры."""
    number = profiles.value(text)
    if text.strip().lower() in ("true", "false") or kind == "switch":
        return tr("lv_on" if number else "lv_off")
    if number < 0:
        return tr("lv_below")
    if kind == "times":
        return f"{round(number)}x" if number else tr("lv_off")
    if kind == "share":
        return f"{round(100 * number)}%"
    if kind == "cap":
        return str(round(number)) if number else tr("lv_nolimit")
    names = LEVELS[kind]
    return tr(names[min(len(names) - 1, max(0, round(number)))])


class Profiles(QObject):
    """Профили игр: готовые уровни графики, какие настройки съедают кадры и кнопка, которая всё это ставит."""

    changed = Signal()
    toast = Signal(str, str)

    def __init__(self, jobs: Jobs, journal, stats, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._journal = journal
        self._stats = stats
        self._key = ""
        self._busy = False
        self._loaded = False
        self._level = profiles.AUTO
        self._open: dict[str, tuple[str, ...]] = {}  # какие программы каждой игры открыты
        self._reach: dict[str, int] = {}
        self._states: dict[str, dict[str, list[profiles.State]]] = {}  # игра -> уровень -> строки
        self._picked: dict[str, set[str]] = {}
        self._cards = DictListModel({"key": "", "name": "", "found": False, "running": False, "heavy": 0,
                                     "ours": False, "level": "", "who": ""}, "key", self)
        self._rows = DictListModel({"key": "", "icon_": "", "gain": 0, "needs": "", "title": "", "text": "", "now": "",
                                    "goal": "", "change": False, "lighter": False, "picked": False}, "key", self)

    def iron(self) -> profiles.Iron:
        stats = self._stats
        return profiles.Iron(stats.gpuTotal, stats.hertz, chart.gpu(stats.gpuName, int(stats.gpuTotal * GB))[0] if stats.gpuName else 0,
                             chart.cpu(stats.cpuName), stats.ramTotal)

    @Slot()
    def refresh(self) -> None:
        iron = self.iron()

        def look() -> list[dict]:
            out = []
            for profile in profiles.PROFILES:
                who = profiles.holders(profile)
                places = profiles.files(profile)
                ready = bool(places) and not who  # пока игра открыта, её настройки не читаем
                mine = profiles.sized(profile, places, iron) if ready else iron
                out.append({"key": profile.key, "name": profile.name, "found": bool(places), "running": bool(who), "who": ", ".join(who),
                            "states": {level: profiles.look(profile, places, mine, level)
                                       for level in (profiles.AUTO, *profile.levels)} if ready else {},
                            "level": profiles.level_now(profile, places, mine) if ready else "",
                            "reach": profiles.reach(mine),
                            "ours": any(e["kind"] == "profile" and e.get("game") == profile.key
                                        for e in self._journal.entries(only_active=True))})
            return out

        self._jobs.run(look, self._took, lambda e: self.toast.emit("warn", explain(e)))

    def _took(self, found: list[dict]) -> None:
        for card in found:
            key = card["key"]
            states = self._states[key] = card.pop("states")
            card["heavy"] = sum(s.heavy and s.row.pick for s in states.get(profiles.AUTO, []))
            self._open[key] = tuple(filter(None, card["who"].split(", ")))
            reach = card.pop("reach")
            if profiles.BY_KEY[key].levels:
                self._reach = reach
            self._pick(key)
        self._cards.reset(found)
        if not self._key:
            best = max(found, key=lambda c: (c["found"], c["heavy"]))
            self._key = best["key"]
        self._loaded = True
        self._show()

    @Slot()
    def watch(self) -> None:
        """Игру закрыли или открыли, пока страница на экране: показываем это сразу, а не после нового захода."""
        if self._busy or not self._loaded:
            return

        def took(now: dict) -> None:
            if now != self._open:
                self._open = now
                self.refresh()

        self._jobs.run(lambda: {profile.key: profiles.holders(profile) for profile in profiles.PROFILES}, took,
                       lambda e: LOG.warning("не вижу запущенных программ: %s", e))

    def _now(self) -> list[profiles.State]:
        """Строки выбранной игры на выбранном уровне."""
        states = self._states.get(self._key, {})
        return states.get(self._level) or states.get(profiles.AUTO, [])

    def _pick(self, key: str) -> None:
        states = self._states.get(key, {})
        self._picked[key] = {s.row.key for s in states.get(self._level) or states.get(profiles.AUTO, []) if s.change and s.row.pick}

    def _show(self) -> None:
        picked = self._picked.get(self._key, set())
        self._rows.reset([self._row(state, state.row.key in picked) for state in self._now()])
        self.changed.emit()

    def _row(self, state: profiles.State, picked: bool) -> dict:
        row, kind = state.row, WORDS.get(state.name, state.row.words)
        own = f"pf_{row.key}_{self._key}_text"
        text = tr(own) if tr(own) != own else tr(f"pf_{row.key}_text")
        goal = "CMAA2" if row.key == "msaa" and self._key == "cs2" else word(kind, state.goal)
        title = tr(f"pf_{row.key}")
        if state.change and state.name in PARTS and state.name != row.settings[0].name:
            title = tr("pf_part", name=title, part=tr(f"pf_part_{PARTS[state.name]}"))
        return {"key": row.key, "icon_": row.icon, "gain": row.gain, "needs": row.needs, "title": title, "text": text, "now": word(kind, state.now),
                "goal": goal, "change": state.change, "lighter": state.heavy, "picked": picked and state.change}

    @Slot(str)
    def setLevel(self, level: str) -> None:
        if level != self._level and level in (profiles.AUTO, *profiles.GTA.levels):
            self._level = level
            for key in self._states:
                self._pick(key)
            self._show()

    @Slot(str)
    def select(self, key: str) -> None:
        if key in profiles.BY_KEY and key != self._key:
            self._key = key
            self._show()

    @Slot(str)
    def toggle(self, key: str) -> None:
        row = self._rows.find(key)
        if row and row["change"]:
            self._picked[self._key] = self._picked.get(self._key, set()) ^ {key}
            self._rows.update(key, picked=not row["picked"])
            self.changed.emit()

    @Slot()
    def apply(self) -> None:
        profile, picked = profiles.BY_KEY[self._key], set(self._picked.get(self._key, set()))
        if self._busy or not picked:
            return
        iron, level = self.iron(), self._level if profile.levels else profiles.AUTO
        self._work(lambda: profiles.apply(profile, profiles.files(profile), picked, self._journal, iron, level),
                   lambda n: tr("pf_set" if profile.levels else "pf_done", name=profile.name, n=n))

    @Slot()
    def undo(self) -> None:
        name = profiles.BY_KEY[self._key].name

        def work() -> None:
            for entry in self._journal.entries(only_active=True):
                if entry["kind"] == "profile" and entry.get("game") == self._key:
                    profiles.undo(entry)
                    self._journal.close(entry["id"])

        self._work(work, lambda _r: tr("pf_undone", name=name))

    def _work(self, job, text) -> None:
        self._busy = True
        self.changed.emit()

        def finish(result) -> None:
            self._busy = False
            self.toast.emit("ok", text(result))
            self.refresh()

        def fail(error: Exception) -> None:
            self._busy = False
            opened = isinstance(error, profiles.GameRunning)
            self.toast.emit("warn" if opened else "bad",
                            tr("pf_close_game", name=str(error), who=", ".join(error.who)) if opened else explain(error))
            self.refresh()

        self._jobs.run(job, finish, fail)

    def relabel(self) -> None:
        self._show()

    def _card(self) -> dict:
        return self._cards.find(self._key) or {}

    def _levels(self) -> list[dict]:
        profile = profiles.BY_KEY.get(self._key)
        if profile is None or not profile.levels:
            return []
        return [{"key": level, "text": tr(f"pf_level_{level}")} for level in (profiles.AUTO, *reversed(profile.levels))]

    def _level_text(self) -> str:
        if not self._reach:
            return ""
        names = {part: tr(f"pf_level_{profiles.GTA.levels[self._reach[part]]}") for part in ("card", "cpu", "ram")}
        return tr(f"pf_level_{self._level}_text", **names) if self._level == profiles.AUTO else tr(f"pf_level_{self._level}_text")

    def _hint(self) -> str:
        """Совет выбрать сверхнизкий уровень тому, чьё железо не дотягивает и до низкого."""
        return tr("pf_level_try") if self._level == profiles.AUTO and self._reach.get("least", 1) < profiles.LOW else ""

    levels = Property("QVariantList", _levels, notify=changed)
    level = Property(str, lambda self: self._level, notify=changed)
    levelText = Property(str, _level_text, notify=changed)
    levelHint = Property(str, _hint, notify=changed)
    cards = Property(QObject, lambda self: self._cards, constant=True)
    rows = Property(QObject, lambda self: self._rows, constant=True)
    current = Property(str, lambda self: self._key, notify=changed)
    card = Property("QVariantMap", _card, notify=changed)
    loaded = Property(bool, lambda self: self._loaded, notify=changed)
    busy = Property(bool, lambda self: self._busy, notify=changed)
    pickedCount = Property(int, lambda self: sum(row["picked"] for row in self._rows.rows()), notify=changed)
