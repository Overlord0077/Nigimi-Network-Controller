from __future__ import annotations

import os
import random
import re
import subprocess
import threading
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog

from ...core import log
from ...core.config import Config
from ...core.i18n import explain, tr
from ...sound import com, keys, library
from ...sound.decode import Decoder, NoCodecs
from ...sound.player import ME, THEM, Player
from ...sound.shelf import Shelf, Sound
from ...system import hotkeys, screen, winapi
from ..models import DictListModel
from .base import Jobs

LOG = log.get("sounds")
SHOWN = 300  # длиннее список никто не листает: дальше ищут по имени
VIEWS = ("mine", "all", "stars", "short", "music", "extra")
SORTS = ("new", "name", "latin", "length", "size")
REPEATS = ("off", "one", "list", "mix")  # один раз, повтор, по очереди, вперемешку
AGAIN = 3.0  # позже этого «назад» возвращает к началу записи, а не к прошлой
FAILS = 3  # столько записей подряд не открылось: дальше не листаем
TALK_LEAD = 0.15  # рацию зажимаем чуть раньше звука, иначе пропадёт его начало
RESCAN = 1800  # чаще раза в полчаса сама не ищет
WATCH = 3000  # пока страница открыта, раз в столько смотрит, не скачалось ли что-нибудь
NEW = 600  # столько секунд звук считается новым
MENU, MENU_TIME = 9, 7000  # строк на листе столько, сколько цифр. Меню закрывается само


def alphabet(name: str) -> list[tuple[int, int, str]]:
    """Порядок как у человека: «Трек 2» раньше, чем «Трек 10», а «ё» сразу за «е»."""
    parts = re.split(r"(\d+)", name.casefold().replace("ё", "е\uffff"))
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part) for part in parts if part]


def measure(path: str) -> float:
    with Decoder(path) as decoder:
        return decoder.length


