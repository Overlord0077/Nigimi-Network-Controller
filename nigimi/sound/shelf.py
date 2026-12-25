"""Полка со звуками: что нашли, что в избранном, какие клавиши. Хранится рядом с настройками."""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from functools import cached_property
from typing import Any

from ..core import log, paths
from . import library
from .library import Found

LOG = log.get("shelf")


@dataclass
class Sound:
    path: str
    size: int
    changed: int
    length: float = 0.0  # секунд
    gain: float = 0.0  # выравнивание громкости, 0: ещё не считали
    owner: str = ""  # папка игры или программы, из которой этот звук. Пусто: свой
    picked: bool = False  # человек добавил этот файл сам
    added: int = 0  # когда появился в списке. 0: был там с самого начала

    @cached_property
    def key(self) -> str:
        return key_of(self.path)

    @cached_property
    def folder(self) -> str:
        return os.path.dirname(self.path)

    @property
    def group(self) -> str:
        """Папка, вместе с которой звук нужен или не нужен. Игра идёт целиком, со всеми её папками."""
        return key_of(self.owner or self.folder)

    @property
    def since(self) -> int:
        """С какого времени звук новый: файл мог быть старым, а в список попасть только что."""
        return max(self.changed, self.added)

    @property
    def short(self) -> bool:
        return self.length <= library.SHORT


def key_of(path: str) -> str:
    """Windows не различает большие и маленькие буквы в путях, поэтому и мы не различаем."""
    return os.path.normpath(path).lower()


