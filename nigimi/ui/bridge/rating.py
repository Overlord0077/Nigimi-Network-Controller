from __future__ import annotations

import threading
import time
from datetime import date

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter

from ...core import log
from ...core.i18n import explain, tr
from ...pc import bench, facts, score, store
from ..models import DictListModel
from .base import Jobs
from .system import human

LOG = log.get("rating")
ICONS = {"gpu": "gpu", "cpu": "cpu", "ram": "memory-stick", "disk": "hard-drive", "screen": "monitor", "board": "layers",
         "cool": "wind", "system": "app-window", "net": "router"}
UNITS = {"gb": "u_gb", "mb": "u_mb", "hz": "u_hz", "ms": "u_ms"}
WORDS = ("yes", "no", "cable", "wifi")
LOOK = 0.12  # доля полосы, которую занимает осмотр, остальное замеры
LEVELS = ((90, "top"), (75, "great"), (55, "good"), (40, "fair"), (20, "weak"), (0, "poor"))


def level(value: int) -> str:
    return next(name for least, name in LEVELS if value >= least)


class Rating(QObject):
    """Полная оценка компьютера: осмотр, замеры, баллы и советы."""

    changed = Signal()
    toast = Signal(str, str)

    def __init__(self, jobs: Jobs, game, stats, lag, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._game, self._stats, self._lag = game, stats, lag
        self._store = store.Store()
        self._report: score.Report | None = None
        self._state, self._progress, self._stage = "idle", 0.0, ""
        self._found: list[dict] = []  # что уже узнали, пока идёт осмотр
        self._picked = "gpu"
        self._stop = threading.Event()
        self._parts = DictListModel({"key": "", "icon_": "", "title": "", "name": "", "score": -1, "weight": 0, "change": 0,
                                     "word": ""}, "key", self)
        if self._store.facts:
            self._judge()

    # --- оценка ----------------------------------------------------------------------------------------

    @Slot()
    def run(self) -> None:
        if self._state == "running":
            return
        if self._game.current:  # игра мешает замерам, а замеры игре
            self.toast.emit("warn", tr("pc_close_game"))
            return
        self._stop = stop = threading.Event()
        self._state, self._progress, self._stage, self._found = "running", 0.0, "cpu", []
        self.changed.emit()
        extra = {"games": [game.folder[0].upper() for game in self._game.library if game.folder[1:2] == ":"],
                 "hottest": self._hottest()}
        order = list(ICONS)

        def step(part: str) -> None:
            self._jobs.ui(lambda: self._step(LOOK * order.index(part) / len(order), part))

        def measure(share: float) -> None:
            stage = "one" if share < 0.1 else ("all" if share < 0.55 else ("memory" if share < 0.65 else "drives"))
            self._jobs.ui(lambda: self._step(LOOK + (1 - LOOK) * share, stage))

        def work() -> tuple:
            found = facts.collect(step)
            self._jobs.ui(lambda: self._look(found))
            if stop.is_set():
                raise bench.Stopped
            return found, bench.run(found, measure, stop.is_set)

        def done(answer: tuple) -> None:
            self._store.add(*answer, extra, score.judge(*answer, **extra))
            self._judge()

        def fail(error: Exception) -> None:
            self._state = "done" if self._report else "idle"
            if not isinstance(error, bench.Stopped):
                self.toast.emit("bad", explain(error))
            self.changed.emit()

        self._jobs.run(work, done, fail)

    def _hottest(self) -> float:
        """До скольких градусов грелась видеокарта в прошлых играх, если «Почему лагает» это видел."""
        seen = [event.seen.get("temp", 0) for game in self._lag.history.rows[:20] for event in game.events]
        return float(max([*seen, self._stats.gpuTemp], default=0))

    def _step(self, share: float, stage: str) -> None:
        self._progress, self._stage = max(self._progress, share), stage
        self.changed.emit()

    def _look(self, found: facts.Facts) -> None:
        """Имена частей показываем сразу, баллы придут после замеров."""
        parts = score.judge(found, {}).parts
        self._found = [{"icon": ICONS[key], "title": tr(f"pc_{key}"), "name": self._name(part)}
                       for key, part in parts.items() if self._name(part)]
        self.changed.emit()

    @Slot()
    def cancel(self) -> None:
        self._stop.set()

    def stop(self) -> None:
        self._stop.set()

    def _judge(self) -> None:
        self._report = score.judge(self._store.facts, self._store.bench, **self._store.extra)
        self._state = "done"
        self._show()

    # --- слова --------------------------------------------------------------------------------------------

    @staticmethod
    def _name(part: score.Part) -> str:
        name = part.name.removeprefix("NVIDIA ").removeprefix("AMD ").removeprefix("Intel(R) ").replace("(TM)", "").replace("(R)", "")
        if part.key == "ram" and part.lines:
            return f"{part.lines[0][2]} {tr('u_gb')} {name}".strip()
        return name

    @staticmethod
    def _value(unit: str, value) -> str:
        if unit in WORDS:
            return tr(f"pc_is_{unit}")
        if unit in ("date", "month"):
            made = date.fromisoformat(value)
            return made.strftime("%d.%m.%Y" if unit == "date" else "%m.%Y")
        if unit == "drive":
            kind, size, letters = value.split("|")
            return " · ".join(filter(None, (tr(f"pc_kind_{kind}") if kind else "", human(int(size)), " ".join(f"{one}:" for one in letters))))
        if unit == "speeds":
            straight, apart = value.split("|")
            return tr("pc_in_speeds", a=straight, b=apart.replace(".", tr("decimal_point")))
        if unit in UNITS:
            return f"{value} {tr(UNITS[unit])}"
        text = f"{value}".replace(".", tr("decimal_point")) if isinstance(value, float) else value
        return tr(f"pc_in_{unit}", n=text) if unit else str(value)

    def _show(self) -> None:
        if not self._report:
            return
        before = self._store.past[1]["scores"] if len(self._store.past) > 1 else {}
        rows = []
        for key, part in self._report.parts.items():
            old, now = before.get(key), part.score
            rows.append({"key": key, "icon_": ICONS[key], "title": tr(f"pc_{key}"), "name": self._name(part),
                         "score": -1 if now is None else now, "weight": score.WEIGHTS[key],
                         "change": now - old if now is not None and old is not None else 0,
                         "word": tr(f"pc_level_{level(now)}") if now is not None else tr("pc_unseen")})
        self._parts.reset(rows)
        self.changed.emit()

    def relabel(self) -> None:
        self._show()

    @Slot(str)
    def pick(self, key: str) -> None:
        if key in ICONS and key != self._picked:
            self._picked = key
            self.changed.emit()

    def _detail(self) -> dict:
        """Всё про выбранную часть."""
        if not self._report:
            return {}
        part = self._report.parts[self._picked]
        lines = [{"label": tr(f"pc_line_{label}") if unit != "drive" else label, "value": self._value(unit, value)}
                 for label, unit, value in part.lines]
        notes = [{"text": tr(f"pc_note_{part.key}_{note.key}", **self._facts(note.facts)), "tone": note.level, "free": note.free}
                 for note in part.notes]
        return {"key": part.key, "icon": ICONS[part.key], "title": tr(f"pc_{part.key}"), "name": self._name(part),
                "score": -1 if part.score is None else part.score, "weight": score.WEIGHTS[part.key], "lines": lines,
                "notes": notes or ([{"text": tr(f"pc_blind_{part.key}"), "tone": "tip", "free": False}] if part.score is None else []),
                "share": list(part.share or ()),
                "shareText": tr(f"pc_share_{part.key}", n=part.share[0], m=part.share[2]) if part.share else "",
                "about": tr(f"pc_about_{part.key}")}

    @staticmethod
    def _facts(given: dict) -> dict:
        return {**given, "free": human(given["free"])} if "free" in given else given

    def _advices(self) -> list[dict]:
        if not self._report:
            return []
        return [{"icon": ICONS[one.part], "title": tr(f"pc_do_{one.key}", what=one.what, n=one.size),
                 "text": tr(f"pc_do_{one.key}_text"), "gain": one.gain, "part": one.part} for one in self._report.advice]

    def _free(self) -> list[dict]:
        """То, что исправляется без покупок, из всех частей сразу."""
        if not self._report:
            return []
        return [{"icon": ICONS[part.key], "text": tr(f"pc_note_{part.key}_{note.key}", **self._facts(note.facts)), "part": part.key}
                for part in self._report.parts.values() for note in part.notes if note.free]

    def _abilities(self) -> list[dict]:
        if not self._report:
            return []
        return [{"key": key, "title": tr(f"pc_can_{key}"), "text": tr(f"pc_can_{key}_text"), "level": how, "word": tr(f"pc_can_is_{how}"),
                 "lack": tr("pc_can_lack", what=tr(f"pc_lack_{lack}")) if lack else ""} for key, how, lack in self._report.can]

    def _summary(self) -> str:
        if not self._report:
            return ""
        return tr(f"pc_sum_{level(self._report.overall)}")

    def _weakest(self) -> str:
        """Что тянет оценку вниз и подходят ли друг другу процессор и видеокарта."""
        if not self._report or not self._report.weak:
            return ""
        part = self._report.parts[self._report.weak]
        text = tr("pc_weak", what=tr(f"pc_{part.key}"), n=part.score)
        if self._report.balance:
            text += ". " + tr(f"pc_balance_{self._report.balance}")
        return text

    def _scores(self) -> dict:
        """Баллы для рисунка. -1: не узнали."""
        parts = self._report.parts.values() if self._report else ()
        return {part.key: -1 if part.score is None else part.score for part in parts}

    def _change(self) -> int:
        past = self._store.past
        return past[0]["overall"] - past[1]["overall"] if len(past) > 1 else 0

    def _when(self) -> str:
        return tr("pc_when", when=time.strftime("%d.%m.%Y %H:%M", time.localtime(self._store.when))) if self._store.when else ""

    # --- поделиться ---------------------------------------------------------------------------------------------

    @Slot()
    def copyText(self) -> None:
        """Отчёт текстом: без имени пользователя, имени компьютера и серийных номеров."""
        report = self._report
        if not report:
            return
        rows = [tr("pc_copy_head", n=report.overall, rank=tr(f"pc_rank_{score.rank(report.overall)}"))]
        for key, part in report.parts.items():
            rows.append(f"{tr(f'pc_{key}')}: {'?' if part.score is None else part.score} · {self._name(part)}".removesuffix(" · "))
        QGuiApplication.clipboard().setText("\n".join(rows))
        self.toast.emit("ok", tr("copied"))

    @Slot(QImage, QColor)
    def copyPicture(self, picture: QImage, back: QColor) -> None:
        """Снимок страницы прозрачный, поэтому кладём его на фон темы."""
        if picture.isNull():
            return
        edge = 40
        sheet = QImage(picture.width() + 2 * edge, picture.height() + 2 * edge, QImage.Format.Format_RGB32)
        sheet.fill(back)
        painter = QPainter(sheet)
        painter.drawImage(edge, edge, picture)
        painter.end()
        QGuiApplication.clipboard().setImage(sheet)
        self.toast.emit("ok", tr("pc_picture_copied"))

    def _of(self, name: str, empty):
        return getattr(self._report, name) if self._report else empty

    state = Property(str, lambda self: self._state, notify=changed)
    progress = Property(float, lambda self: self._progress, notify=changed)
    stage = Property(str, lambda self: self._stage, notify=changed)
    stageText = Property(str, lambda self: tr(f"pc_stage_{self._stage}") if self._stage else "", notify=changed)
    found = Property("QVariantList", lambda self: self._found, notify=changed)
    parts = Property(QObject, lambda self: self._parts, constant=True)
    picked = Property(str, lambda self: self._picked, notify=changed)
    detail = Property("QVariantMap", _detail, notify=changed)
    overall = Property(int, lambda self: self._of("overall", 0), notify=changed)
    tower = Property(int, lambda self: self._of("tower", 0), notify=changed)
    rank = Property(str, lambda self: score.rank(self._report.overall) if self._report else "", notify=changed)
    summary = Property(str, _summary, notify=changed)
    weakest = Property(str, _weakest, notify=changed)
    change = Property(int, _change, notify=changed)
    when = Property(str, _when, notify=changed)
    advice = Property("QVariantList", _advices, notify=changed)
    free = Property("QVariantList", _free, notify=changed)
    can = Property("QVariantList", _abilities, notify=changed)
    scores = Property("QVariantMap", _scores, notify=changed)
    sticks = Property(int, lambda self: len(self._store.facts.sticks) if self._store.facts else 2, notify=changed)
    laptop = Property(bool, lambda self: bool(self._store.facts and self._store.facts.board.laptop), notify=changed)
