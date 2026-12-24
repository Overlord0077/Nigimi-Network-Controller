"""Прошлые оценки: последняя целиком, от остальных только числа. Так видно, что дал апгрейд."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict
from datetime import date

from ..core import log, paths
from ..net.adapter import Adapter
from ..system.hardware import Stick
from .facts import Card, Drive, Facts, Screen
from .score import Report
from .tables import Board

LOG = log.get("pc")
KEEP = 30


def dump(facts: Facts) -> dict:
    row = asdict(facts)
    for card in row["cards"]:
        card["made"] = card["made"].isoformat() if card["made"] else ""
    return row


def load(row: dict) -> Facts:
    """Обратно из файла. Чего-то не хватает: ошибка, и тогда проще оценить заново."""
    cards = tuple(Card(**{**card, "made": date.fromisoformat(card["made"]) if card["made"] else None}) for card in row["cards"])
    board = Board(**{**row["board"], "made": tuple(row["board"]["made"]), "channels": tuple(row["board"]["channels"])})
    return Facts(**{**row, "cards": cards, "board": board, "sticks": tuple(Stick(**one) for one in row["sticks"]),
                    "drives": tuple(Drive(**{**one, "letters": tuple(one["letters"])}) for one in row["drives"]),
                    "screens": tuple(Screen(**one) for one in row["screens"]),
                    "net": Adapter(**row["net"]) if row["net"] else None})


class Store:
    """Файл pc.json в папке настроек. Наружу он не уходит."""

    def __init__(self) -> None:
        self._path = paths.user_dir() / "pc.json"
        self.when = 0.0
        self.facts: Facts | None = None
        self.bench: dict = {}
        self.extra: dict = {}  # буквы дисков с играми и самая высокая температура
        self.past: list[dict] = []  # свежие впереди, первая и есть последняя
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            self.past = [row for row in data["past"] if {"when", "overall", "scores"} <= row.keys()]
            self.facts, self.bench, self.extra, self.when = load(data["facts"]), data["bench"], data["extra"], data["when"]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            LOG.warning("Прошлая оценка не прочиталась, начинаю заново")

    def add(self, facts: Facts, bench: dict, extra: dict, report: Report) -> None:
        self.facts, self.bench, self.extra, self.when = facts, bench, extra, time.time()
        self.past.insert(0, {"when": self.when, "overall": report.overall,
                             "scores": {key: part.score for key, part in report.parts.items()}})
        del self.past[KEEP:]
        text = json.dumps({"when": self.when, "facts": dump(facts), "bench": bench, "extra": extra, "past": self.past},
                          ensure_ascii=False)
        temp = self._path.with_suffix(".tmp")
        try:
            temp.write_text(text, encoding="utf-8")
            os.replace(temp, self._path)
        except OSError:
            LOG.exception("Оценка не сохранилась")