class Shelf:
    """Все изменения сразу попадают на диск, запись как у настроек: целиком и с заменой."""

    def __init__(self) -> None:
        self._path = paths.user_dir() / "sounds.json"
        self._lock = threading.RLock()
        self._sounds: dict[str, Sound] = {}
        self._bad: dict[str, list[int]] = {}  # не открылись или слишком длинные: второй раз не проверяем
        self.stars: list[str] = []
        self.keys: dict[str, str] = {}
        self.hidden: list[str] = []
        self.folders: list[str] = []
        self.choice: dict[str, bool] = {}  # про какие папки человек сам сказал, нужны они или нет
        try:
            self._load(json.loads(self._path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError):
            LOG.warning("Список звуков не прочитался, соберу заново")

    def _load(self, stored: dict[str, Any]) -> None:
        for row in stored.get("sounds", []):
            one = Sound(str(row["path"]), int(row["size"]), int(row["changed"]), float(row["length"]), float(row["gain"]),
                        str(row.get("owner", "")), bool(row.get("picked", False)), int(row.get("added", 0)))
            self._sounds[one.key] = one
        self._bad = {str(key): [int(n) for n in value] for key, value in stored.get("bad", {}).items()}
        self.stars = [str(key) for key in stored.get("stars", [])]
        self.keys = {str(key): str(value) for key, value in stored.get("keys", {}).items() if value}
        self.hidden = [str(key) for key in stored.get("hidden", [])]
        self.folders = [str(path) for path in stored.get("folders", [])]
        self.choice = {str(key): bool(value) for key, value in stored.get("choice", {}).items()}

    def save(self) -> None:
        with self._lock:
            data = {"stars": self.stars, "keys": self.keys, "hidden": self.hidden, "folders": self.folders,
                    "choice": self.choice, "bad": self._bad, "sounds": [asdict(one) for one in self._sounds.values()]}
            temp = self._path.with_suffix(".tmp")
            try:
                temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                os.replace(temp, self._path)
            except OSError:
                LOG.exception("Список звуков не сохранился")

    # --- звуки ----------------------------------------------------------------------------------

    def get(self, key: str) -> Sound | None:
        return self._sounds.get(key)

    def has(self, path: str) -> bool:
        return key_of(path) in self._sounds

    def all(self) -> list[Sound]:
        with self._lock:
            return [one for key, one in self._sounds.items() if key not in self.hidden]

    def needed(self, one: Sound) -> bool:
        """Нужен ли звук человеку. Избранное, с клавишей и добавленное руками нужно всегда, остальное решает папка."""
        if one.key in self.stars or one.key in self.keys or one.picked:
            return True
        return self.choice.get(one.group, not one.owner)

    def sort_out(self, owner_of: Callable[[str], str | None]) -> None:
        """Разбирает, какие звуки чужие. owner_of: папка игры, пусто для своих, None, если сейчас не посмотреть."""
        changed = False
        for one in list(self._sounds.values()):
            owner = owner_of(one.path)
            if owner is not None and owner != one.owner:
                one.owner, changed = owner, True
        if changed:
            self.save()

    def known(self, found: Found) -> bool:
        """Этот файл мы уже открывали, и он с тех пор не менялся."""
        key, mark = key_of(found.path), [found.size, found.changed]
        one = self._sounds.get(key)
        return self._bad.get(key) == mark or (one is not None and [one.size, one.changed] == mark)

    def add(self, found: Found, length: float, owner: str = "", picked: bool = False, added: int = 0) -> bool:
        """Кладёт на полку. Слишком длинное, пустое и сломанное только запоминает."""
        key = key_of(found.path)
        with self._lock:
            if not 0 < length <= library.LONGEST:
                self._sounds.pop(key, None)
                self._bad[key] = [found.size, found.changed]
                return False
            self._bad.pop(key, None)
            old = self._sounds.get(key)
            self._sounds[key] = Sound(found.path, found.size, found.changed, length, 0.0, owner,
                                      picked or bool(old and old.picked), added or (old.added if old else 0))
            if key in self.hidden:
                self.hidden.remove(key)
            return True

    def bring(self, path: str, picked: bool) -> str:
        """Человек принёс звук сам, значит, хочет его видеть, даже если раньше убирал его или всю папку.

        picked: выбрал именно этот файл, а не папку с ним. Возвращает ключ звука.
        """
        key = key_of(path)
        with self._lock:
            one = self._sounds[key]
            one.picked, one.added = one.picked or picked, int(time.time())
            if key in self.hidden:
                self.hidden.remove(key)
            if not picked:
                self.choice.pop(one.group, None)
        return key

    def learn(self, key: str, gain: float) -> None:
        if one := self._sounds.get(key):
            one.gain = gain
            self.save()

    def tidy(self) -> int:
        """Убирает файлы, которых больше нет. Если нет всего диска, это флешка: её звуки ждут."""
        gone = 0
        with self._lock:
            for key, one in list(self._sounds.items()):
                drive = os.path.splitdrive(one.path)[0]
                if not os.path.exists(one.path) and (not drive or os.path.exists(drive + os.sep)):
                    del self._sounds[key]
                    gone += 1
        return gone

    # --- что выбрал человек -----------------------------------------------------------------------

    def star(self, key: str) -> bool:
        with self._lock:
            on = key not in self.stars
            self.stars.append(key) if on else self.stars.remove(key)
        self.save()
        return on

    def set_key(self, key: str, combo: str) -> None:
        """Одно сочетание живёт у одного звука: новый его забирает."""
        with self._lock:
            if combo:
                self.keys = {one: text for one, text in self.keys.items() if text != combo}
                self.keys[key] = combo
            else:
                self.keys.pop(key, None)
        self.save()

    def hide(self, key: str) -> None:
        with self._lock:
            if key not in self.hidden:
                self.hidden.append(key)
            if key in self.stars:
                self.stars.remove(key)
            self.keys.pop(key, None)
        self.save()

    def want(self, group: str, on: bool) -> None:
        """Папка целиком нужна или нет. Избранное и звуки с клавишами из неё остаются."""
        with self._lock:
            self.choice[group] = on
            for one in self._sounds.values():
                if not on and one.group == group:
                    one.picked = False
        self.save()

    def add_folder(self, folder: str) -> bool:
        if key_of(folder) in map(key_of, self.folders):
            return False
        self.folders.append(folder)
        self.save()
        return True

    def drop_folder(self, folder: str) -> None:
        self.folders = [one for one in self.folders if key_of(one) != key_of(folder)]
        self.save()
