from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from ...core import log
from ...core.i18n import explain, tr
from ...system import profiles
from ..models import DictListModel
from .base import Jobs

LOG = log.get("profiles")
LEVELS = {"level": ("lv_normal", "lv_high", "lv_very", "lv_ultra"), "shadow": ("lv_off", "lv_normal", "lv_high", "lv_very"),
          "low": ("lv_low", "lv_medium", "lv_high", "lv_very"), "two": ("lv_low", "lv_high"),
          "corners": ("lv_off", "lv_low", "lv_medium", "lv_high"),
          "soft": ("lv_sharp", "lv_soft", "lv_soft", "lv_soft")}
# строки, которые называются не так, как первая настройка в их группе
WORDS = {"Shadow_SoftShadows": "soft", "SSAO": "shadow", "Tessellation": "shadow", "MotionBlurStrength": "share"}


def word(kind: str, text: str) -> str:
    """Значение из файла словами из меню игры."""
    number = profiles.value(text)
    if text.strip().lower() in ("true", "false") or kind == "switch":
        return tr("lv_on" if number else "lv_off")
    if kind == "times":
        return f"{round(number)}x" if number else tr("lv_off")
    if kind == "share":
        return f"{round(100 * max(0.0, number))}%"
    if kind == "cap":
        return str(round(number)) if number else tr("lv_nolimit")
    names = LEVELS[kind]
    return tr(names[min(len(names) - 1, max(0, round(number)))])


class Profiles(QObject):
    """Профили игр: какие настройки съедают кадры и кнопка, которая их облегчает."""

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
        self._states: dict[str, list[profiles.State]] = {}
        self._picked: dict[str, set[str]] = {}
        self._cards = DictListModel({"key": "", "name": "", "found": False, "running": False, "heavy": 0,
                                     "ours": False}, "key", self)
        self._rows = DictListModel({"key": "", "icon_": "", "gain": 0, "title": "", "text": "", "now": "", "goal": "",
                                    "heavy": False, "picked": False}, "key", self)

    def _hardware(self) -> tuple[float, int]:
        return self._stats.gpuTotal, self._stats.hertz

    @Slot()
    def refresh(self) -> None:
        iron = self._hardware()

        def look() -> list[dict]:
            out = []
            for profile in profiles.PROFILES:
                playing = profiles.running(profile)
                places = profiles.files(profile)
                out.append({"key": profile.key, "name": profile.name, "found": bool(places), "running": playing,
                            # пока игра открыта, её настройки не читаем
                            "states": profiles.look(profile, places, *iron) if places and not playing else [],
                            "ours": any(e["kind"] == "profile" and e.get("game") == profile.key
                                        for e in self._journal.entries(only_active=True))})
            return out

        self._jobs.run(look, self._took, lambda e: self.toast.emit("warn", explain(e)))

    def _took(self, found: list[dict]) -> None:
        for card in found:
            states = self._states[card["key"]] = card.pop("states")
            card["heavy"] = sum(s.heavy and s.row.pick for s in states)
            self._picked[card["key"]] = {s.row.key for s in states if s.heavy and s.row.pick}
        self._cards.reset(found)
        if not self._key:
            best = max(found, key=lambda c: (c["found"], c["heavy"]))
            self._key = best["key"]
        self._loaded = True
        self._show()

    def _show(self) -> None:
        picked = self._picked.get(self._key, set())
        self._rows.reset([self._row(state, state.row.key in picked) for state in self._states.get(self._key, [])])
        self.changed.emit()

    def _row(self, state: profiles.State, picked: bool) -> dict:
        row, kind = state.row, WORDS.get(state.name, state.row.words)
        own = f"pf_{row.key}_{self._key}_text"
        text = tr(own) if tr(own) != own else tr(f"pf_{row.key}_text")
        goal = "CMAA2" if row.key == "msaa" and self._key == "cs2" else word(kind, state.goal)
        return {"key": row.key, "icon_": row.icon, "gain": row.gain, "title": tr(f"pf_{row.key}"), "text": text,
                "now": word(kind, state.now), "goal": goal, "heavy": state.heavy, "picked": picked and state.heavy}

    @Slot(str)
    def select(self, key: str) -> None:
        if key in profiles.BY_KEY and key != self._key:
            self._key = key
            self._show()

    @Slot(str)
    def toggle(self, key: str) -> None:
        row = self._rows.find(key)
        if row and row["heavy"]:
            self._picked[self._key] = self._picked.get(self._key, set()) ^ {key}
            self._rows.update(key, picked=not row["picked"])
            self.changed.emit()

    @Slot()
    def apply(self) -> None:
        profile, picked = profiles.BY_KEY[self._key], set(self._picked.get(self._key, set()))
        if self._busy or not picked:
            return
        iron = self._hardware()
        self._work(lambda: profiles.apply(profile, profiles.files(profile), picked, self._journal, *iron),
                   lambda n: tr("pf_done", name=profile.name, n=n))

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
            closed = isinstance(error, profiles.GameRunning)
            self.toast.emit("warn" if closed else "bad", tr("pf_close_game", name=str(error)) if closed else explain(error))
            self.refresh()

        self._jobs.run(job, finish, fail)

    def relabel(self) -> None:
        self._show()

    def _card(self) -> dict:
        return self._cards.find(self._key) or {}

    cards = Property(QObject, lambda self: self._cards, constant=True)
    rows = Property(QObject, lambda self: self._rows, constant=True)
    current = Property(str, lambda self: self._key, notify=changed)
    card = Property("QVariantMap", _card, notify=changed)
    loaded = Property(bool, lambda self: self._loaded, notify=changed)
    busy = Property(bool, lambda self: self._busy, notify=changed)
    pickedCount = Property(int, lambda self: sum(row["picked"] for row in self._rows.rows()), notify=changed)