class Sounds(QObject):
    """Страница «Саундпад»: список звуков, проигрыватель, клавиши и меню поверх игры."""

    changed = Signal()  # громкость и выбор человека
    listed = Signal()  # список и поиск звуков
    moved = Signal()  # что играет и где мы в нём
    menuChanged = Signal()
    keysChanged = Signal()
    arrived = Signal(int)  # человек добавил звук: вот его строка в списке
    toast = Signal(str, str)
    say = Signal(str, str, str)

    def __init__(self, config: Config, jobs: Jobs, mic, game, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config, self._jobs, self._mic, self._game = config, jobs, mic, game
        self._shelf = Shelf()
        self._scout = library.Scout(self._shelf, measure)
        self._talk = keys.Talk()
        self._player: Player | None = None
        self._camera = None  # идёт съёмка: музыка попадает и в неё
        self._rows = DictListModel({"key": "", "name": "", "where": "", "length": 0.0, "star": False, "combo": "",
                                    "wrong": "", "bytes": 0.0, "fresh": False}, "key", self)
        self._view = config["sound_view"] if config["sound_view"] in VIEWS else "mine"
        self._sort = config["sound_sort"] if config["sound_sort"] in SORTS else "new"
        self._repeat = config["sound_repeat"] if config["sound_repeat"] in REPEATS else "off"
        self._back = config["sound_back"]
        self._search, self._total = "", 0
        self._folder = ""  # смотрим только одну папку
        self._found: list[str] = []  # весь список по порядку, а не только то, что поместилось на экран
        self._queue: list[str] = []  # что играть дальше
        self._bag: list[str] = []  # вперемешку: что ещё не играло
        self._past: list[str] = []
        self._fails, self._last = 0, ""
        self._wrong: dict[str, str] = {}
        self._scanning, self._bringing, self._place = False, False, ""
        self._scanned, self._looked = 0.0, 0.0  # когда обошла весь компьютер и когда свои папки
        self._watching, self._marks = False, {}  # отметки папок: по ним видно, что в какой-то что-то появилось
        self._stop_scan = threading.Event()
        self._now: dict = {}
        self._menu = -1  # какой лист меню открыт, -1: закрыто
        self._volumes = {ME: config["sound_me"], THEM: config["sound_them"]}
        self._save = self._timer(500, self._save_volumes)
        self._refill = self._timer(300, self._fill)
        self._closer = self._timer(MENU_TIME, self.closeMenu)
        self._let_go = self._timer(200, self._talk.release)
        self._watch = self._timer(WATCH, self._peep)
        mic.changed.connect(self._route)
        mic.switched.connect(self._switched)
        self._fill()

    def _timer(self, wait: int, job) -> QTimer:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(wait)
        timer.timeout.connect(job)
        return timer

    def _switched(self, on: bool) -> None:
        """Саундпад выключили: звук замолкает, клавиши отпускаем."""
        if not on:
            self.stop()
            self._menu = -1
            self.menuChanged.emit()
        self.keysChanged.emit()

    # --- список ----------------------------------------------------------------------------------

    def _order(self, one: Sound) -> tuple:
        stars = self._shelf.stars
        return (0, stars.index(one.key), 0) if one.key in stars else (1, 0, -one.since)

    def _sorted(self, sounds: list[Sound]) -> list[Sound]:
        """В порядке, который выбрал человек."""
        way, back = self._sort, self._back
        if way in ("name", "latin"):
            names = {one.key: library.title(one.path) for one in sounds}
            rows = sorted(sounds, key=lambda one: alphabet(names[one.key]), reverse=back)
            # сначала свои буквы или сначала английские, а внутри каждой половины по алфавиту
            return sorted(rows, key=lambda one: names[one.key][:1].isascii() != (way == "latin"))
        if way in ("length", "size"):
            return sorted(sounds, key=lambda one: one.length if way == "length" else -one.size, reverse=back)
        rows = sorted(sounds, key=lambda one: (-one.since, -one.changed), reverse=back)
        stars = [one for one in rows if one.key in self._shelf.stars]
        return sorted(stars, key=self._order) + [one for one in rows if one.key not in self._shelf.stars]

    def _fits(self, one: Sound, words: list[str]) -> bool:
        if not all(word in one.key for word in words):
            return False
        if self._folder:
            return one.group == self._folder
        if self._view == "all":
            return True
        if self._view == "stars":
            return one.key in self._shelf.stars
        if self._shelf.needed(one) == (self._view == "extra"):
            return False
        return self._view not in ("short", "music") or one.short == (self._view == "short")

    def _fill(self) -> None:
        words, recent = self._search.lower().split(), time.time() - NEW
        found = self._sorted([one for one in self._shelf.all() if self._fits(one, words)])
        self._total, self._found = len(found), [one.key for one in found]
        if self._now.get("key") in self._found:
            self._queue = self._found  # порядок сменили, пока играет: дальше идём уже по новому
        self._rows.reset([{"key": one.key, "name": library.title(one.path), "where": Path(one.path).parent.name,
                           "length": one.length, "star": one.key in self._shelf.stars,
                           "combo": self._shelf.keys.get(one.key, ""), "wrong": self._wrong.get(one.key, ""),
                           "bytes": float(one.size), "fresh": one.added > recent}
                          for one in found[:SHOWN]])
        self.listed.emit()

    @Slot(str)
    def setView(self, view: str) -> None:
        self._view, self._folder = view if view in VIEWS else "mine", ""
        self._config["sound_view"] = self._view
        self._fill()

    @Slot(str)
    def setSort(self, way: str) -> None:
        """Новый порядок начинается со своего обычного конца, иначе «по названию» могло бы пойти от Я к А."""
        self._sort, self._back = way if way in SORTS else "new", False
        self._config["sound_sort"], self._config["sound_back"] = self._sort, False
        self._fill()

    @Slot()
    def flip(self) -> None:
        self._back = not self._back
        self._config["sound_back"] = self._back
        self._fill()

    @Slot(str)
    def openFolder(self, group: str) -> None:
        """Показывает одну папку. Пусто: снова всё."""
        self._folder = group
        self._fill()

    @Slot(str, bool)
    def want(self, group: str, on: bool) -> None:
        self._shelf.want(group, on)
        self._fill()
        self.menuChanged.emit()

    def _groups(self) -> list[dict]:
        """Папки, откуда звуки: сначала нужные, в каждой половине с большими впереди."""
        groups: dict[str, dict] = {}
        for one in self._shelf.all():
            row = groups.get(one.group)
            if row is None:
                path = one.owner or one.folder
                row = groups[one.group] = {"key": one.group, "path": path, "count": 0, "game": bool(one.owner),
                                           "name": re.split(r"[\\/]", path.rstrip("\\/"))[-1] or path,
                                           "wanted": self._shelf.choice.get(one.group, not one.owner)}
            row["count"] += 1
        return sorted(groups.values(), key=lambda row: (not row["wanted"], -row["count"], row["name"].lower()))

    @Slot(str)
    def search(self, text: str) -> None:
        self._search = text.strip()
        self._fill()

    @Slot(bool)
    def look(self, on: bool) -> None:
        """Страницу открыли: пора поискать новые звуки, а пока она открыта, замечать только что скачанные."""
        self._mic.look(on)
        self._watching = on
        if not on:
            self._watch.stop()
            return
        self._watch.start()
        last = self._looked if self._game.current else self._scanned
        if not last or time.monotonic() - last > RESCAN:
            self.scan(False)

    @Slot(bool)
    def scan(self, loud: bool) -> None:
        """Сама ищет звуки: сначала в папках человека, потом на остальных дисках. Во время игры только в папках человека."""
        if self._scanning or not winapi.WINDOWS:
            return
        self._scanning, self._place = True, ""
        self.listed.emit()
        games = [game.folder for game in self._game.library if game.folder]

        def work() -> tuple[dict[str, int], bool]:
            marks = self._marks_now()
            return marks, self._scout.run(games, lambda: not self._game.current, self._stop_scan.is_set, self._stepper())

        def finish(result: tuple[dict[str, int], bool]) -> None:
            self._marks, whole = result
            self._scanning, self._looked = False, time.monotonic()
            self._scanned = self._looked if whole else 0.0
            self._fill()
            if loud:
                fresh = self._scout.fresh
                text = tr("snd_found", n=fresh) if fresh else tr("snd_found_none")
                self.toast.emit("ok", text if whole else f"{text}. {tr('snd_later')}")

        def fail(error: Exception) -> None:
            self._scanning = False
            self._scanned = self._looked = time.monotonic()
            self.toast.emit("bad", explain(error))
            self._fill()

        self._jobs.run(com.inside(work), finish, fail)

    def _marks_now(self) -> dict[str, int]:
        return library.marks([*library.own_folders(), *self._shelf.folders])

    def _stepper(self):
        """Рассказывает странице, где сейчас ищем, но не чаще, чем она успевает показать."""
        told = [0.0]

        def step(place: str) -> None:
            if place or time.monotonic() - told[0] > 0.4:
                told[0] = time.monotonic()
                self._jobs.ui(lambda: self._scan_step(place))

        return step

    def _scan_step(self, place: str) -> None:
        if self._scanning or self._bringing:
            self._place = place or self._place
            if not self._refill.isActive():
                self._refill.start()

    def _peep(self) -> None:
        """Не скачалось ли что-нибудь. Сравнивает только отметки папок, это несколько миллисекунд."""
        def work() -> tuple[dict[str, int], int]:
            marks, old = self._marks_now(), self._marks
            fresh = [folder for folder, now in marks.items() if old and old.get(folder) != now]
            if not fresh:
                return marks, 0
            scout = library.Scout(self._shelf, measure)
            wet = scout.glance(fresh)  # что-то ещё пишется: оставляем старые отметки, чтобы вернуться сюда
            return (old if wet else marks), scout.fresh

        def finish(result: tuple[dict[str, int], int]) -> None:
            self._marks, fresh = result
            if fresh:
                self._fill()
            if self._watching:
                self._watch.start()

        if winapi.WINDOWS:
            self._jobs.run(com.inside(work), finish, lambda _error: finish(({}, 0)))

    @Slot()
    def addFolder(self) -> None:
        self.bring(self._ask(QFileDialog.FileMode.Directory), asked=True)

    @Slot()
    def addFiles(self) -> None:
        self.bring(self._ask(QFileDialog.FileMode.ExistingFiles), asked=True)

    @staticmethod
    def fits(paths: list[str]) -> bool:
        """Есть ли среди этого звуки или папки."""
        return any(Path(path).suffix.lower() in library.KINDS or os.path.isdir(path) for path in paths)

    def bring(self, paths: list[str], asked: bool = False) -> None:
        """Файлы и папки, которые человек перетащил в окно или выбрал сам (asked). Игре это не мешает, берём сразу."""
        if not paths:
            return
        if self._bringing:
            self.toast.emit("info", tr("snd_wait"))
            return
        paths = [os.path.normpath(path) for path in paths]
        allowed = [path for path in paths if winapi.may_open(os.path.join(path, ""))]
        if not allowed:
            self.toast.emit("info", tr("snd_game_folder"))
            return
        self._bringing, self._place = True, ""
        self.listed.emit()
        scout = library.Scout(self._shelf, measure)

        def finish(result: tuple[list[str], int]) -> None:
            self._bringing = False
            keys, bad = result
            self._fill()
            if keys and not set(keys) & set(self._found):  # добавил, а в списке сейчас другое
                self._view, self._folder, self._search = "mine", "", ""
                self._fill()
            if keys:
                text = tr("snd_added_part", n=len(keys), bad=bad) if bad else tr("snd_added", n=len(keys))
                if asked and not self._config["sound_drop_told"]:
                    self._config["sound_drop_told"] = True
                    text += f". {tr('snd_drop_tip')}"
                self.toast.emit("warn" if bad else "ok", text)
                rows = [self._found.index(key) for key in keys if key in self._found[:SHOWN]]
                if rows:
                    self.arrived.emit(min(rows))
            else:
                self.toast.emit("warn", tr("snd_added_part", n=0, bad=bad) if bad else tr("snd_folder_none"))

        def fail(error: Exception) -> None:
            self._bringing = False
            self.toast.emit("bad", explain(error))
            self._fill()

        self._jobs.run(com.inside(lambda: scout.bring(allowed, self._stop_scan.is_set, self._stepper())), finish, fail)

    @staticmethod
    def _ask(mode: QFileDialog.FileMode) -> list[str]:
        dialog = QFileDialog()
        dialog.setWindowTitle(tr("snd_pick"))
        dialog.setFileMode(mode)
        if mode == QFileDialog.FileMode.Directory:
            dialog.setOption(QFileDialog.Option.ShowDirsOnly, True)
        else:
            dialog.setNameFilter(f"{tr('snd_pick_filter')} ({' '.join('*' + kind for kind in sorted(library.KINDS))})")
        dialog.winId()  # создаёт окно, чтобы привязать его к нашему
        dialog.windowHandle().setTransientParent(QGuiApplication.focusWindow())
        return dialog.selectedFiles() if dialog.exec() else []

    @Slot(str)
    def dropFolder(self, folder: str) -> None:
        self._shelf.drop_folder(folder)
        self.listed.emit()

    @Slot(str)
    def star(self, key: str) -> None:
        self._shelf.star(key)
        self._fill()
        self.menuChanged.emit()

    @Slot(str)
    def hide(self, key: str) -> None:
        if self._now.get("key") == key:
            self.stop()
        self._shelf.hide(key)
        self._fill()
        self.keysChanged.emit()

    @Slot(str)
    def reveal(self, key: str) -> None:
        """Показывает в проводнике. Проводник запускается с обычными правами."""
        one = self._shelf.get(key)
        if winapi.WINDOWS and one and os.path.exists(one.path):
            subprocess.Popen(f'"{winapi.explorer_exe()}" /select,"{one.path}"')

    # --- проигрыватель ------------------------------------------------------------------------------

    def _ready_player(self) -> Player:
        if self._player is None:
            self._player = Player(lambda state: self._jobs.ui(lambda: self._told(state)))
            for side, value in self._volumes.items():
                self._player.volume(side, value)
            self._route()
            self._player.film(self._camera)
        return self._player

    def film(self, camera) -> None:
        """Началась или кончилась съёмка."""
        self._camera = camera
        if self._player is not None:
            self._player.film(camera)

    def _route(self) -> None:
        if self._player is not None:
            self._player.route(ME, self._mic.ears)
            self._player.route(THEM, self._mic.entry)

    @property
    def _radio(self) -> str:
        """Кнопка рации, если её надо зажимать. В нашем окне нельзя: буква попала бы в строку поиска.

        Чьё окно впереди, говорит Windows: Qt узнаёт об этом позже, чем срабатывает горячая клавиша.
        """
        return self._config["sound_talk"] if self._mic.on and screen.front()[1] != os.getpid() else ""

    @Slot(str)
    def play(self, key: str) -> None:
        self._start(key)

    def _start(self, key: str, lone: bool = False) -> None:
        """lone: этот звук играет один раз, что бы ни было выбрано в проигрывателе."""
        one = self._shelf.get(key)
        if one is None:
            return
        if not os.path.exists(one.path):
            self.toast.emit("warn", tr("snd_gone", name=library.title(one.path)))
            return
        self._let_go.stop()
        if radio := self._radio:
            self._talk.press(radio)
        self._now = {"key": key, "name": library.title(one.path), "at": 0.0, "length": one.length, "paused": False,
                     "lone": lone}
        self._last = key
        self._bag = [other for other in self._bag if other != key]
        if key in self._found:
            self._queue = self._found
        elif key not in self._queue:  # включили клавишей то, чего сейчас нет в списке
            self._queue = [each.key for each in self._sorted([each for each in self._shelf.all() if self._shelf.needed(each)])]
        self._ready_player().play(one.path, one.gain if self._config["sound_even"] else 1.0, TALK_LEAD if radio else 0.0)
        self._moved()

    @Slot(str)
    def press(self, key: str) -> None:
        """Кнопка у звука. Если он уже играет, ставит на паузу."""
        self.toggle() if self._now.get("key") == key else self.play(key)

    def shoot(self, key: str) -> None:
        """Горячая клавиша. Короткий звук запускает заново и играет один раз, музыку вторым нажатием останавливает."""
        one = self._shelf.get(key)
        if one is None:
            return
        if self._now.get("key") == key and not one.short:
            self.stop()
            return
        self._start(key, lone=one.short)
        if self._now.get("key") == key:
            self.say.emit("music", self._now["name"], "accent")

    # --- что играть дальше ----------------------------------------------------------------------------

    @Slot(str)
    def setRepeat(self, way: str) -> None:
        self._repeat = way if way in REPEATS else "off"
        self._config["sound_repeat"], self._bag = self._repeat, []
        if self._now:
            self._now["lone"] = False  # выбрали, пока играет: значит, это и про него
        self.changed.emit()

    def _beside(self, step: int) -> str:
        """Соседний звук в очереди, по кругу. Те, чьих файлов уже нет, пропускаем."""
        queue, now = self._queue, self._now.get("key", self._last)
        if self._repeat == "mix" and step > 0:
            members = set(queue)
            for _ in range(2):  # все сыграли: тасуем заново
                while self._bag:
                    if (key := self._bag.pop()) in members and key != now and self._alive(key):
                        return key
                self._bag = [key for key in queue if key != now]
                random.shuffle(self._bag)
            return now if self._alive(now) else ""
        at = queue.index(now) if now in queue else -1 if step > 0 else 0
        for n in range(1, len(queue) + 1):
            if self._alive(key := queue[(at + n * step) % len(queue)]):
                return key
        return ""

    def _alive(self, key: str) -> bool:
        one = self._shelf.get(key)
        return one is not None and key not in self._shelf.hidden and os.path.exists(one.path)

    def _after(self, failed: bool) -> str:
        """Что включить, когда звук доиграл. Пусто: ничего."""
        self._fails = self._fails + 1 if failed else 0
        if self._now["lone"] or self._repeat == "off" or self._fails >= FAILS:
            return ""
        if self._repeat == "one":
            return "" if failed else self._now["key"]
        return self._beside(1)

    @Slot()
    def next(self) -> None:
        if key := self._beside(1):
            self._remember()
            self._start(key)

    @Slot()
    def previous(self) -> None:
        if self._now.get("at", 0.0) > AGAIN:
            self.seek(0.0)
            return
        while self._repeat == "mix" and self._past:
            if self._alive(key := self._past.pop()):
                self._start(key)
                return
        if key := self._beside(-1):
            self._start(key)

    def _remember(self) -> None:
        self._past = [*self._past[-99:], self._now.get("key", self._last)]

    @Slot()
    def toggle(self) -> None:
        if not self._now:  # ничего не играет: включаем последнее, а если его не было, первое в списке
            if key := self._last if self._alive(self._last) else next(iter(self._found), ""):
                self._start(key)
            return
        self._now["paused"] = paused = not self._now["paused"]
        if paused:
            self._talk.release()
        elif radio := self._radio:
            self._talk.press(radio)
        self._ready_player().pause(paused)
        self._moved()

    @Slot(float)
    def seek(self, second: float) -> None:
        if self._now:
            self._now["at"] = second
            self._ready_player().seek(second)
            self.moved.emit()

    @Slot()
    def stop(self) -> None:
        if self._player is not None:
            self._player.stop()

    def _told(self, state: dict) -> None:
        """Проигрыватель рассказывает, что у него происходит."""
        if "gain" in state:
            if one := next((one for one in self._shelf.all() if one.path == state["path"]), None):
                self._shelf.learn(one.key, state["gain"])
            return
        one = self._shelf.get(self._now.get("key", ""))
        if one is None or state["path"] != one.path:
            return
        if state["playing"]:
            self._now.update(at=state["at"], length=state["length"] or one.length, paused=state["paused"])
        else:
            if error := state["error"]:
                self.toast.emit("bad", tr("snd_fail", name=library.title(one.path), error=explain(error)))
            key = self._after(bool(error)) if error or state["ended"] else ""
            if key and key != self._now["key"]:
                self._remember()
            self._now = {}
            if key:
                self._start(key)
                if self._now:
                    return
            self._let_go.start()
        self._moved()

    def _moved(self) -> None:
        self._mic.hush(bool(self._now) and not self._now["paused"] and self._volumes[THEM] > 0)
        self.moved.emit()

    # --- громкость ------------------------------------------------------------------------------------

    def _set_volume(self, side: str, value: float) -> None:
        self._volumes[side] = round(min(1.0 if side == ME else 2.0, max(0.0, value)), 2)
        if self._player is not None:
            self._player.volume(side, self._volumes[side])
        self._save.start()
        self._moved()
        self.changed.emit()

    def _save_volumes(self) -> None:
        self._config["sound_me"], self._config["sound_them"] = self._volumes[ME], self._volumes[THEM]

    @Slot(float)
    def setMe(self, value: float) -> None:
        self._set_volume(ME, value)

    @Slot(float)
    def setThem(self, value: float) -> None:
        self._set_volume(THEM, value)

    def _louder(self, step: float) -> None:
        """Клавиши меняют сразу обе громкости: в игре некогда выбирать, какую."""
        for side in (ME, THEM):
            self._set_volume(side, self._volumes[side] + step)
        self.say.emit("volume-2", tr("snd_volume", them=round(self._volumes[THEM] * 100), me=round(self._volumes[ME] * 100)), "accent")

    @Slot(bool)
    def setEven(self, on: bool) -> None:
        self._config["sound_even"] = on
        self.changed.emit()

    # --- клавиши ----------------------------------------------------------------------------------------

    def keys(self, own: dict[str, str]) -> tuple[dict[str, str], dict[str, frozenset[int]]]:
        """Какие сочетания ловить сейчас и каким из них можно быть буквой или цифрой без Ctrl и Alt. own: общие клавиши."""
        if not self._mic.on:
            return {}, {}
        wanted = own | {f"sound:{key}": combo for key, combo in self._shelf.keys.items()}
        alone = {}
        if self._menu >= 0:
            digits = {f"pick:{n}": str(n) for n in range(10)} | {f"pick:{n}:pad": f"Num{n}" for n in range(10)}
            digits["pick:esc"] = "Esc"
            taken = set(wanted.values())
            digits = {name: combo for name, combo in digits.items() if combo not in taken}
            wanted, alone = wanted | digits, dict.fromkeys(digits, hotkeys.ANY)
        return wanted, alone

    def show_errors(self, errors: dict[str, str]) -> None:
        wrong = {name.removeprefix("sound:"): text for name, text in errors.items() if name.startswith("sound:")}
        if wrong != self._wrong:
            self._wrong = wrong
            self._fill()

    def pressed(self, name: str) -> None:
        """Сработала горячая клавиша."""
        if name.startswith("sound:"):
            self.shoot(name.removeprefix("sound:"))
        elif name.startswith("pick:"):
            self._pick(name.split(":")[1])
        elif name == "sound_menu":
            self.openMenu()
        elif name == "sound_stop":
            self.stop()
        else:
            self._louder(0.1 if name == "sound_up" else -0.1)

    @Slot(str, str)
    def setKey(self, key: str, combo: str) -> None:
        self._shelf.set_key(key, combo)
        self._fill()
        self.keysChanged.emit()

    @Slot(int, result=str)
    def talkName(self, scan: int) -> str:
        return keys.name_of(scan)

    @Slot(str)
    def setTalk(self, name: str) -> None:
        self._talk.release()
        self._config["sound_talk"] = name
        self.changed.emit()

    # --- меню поверх игры ----------------------------------------------------------------------------------

    def _choice(self) -> list[Sound]:
        """В меню избранное, а пока его нет, короткие звуки: новые сверху."""
        sounds = self._shelf.all()
        stars = [one for one in sounds if one.key in self._shelf.stars]
        return sorted(stars or [one for one in sounds if one.short and self._shelf.needed(one)], key=self._order)

    @Slot()
    def openMenu(self) -> None:
        """Первое нажатие открывает меню, следующие листают, после последнего листа закрывают."""
        pages = (len(self._choice()) + MENU - 1) // MENU
        if not pages:
            self.say.emit("music", tr("snd_menu_empty"), "warn")
            return
        if self._menu + 1 >= pages:
            self.closeMenu()
            return
        self._menu += 1
        self._closer.start()
        if self._menu == 0:
            self.keysChanged.emit()
        self.menuChanged.emit()

    @Slot()
    def closeMenu(self) -> None:
        if self._menu >= 0:
            self._menu = -1
            self._closer.stop()
            self.keysChanged.emit()
            self.menuChanged.emit()

    def _pick(self, digit: str) -> None:
        if digit == "0":
            self.openMenu()
            return
        rows = self._menu_rows()
        self.closeMenu()
        if digit.isdigit() and int(digit) <= len(rows):
            self.shoot(rows[int(digit) - 1]["key"])

    def _menu_rows(self) -> list[dict]:
        if self._menu < 0:
            return []
        return [{"key": one.key, "digit": str(n), "name": library.title(one.path), "length": one.length}
                for n, one in enumerate(self._choice()[self._menu * MENU:(self._menu + 1) * MENU], 1)]

    # --- прочее ------------------------------------------------------------------------------------------------

    def close(self) -> None:
        """Выход из программы: рацию отпускаем, звук замолкает."""
        self._stop_scan.set()
        if self._save.isActive():
            self._save_volumes()
        self._talk.release()
        if self._player is not None:
            self._player.close()

    rows = Property(QObject, lambda self: self._rows, constant=True)
    view = Property(str, lambda self: "" if self._folder else self._view, notify=listed)
    sort = Property(str, lambda self: self._sort, notify=listed)
    back = Property(bool, lambda self: self._back, notify=listed)
    groups = Property("QVariantList", _groups, notify=listed)
    folder = Property(str, lambda self: next((row["name"] for row in self._groups() if row["key"] == self._folder), ""), notify=listed)
    repeat = Property(str, lambda self: self._repeat, notify=changed)
    total = Property(int, lambda self: self._total, notify=listed)
    shown = Property(int, lambda self: min(self._total, SHOWN), notify=listed)
    known = Property(int, lambda self: len(self._shelf.all()), notify=listed)
    scanning = Property(bool, lambda self: self._scanning or self._bringing, notify=listed)
    query = Property(str, lambda self: self._search, notify=listed)
    place = Property(str, lambda self: self._place, notify=listed)
    folders = Property("QVariantList", lambda self: list(self._shelf.folders), notify=listed)
    current = Property(str, lambda self: self._now.get("key", ""), notify=moved)
    title = Property(str, lambda self: self._now.get("name", ""), notify=moved)
    at = Property(float, lambda self: self._now.get("at", 0.0), notify=moved)
    length = Property(float, lambda self: self._now.get("length", 0.0), notify=moved)
    paused = Property(bool, lambda self: self._now.get("paused", False), notify=moved)
    me = Property(float, lambda self: self._volumes[ME], notify=changed)
    them = Property(float, lambda self: self._volumes[THEM], notify=changed)
    even = Property(bool, lambda self: self._config["sound_even"], notify=changed)
    talk = Property(str, lambda self: self._config["sound_talk"], notify=changed)
    menuOpen = Property(bool, lambda self: self._menu >= 0, notify=menuChanged)
    menuRows = Property("QVariantList", _menu_rows, notify=menuChanged)
    menuMore = Property(bool, lambda self: self._menu >= 0 and len(self._choice()) > (self._menu + 1) * MENU, notify=menuChanged)
