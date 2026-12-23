from __future__ import annotations

import os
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
VIEWS = ("all", "stars", "short", "music")
TALK_LEAD = 0.15  # рацию зажимаем чуть раньше звука, иначе пропадёт его начало
RESCAN = 1800  # чаще раза в полчаса сама не ищет
MENU, MENU_TIME = 9, 7000  # строк на листе столько, сколько цифр. Меню закрывается само
BLUE, YELLOW = "#1fe0ff", "#ffc24b"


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
    toast = Signal(str, str)
    say = Signal(str, str, str)

    def __init__(self, config: Config, jobs: Jobs, mic, game, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config, self._jobs, self._mic, self._game = config, jobs, mic, game
        self._shelf = Shelf()
        self._scout = library.Scout(self._shelf, measure)
        self._talk = keys.Talk()
        self._player: Player | None = None
        self._rows = DictListModel({"key": "", "name": "", "where": "", "length": 0.0, "star": False, "combo": "",
                                    "wrong": ""}, "key", self)
        self._view, self._search, self._total = "all", "", 0
        self._wrong: dict[str, str] = {}
        self._scanning, self._place, self._scanned = False, "", 0.0
        self._stop_scan = threading.Event()
        self._now: dict = {}
        self._menu = -1  # какой лист меню открыт, -1: закрыто
        self._volumes = {ME: config["sound_me"], THEM: config["sound_them"]}
        self._save = self._timer(500, self._save_volumes)
        self._refill = self._timer(300, self._fill)
        self._closer = self._timer(MENU_TIME, self.closeMenu)
        self._let_go = self._timer(200, self._talk.release)
        mic.changed.connect(self._route)
        mic.switched.connect(self._switched)
        game.changed.connect(self._on_game)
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
        return (0, stars.index(one.key), 0) if one.key in stars else (1, 0, -one.changed)

    def _fits(self, one: Sound, words: list[str]) -> bool:
        if self._view == "stars" and one.key not in self._shelf.stars:
            return False
        if self._view in ("short", "music") and one.short != (self._view == "short"):
            return False
        return all(word in one.key for word in words)

    def _fill(self) -> None:
        words = self._search.lower().split()
        found = sorted((one for one in self._shelf.all() if self._fits(one, words)), key=self._order)
        self._total = len(found)
        self._rows.reset([{"key": one.key, "name": library.title(one.path), "where": Path(one.path).parent.name,
                           "length": one.length, "star": one.key in self._shelf.stars,
                           "combo": self._shelf.keys.get(one.key, ""), "wrong": self._wrong.get(one.key, "")}
                          for one in found[:SHOWN]])
        self.listed.emit()

    @Slot(str)
    def setView(self, view: str) -> None:
        self._view = view if view in VIEWS else "all"
        self._fill()

    @Slot(str)
    def search(self, text: str) -> None:
        self._search = text.strip()
        self._fill()

    @Slot(bool)
    def look(self, on: bool) -> None:
        """Страницу открыли: пора поискать новые звуки."""
        self._mic.look(on)
        if on and (not self._scanned or time.monotonic() - self._scanned > RESCAN):
            self.scan(False)

    @Slot(bool)
    def scan(self, loud: bool) -> None:
        """Сама ищет звуки: сначала в папках человека, потом на остальных дисках."""
        if self._scanning or not winapi.WINDOWS:
            return
        if self._game.current:  # во время игры диск нужен ей
            if loud:
                self.toast.emit("info", tr("files_in_game"))
            return
        self._stop_scan.clear()
        self._scanning, self._place = True, ""
        self.listed.emit()
        games = [game.folder for game in self._game.library if game.folder]
        told = [0.0]

        def step(place: str) -> None:
            if place or time.monotonic() - told[0] > 0.4:
                told[0] = time.monotonic()
                self._jobs.ui(lambda: self._scan_step(place))

        def finish(whole: bool) -> None:
            self._scanning = False
            self._scanned = time.monotonic() if whole else 0.0
            self._fill()
            if loud and whole:
                fresh = self._scout.fresh
                self.toast.emit("ok", tr("snd_found", n=fresh) if fresh else tr("snd_found_none"))

        def fail(error: Exception) -> None:
            self._scanning, self._scanned = False, time.monotonic()
            self.toast.emit("bad", explain(error))
            self._fill()

        self._jobs.run(com.inside(lambda: self._scout.run(games, True, self._stop_scan.is_set, step)), finish, fail)

    def _scan_step(self, place: str) -> None:
        if self._scanning:
            self._place = place or self._place
            if not self._refill.isActive():
                self._refill.start()

    def _on_game(self) -> None:
        if self._game.current:
            self._stop_scan.set()

    @Slot()
    def addFolder(self) -> None:
        picked = self._ask(QFileDialog.FileMode.Directory)
        if picked and self._shelf.add_folder(os.path.normpath(picked[0])):
            self._scanned = 0.0
            self.scan(True)
        self.listed.emit()

    @Slot()
    def addFiles(self) -> None:
        picked = [os.path.normpath(path) for path in self._ask(QFileDialog.FileMode.ExistingFiles)]
        if not picked:
            return

        def work() -> int:
            good = 0
            for path in picked:
                found = library.single(path)
                try:
                    good += bool(found and self._shelf.add(found, measure(path)))
                except NoCodecs:
                    raise
                except OSError:
                    LOG.info("Не звук: %s", path)
            self._shelf.save()
            return good

        def finish(good: int) -> None:
            bad = len(picked) - good
            self.toast.emit("warn" if bad else "ok", tr("snd_added_part", n=good, bad=bad) if bad else tr("snd_added", n=good))
            self._fill()

        self._jobs.run(com.inside(work), finish, lambda error: self.toast.emit("bad", explain(error)))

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
        return self._player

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
        one = self._shelf.get(key)
        if one is None:
            return
        if not os.path.exists(one.path):
            self.toast.emit("warn", tr("snd_gone", name=library.title(one.path)))
            return
        self._let_go.stop()
        if radio := self._radio:
            self._talk.press(radio)
        self._now = {"key": key, "name": library.title(one.path), "at": 0.0, "length": one.length, "paused": False}
        self._ready_player().play(one.path, one.gain if self._config["sound_even"] else 1.0, TALK_LEAD if radio else 0.0)
        self._moved()

    @Slot(str)
    def press(self, key: str) -> None:
        """Кнопка у звука. Если он уже играет, ставит на паузу."""
        self.toggle() if self._now.get("key") == key else self.play(key)

    def shoot(self, key: str) -> None:
        """Горячая клавиша. Короткий звук запускает заново, музыку вторым нажатием останавливает."""
        one = self._shelf.get(key)
        if one is None:
            return
        if self._now.get("key") == key and not one.short:
            self.stop()
            return
        self.play(key)
        if self._now.get("key") == key:
            self.say.emit("music", self._now["name"], BLUE)

    @Slot()
    def toggle(self) -> None:
        if not self._now:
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
            self._now = {}
            self._let_go.start()
            if error := state["error"]:
                self.toast.emit("bad", tr("snd_fail", name=library.title(one.path), error=explain(error)))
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
        self.say.emit("volume-2", tr("snd_volume", them=round(self._volumes[THEM] * 100), me=round(self._volumes[ME] * 100)), BLUE)

    @Slot(bool)
    def setEven(self, on: bool) -> None:
        self._config["sound_even"] = on
        self.changed.emit()

    # --- клавиши ----------------------------------------------------------------------------------------

    def keys(self, own: dict[str, str]) -> tuple[dict[str, str], dict[str, frozenset[int]]]:
        """Какие сочетания ловить сейчас и какие из них могут быть одной клавишей без Ctrl и Alt. own: общие клавиши."""
        if not self._mic.on:
            return {}, {}
        wanted = own | {f"sound:{key}": combo for key, combo in self._shelf.keys.items()}
        alone = dict.fromkeys(wanted, hotkeys.HANDY)
        if self._menu >= 0:
            digits = {f"pick:{n}": str(n) for n in range(10)} | {f"pick:{n}:pad": f"Num{n}" for n in range(10)}
            digits["pick:esc"] = "Esc"
            taken = set(wanted.values())
            digits = {name: combo for name, combo in digits.items() if combo not in taken}
            wanted, alone = wanted | digits, alone | dict.fromkeys(digits, hotkeys.ANY)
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
        return sorted(stars or [one for one in sounds if one.short], key=self._order)

    @Slot()
    def openMenu(self) -> None:
        """Первое нажатие открывает меню, следующие листают, после последнего листа закрывают."""
        pages = (len(self._choice()) + MENU - 1) // MENU
        if not pages:
            self.say.emit("music", tr("snd_menu_empty"), YELLOW)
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
    view = Property(str, lambda self: self._view, notify=listed)
    total = Property(int, lambda self: self._total, notify=listed)
    shown = Property(int, lambda self: min(self._total, SHOWN), notify=listed)
    known = Property(int, lambda self: len(self._shelf.all()), notify=listed)
    scanning = Property(bool, lambda self: self._scanning, notify=listed)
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
