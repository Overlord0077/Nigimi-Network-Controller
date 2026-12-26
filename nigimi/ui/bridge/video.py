from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import Property, QMimeData, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QFileDialog

from ...core import log, paths
from ...core.config import Config
from ...core.i18n import explain, tr
from ...sound.player import loudness
from ...system import files, winapi
from ...video import films, modes, targets
from ...video.camera import PARTS, Camera, Pictures, Plan, about
from ...video.targets import APP, AUTO, SCREEN, Target
from ..models import DictListModel
from .base import Jobs
from .system import human

LOG = log.get("video")
CHECK = 2500  # раз в столько смотрим, то ли окно снимаем
LINGER = 180_000  # столько после закрытия игры её последние минуты ещё можно сохранить
MINUTES = (1, 3, 5, 10, 20)
FAILS = 3  # столько раз подряд камера не запустилась: дальше не мучаем
SHORTEST = 3.0  # меньше этого «последние минуты» ещё не последние минуты
STUCK = 8  # столько ответов подряд картинка стоит, а игра рисует: полный экран не даёт её снимать
LIVE = 20  # с такого FPS игра точно не на паузе
# беды, о которых человеку надо знать. Остальные камера чинит сама
TROUBLES = {"open", "room", "disk", "slow", "save", "empty", "ring", "media", "mic"}


def span(seconds: float) -> str:
    """3:07 или 1:02:15."""
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    return f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}"


class Album:
    """Последние картинки от камеры. Кладёт их одно окно программы, а забирает поток, который рисует."""

    def __init__(self) -> None:
        self.pictures: dict[str, QImage] = {}


class Shoot:
    """Одна работающая камера и всё, что о ней известно."""

    def __init__(self, target: Target, taste: tuple, plan: Plan, heard) -> None:
        self.target, self.taste, self.keep = target, taste, plan.keep
        self.camera = Camera(plan, lambda *news: heard(self, *news))
        self.ready = False
        self.gone = False  # окна, которое снимали, больше нет
        self.next = ""  # этот файл начать, как только камера будет готова
        self.asked = False  # уже попросили начать, ждём ответа
        self.film = ""  # этот файл пишется
        self.ending = False  # просили закончить
        self.length = self.size = self.kept = 0.0
        self.fps = self.skipped = self.still = 0
        self.black = False

    @property
    def rolling(self) -> bool:
        return bool(self.film or self.next)

    def roll(self) -> None:
        """Начинает файл, если камера готова. Иначе начнёт, когда она ответит."""
        if self.ready and self.next and not self.asked:
            self.asked = True
            self.camera.start(self.next)

    def fits(self, target: Target, taste: tuple) -> bool:
        """Подходит ли эта камера, чтобы снимать то же самое."""
        if self.gone or self.camera.leaving or taste != self.taste or target.screen != self.target.screen:
            return False
        if target.window == self.target.window:
            return True
        # у игры сменилось окно: вместо заставки появилась она сама
        grown = target.size[0] * target.size[1] > self.target.size[0] * self.target.size[1] * 1.5
        return target.pid == self.target.pid and not grown


class Video(QObject):
    """Страница «Запись»: пульт камеры, выбор, что снимать, и список снятого."""

    changed = Signal()
    ticked = Signal()  # часы и размер файла
    heard = Signal()  # громкость каждого звука прямо сейчас
    framed = Signal()  # новая картинка
    toast = Signal(str, str)
    say = Signal(str, str, str)

    def __init__(self, config: Config, settings, jobs: Jobs, game, stats, sounds, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config, self._settings, self._jobs = config, settings, jobs
        self._game, self._stats, self._sounds = game, stats, sounds
        self.album = Album()
        self._shoot: Shoot | None = None
        self._old: Shoot | None = None  # игра закрылась, но её последние минуты ещё целы
        self._leaving: list[Shoot] = []  # дописывают своё и закрываются
        self._pictures: Pictures | None = None
        self._aim: Target | None = None  # что будем снимать, если нажать сейчас
        self._pinned = 0  # какое именно окно программы выбрали
        self._starting = self._checking = self._seen = self._closed = False
        self._fails, self._number, self._frame = 0, 0, 0
        self._note = ""  # что не так, словами для человека
        self._card: str | None = None  # чем сжимаем видео, None: ещё не спрашивали
        self._together = False  # эта Windows не отдаёт звук программ по отдельности
        self._free = 0  # байт на диске с видео
        self._loud = dict.fromkeys(PARTS, 0.0)
        self._levels = {part: float(config["video_levels"].get(part, 1.0)) for part in PARTS}
        self._lengths: dict[tuple[str, int, float], float] = {}
        fields = {"key": "", "name": "", "note": "", "path": "", "shot": "", "asleep": False, "chosen": False}
        self._apps, self._screens = DictListModel(fields, "key", self), DictListModel(fields, "key", self)
        self._films = DictListModel({"key": "", "name": "", "when": "", "length": 0.0, "bytes": 0.0, "shot": ""}, "key", self)
        self._timer = self._every(CHECK, self._check)
        self._peek = self._every(1500, self._ask_pictures)
        self._keep_levels = QTimer(self)  # ползунок двигают мелкими шагами, записываем, когда его отпустили
        self._keep_levels.setSingleShot(True)
        self._keep_levels.setInterval(500)
        self._keep_levels.timeout.connect(lambda: self._config.__setitem__("video_levels", dict(self._levels)))
        game.changed.connect(self._game_changed)

    def _every(self, wait: int, job) -> QTimer:
        timer = QTimer(self)
        timer.setInterval(wait)
        timer.timeout.connect(job)
        return timer

    def start_up(self) -> None:
        """Нигими запустилась. Если просили помнить последние минуты, ждём игру."""
        self._watch()

    # --- что снимать --------------------------------------------------------------------------------

    def _choice(self) -> tuple[str, tuple[int, str, str] | None, int]:
        return self._config["video_target"], self._game.current, self._pinned

    def _shot(self, target: Target | None) -> modes.Shot:
        config, size = self._config, target.size if target else (1920, 1080)
        if config["video_mode"] == modes.PROOF:
            return modes.proof(config["video_proof"], size)
        return modes.normal(config["video_height"], config["video_fps"], config["video_quality"], size)

    def _taste(self, target: Target) -> tuple:
        """Настройки, ради которых камеру приходится запускать заново. Громкость сюда не входит, она меняется на ходу."""
        config = self._config
        return (self._shot(None), self._keeps(target) and config["video_minutes"], config["video_cursor"], config["sound_mic"],
                config["sound_clean"])

    def _plan(self, target: Target) -> Plan:
        config, shot = self._config, self._shot(target)
        keep = config["video_minutes"] * 60 if self._keeps(target) else 0
        self._number += 1
        ring = str(paths.user_dir() / f"last-{os.getpid()}-{self._number}.tmp") if keep else ""
        return Plan(window=target.window, screen=target.screen, game=target.game, program=target.pid, height=shot.height,
                    fps=shot.fps, rate=shot.rate, calm=shot.calm, tone=shot.tone, keep=keep, ring=ring,
                    cursor=config["video_cursor"], mic=config["sound_mic"], clean=config["sound_clean"],
                    levels=tuple(self._gain(part) for part in PARTS))

    def _keeps(self, target: Target) -> bool:
        """Помнить ли последние минуты. Сама Нигими делает это только в игре: весь рабочий день снимать незачем."""
        return self._config["video_keep"] and (target.game or self._config["video_target"] != AUTO)

    def _watch(self) -> None:
        """Проверяет, нужна ли камера, и дальше следит за этим, пока она нужна."""
        need = self._seen or self._config["video_keep"]
        if need and winapi.WINDOWS and not self._closed:
            self._timer.start()
            self._check()
            return
        self._timer.stop()
        if self._shoot and not self._shoot.rolling:
            self._drop()

    def _check(self) -> None:
        """Держит камеру наготове: для картинки на странице или чтобы помнить последние минуты."""
        if self._checking or self._starting or self._closed or self._fails >= FAILS or self._shoot and self._shoot.rolling:
            return
        self._checking = True
        choice = self._choice()

        def done(target: Target | None) -> None:
            self._checking = False
            self._aimed(target)

        def fail(_error: Exception) -> None:
            self._checking = False

        self._jobs.run(lambda: targets.find(*choice), done, fail)

    def _aimed(self, target: Target | None) -> None:
        moved, self._aim = target != self._aim, target
        shoot = self._shoot
        if not (self._closed or self._starting or shoot and shoot.rolling):
            if target and (self._seen or self._keeps(target)):
                if not (shoot and shoot.fits(target, self._taste(target))):
                    self._open(target)
            elif shoot:
                self._drop()
        if moved:
            self.changed.emit()

    def _open(self, target: Target) -> Shoot:
        self._drop()
        shoot = self._shoot = Shoot(target, self._taste(target), self._plan(target),
                                    lambda *news: self._jobs.ui(lambda: self._news(*news)))
        shoot.camera.look(self._seen)

        def fail(error: Exception) -> None:
            LOG.warning("Камера не запустилась: %s", error)
            self._ended(shoot, -1)

        self._jobs.run(shoot.camera.open, None, fail)
        self._sounds.film(shoot.camera)
        return shoot

    def _drop(self) -> None:
        """Камера больше не нужна. Если в ней остались последние минуты закрытой игры, она ещё немного подождёт."""
        shoot, self._shoot = self._shoot, None
        if shoot is None:
            return
        self._sounds.film(None)
        if shoot.gone and shoot.kept >= SHORTEST:
            if self._old:
                self._part(self._old)
            self._old = shoot
            QTimer.singleShot(LINGER, lambda: self._forget(shoot))
        else:
            self._part(shoot)
        self._silence()

    def _forget(self, shoot: Shoot) -> None:
        if self._old is shoot:
            self._old = None
            self._part(shoot)

    def _part(self, shoot: Shoot) -> None:
        self._leaving.append(shoot)
        shoot.camera.leave()

    def _silence(self) -> None:
        self._loud = dict.fromkeys(PARTS, 0.0)
        self.heard.emit()
        self.ticked.emit()

    def _game_changed(self) -> None:
        """Игра началась или закрылась."""
        shoot = self._shoot
        if shoot and not shoot.target.window:  # снимаем экран: звук игры всё равно идёт отдельно
            game = self._game.current
            shoot.camera.program(game[0] if game else 0)
        if self._config["video_keep"] or self._seen:
            self._check()

    # --- съёмка ---------------------------------------------------------------------------------------

    @Slot()
    def toggle(self) -> None:
        if self._starting:
            return
        if self._shoot and self._shoot.rolling:
            self.stop()
        else:
            self.start()

    def _named(self, target: Target) -> str:
        """Как назвать то, что в кадре: «GTA V», «Discord», «Экран 1»."""
        return target.name if target.window else tr("vid_screen", n=self._screen_number(target.screen))

    @staticmethod
    def _screen_number(device: str) -> int:
        digits = "".join(filter(str.isdigit, device))
        return int(digits or 1)

    def start(self) -> None:
        self._starting, self._fails, self._note = True, 0, ""
        self.changed.emit()
        choice, place = self._choice(), films.folder(self._config["video_folder"])
        mark = tr("vid_mark") if self._config["video_mode"] == modes.PROOF else ""

        def work() -> tuple[Target | None, str]:
            target = targets.find(*choice)
            return target, str(films.fresh(place, self._named(target), mark)) if target else ""

        def done(found: tuple[Target | None, str]) -> None:
            target, path = found
            self._starting, self._aim = False, target or self._aim
            if self._closed:
                return
            if target is None:
                self._tell("video-off", tr("vid_app_closed"), "mute", "warn")
            else:
                shoot = self._shoot
                if not (shoot and shoot.fits(target, self._taste(target))):
                    shoot = self._open(target)
                shoot.next = path
                shoot.roll()
            self.changed.emit()

        def fail(error: Exception) -> None:
            self._starting = False
            self._tell("video-off", tr("vid_no_folder", error=explain(error)), "mute", "bad")
            self.changed.emit()

        self._jobs.run(work, done, fail)

    def stop(self) -> None:
        shoot = self._shoot
        if not shoot or not shoot.rolling or shoot.ending:
            return
        if shoot.film or shoot.asked:
            shoot.ending = True
            shoot.camera.stop()
        else:  # передумал раньше, чем камера проснулась
            shoot.next = ""
            self._watch()
        self.changed.emit()

    @Slot()
    def save(self) -> None:
        """Сохраняет последние минуты. Работает и во время съёмки, и сразу после закрытия игры."""
        shoot = next((one for one in (self._shoot, self._old) if one and one.kept >= SHORTEST), None)
        if shoot is None:
            keeping = self._shoot and self._shoot.keep
            self._tell("history", tr("vid_keep_early" if keeping else "vid_keep_wait" if self._config["video_keep"] else "vid_keep_off"),
                       "dim", "info")
            return
        place, name = films.folder(self._config["video_folder"]), self._named(shoot.target)
        mark = tr("vid_mark") if self._config["video_mode"] == modes.PROOF else tr("vid_mark_last")
        seconds = self._config["video_minutes"] * 60
        self._jobs.run(lambda: str(films.fresh(place, name, mark)), lambda path: shoot.camera.save(seconds, path),
                       lambda error: self._tell("video-off", tr("vid_no_folder", error=explain(error)), "mute", "bad"))

    # --- что говорит камера ---------------------------------------------------------------------------------

    def _news(self, shoot: Shoot, what: str, rest: str, data: bytes) -> None:
        words, mine = rest.split(" "), shoot is self._shoot
        if what == "beat":
            self._beat(shoot, words)
        elif what == "loud":
            if mine:
                self._loud = dict(zip(PARTS, map(float, words)))
                self.heard.emit()
        elif what == "picture":
            if mine and self._seen:
                self._keep_picture("view", int(words[1]), int(words[2]), data)
                self._frame += 1
                self.framed.emit()
        elif what == "ready":
            shoot.ready, self._fails = True, 0
            shoot.roll()
            self.changed.emit()
        elif what == "press":
            self._card = rest.partition(" ")[2] if words[0] == "1" else ""
            self.changed.emit()
        elif what == "filming":
            shoot.film, shoot.next = rest, ""
            self._tell("video", tr("vid_started", name=self._named(shoot.target)), "ok")
            self.changed.emit()
        elif what in ("done", "saved"):
            self._written(shoot, what, float(words[0]), int(words[1]))
        elif what == "gone":
            shoot.gone = True
            if not shoot.film:  # иначе камера сначала допишет файл и скажет done
                self._cancel(shoot)
        elif what == "together":
            self._together = rest == "1"
            self.changed.emit()
        elif what == "black":
            self._blind(shoot, rest == "1")
        elif what == "trouble":
            self._trouble(shoot, words[0])
        elif what == "end":
            self._ended(shoot, int(rest))

    def _beat(self, shoot: Shoot, words: list[str]) -> None:
        shoot.length, shoot.size, shoot.kept = float(words[0]), float(words[1]), float(words[4])
        shoot.fps, shoot.skipped = int(words[2]), int(words[3])
        # после обновления 24H2 настоящий полный экран снять нельзя: картинка чёрная или застыла
        frozen = shoot.target.game and shoot.fps < 2 and self._stats.playing and self._stats.fps > LIVE
        shoot.still = shoot.still + 1 if frozen else 0
        if shoot.still == STUCK:
            self._blind(shoot, True)
        elif shoot.black and shoot.fps > LIVE:
            self._blind(shoot, False)
        if shoot is self._shoot:
            self.ticked.emit()

    def _blind(self, shoot: Shoot, on: bool) -> None:
        if shoot.black == on:
            return
        shoot.black = on
        if on and shoot is self._shoot:
            self._tell("video-off", tr("vid_black_hud"), "mute", "warn")
        self.changed.emit()

    def _written(self, shoot: Shoot, what: str, seconds: float, size: int) -> None:
        """Файл готов: вся съёмка или последние минуты."""
        if what == "done":
            shoot.film = ""
            self._cancel(shoot)
        if seconds:
            text = tr("vid_done" if what == "done" else "vid_saved", time=span(seconds), size=human(size))
            self._tell("video" if what == "done" else "history", text, "ok")
        self._fill()

    def _cancel(self, shoot: Shoot) -> None:
        """Файл дописан или так и не начался. Дальше камера нужна, только если просили помнить последние минуты."""
        shoot.next, shoot.asked, shoot.ending = "", False, False
        shoot.length = shoot.size = 0.0
        if shoot is self._shoot:
            if shoot.gone:
                self._drop()
            self._watch()
        self.ticked.emit()
        self.changed.emit()

    def _trouble(self, shoot: Shoot, where: str) -> None:
        if where not in TROUBLES:
            return
        if where == "room" and not shoot.film:
            where = "ring"  # места не хватило ещё до съёмки: на то, чтобы помнить последние минуты
        if where == "open" and not shoot.film:
            self._cancel(shoot)
        self._note = tr(f"vid_err_{where}")
        if where != "mic" or shoot.rolling:
            self._tell("video-off" if where != "mic" else "mic-off", self._note, "mute", "warn")
        self.changed.emit()

    def _ended(self, shoot: Shoot, code: int) -> None:
        """Камера закрылась: сама или потому что мы попросили."""
        if shoot in self._leaving:
            self._leaving.remove(shoot)
        if shoot is self._old:
            self._old = None
        if shoot is not self._shoot:
            return
        self._shoot = None
        self._sounds.film(None)
        if shoot.rolling:
            self._tell("video-off", tr("vid_broke"), "mute", "bad")
            self._fill()
        if code:
            self._fails += 1
            if self._fails >= FAILS and not self._note:
                self._note = tr("vid_err_start")
        self._silence()
        self.changed.emit()

    def _tell(self, icon: str, text: str, tone: str, kind: str = "ok") -> None:
        """Поверх игры короткой надписью, а в открытом окне обычным сообщением."""
        self.say.emit(icon, text, tone)
        self.toast.emit(kind, text)

    # --- страница ---------------------------------------------------------------------------------------------

    @Slot(bool)
    def look(self, on: bool) -> None:
        """Страницу видно: показываем, что в кадре и какой звук слышно."""
        if self._seen == on:
            return
        self._seen, self._fails = on, 0
        if self._shoot:
            self._shoot.camera.look(on)
        if on:
            self.refresh()
        else:
            self.pick(False)
        self._watch()

    @Slot()
    def refresh(self) -> None:
        """Перечитывает папку с видео и узнаёт, кто их сжимает."""
        self._fill()
        if self._card is None:
            self._ask_card()

    def _ask_card(self) -> None:
        def done(found: dict[str, str]) -> None:
            if self._card is None:
                self._card = "" if found.get("card", "-") == "-" else found["card"]
                self.changed.emit()

        if winapi.WINDOWS:
            self._jobs.run(about, done)

    def _keep_picture(self, key: str, wide: int, tall: int, data: bytes) -> None:
        self.album.pictures[key] = QImage(data, wide, tall, wide * 4, QImage.Format.Format_RGB32).copy()

    # --- выбор, что снимать -------------------------------------------------------------------------------------

    @Slot(bool)
    def pick(self, on: bool) -> None:
        """Открыли или закрыли список окон и экранов."""
        if not on:
            self._peek.stop()
            if self._pictures:
                self._pictures.leave()
                self._pictures = None
            return
        self._list_targets()
        if not winapi.WINDOWS:
            return
        self._pictures = Pictures(lambda *news: self._jobs.ui(lambda: self._pictured(*news)))
        self._jobs.run(self._pictures.open)
        self._peek.start()

    def _ask_pictures(self) -> None:
        self._list_targets()

    def _list_targets(self) -> None:
        def look() -> tuple[list, list]:
            known = targets.windows() if winapi.WINDOWS else []
            rows = [(one, path := winapi.process_path(one.pid), targets.title(path) if path else one.title) for one in known]
            return rows, targets.screens() if winapi.WINDOWS else []

        self._jobs.run(look, self._show_targets)

    def _show_targets(self, found: tuple[list, list]) -> None:
        windows, screens = found
        choice, game = self._config["video_target"], self._game.current
        mine = 0  # какое из окон выбрано
        if choice.startswith(APP):
            same = [one for one, path, _ in windows if path.lower() == choice.removeprefix(APP).lower()]
            picked = next((one for one in same if one.handle == self._pinned), None) or targets.largest(same)
            mine = picked.handle if picked else 0
        rows = [{"key": AUTO, "name": tr("vid_auto"), "path": game[1] if game else "",
                 "note": game[2] if game else tr("vid_auto_none"), "chosen": choice == AUTO}]
        rows += [{"key": f"window-{one.handle}", "name": name, "note": one.title, "path": path, "asleep": one.asleep,
                  "chosen": one.handle == mine} for one, path, name in windows]
        self._put(self._apps, rows)
        self._put(self._screens, [{"key": f"screen-{one.screen.rpartition(chr(92))[2]}", "note": f"{one.size[0]}×{one.size[1]}",
                                   "name": tr("vid_screen", n=self._screen_number(one.screen)),
                                   "chosen": choice == SCREEN + one.screen} for one in screens])
        if self._pictures:
            for one, _path, _name in windows:
                if not one.asleep:
                    self._pictures.ask("window", str(one.handle))
            for one in screens:
                self._pictures.ask("screen", one.screen)

    @staticmethod
    def _put(model: DictListModel, rows: list[dict]) -> None:
        """Обновляет карточки, а картинки на них оставляет до прихода новых."""
        shots = {row["key"]: row["shot"] for row in model.rows()}
        model.reset([row | {"shot": shots.get(row["key"], "")} for row in rows])

    def _pictured(self, what: str, rest: str, data: bytes) -> None:
        if what != "picture" or self._pictures is None:
            return
        which, wide, tall, _size = rest.rsplit(" ", 3)
        key = f"window-{which}" if which.isdigit() else f"screen-{which.rpartition(chr(92))[2]}"
        self._keep_picture(key, int(wide), int(tall), data)
        self._frame += 1
        (self._apps if which.isdigit() else self._screens).update(key, shot=f"image://shot/{key}/{self._frame}")

    @Slot(str)
    def choose(self, key: str) -> None:
        """Человек щёлкнул по карточке."""
        kind, _, rest = key.partition("-")
        row = (self._screens if kind == "screen" else self._apps).find(key)
        if row is None:
            return
        self._pinned = int(rest) if kind == "window" else 0
        self.tune("target", AUTO if key == AUTO else APP + row["path"] if kind == "window" else f"{SCREEN}\\\\.\\{rest}")

    # --- настройки ------------------------------------------------------------------------------------------------

    @Slot(str, "QVariant")
    def tune(self, key: str, value) -> None:
        """Человек поменял настройку съёмки. Идущую съёмку не трогаем, новое возьмём со следующей."""
        name = f"video_{key}"
        old = self._config[name]
        value = type(old)(value) if not isinstance(old, (list, dict)) else value
        if value == old:
            return
        self._settings.change(name, value)
        self._note, self._fails = "", 0
        if key == "folder":
            self._fill()
        if key != "target" and self._shoot and self._shoot.rolling:
            self.toast.emit("info", tr("vid_next_time"))
        self._watch()
        self.changed.emit()

    def _gain(self, part: str) -> float:
        return loudness(self._levels[part]) if part in self._config["video_parts"] else 0.0

    @Slot(str, float)
    def setLevel(self, part: str, value: float) -> None:
        self._levels[part] = round(min(2.0, max(0.0, value)), 2)
        self._keep_levels.start()
        self._mix(part)

    @Slot(str, bool)
    def setPart(self, part: str, on: bool) -> None:
        """Писать ли этот звук."""
        now = set(self._config["video_parts"]) | {part} if on else set(self._config["video_parts"]) - {part}
        self._config["video_parts"] = [one for one in PARTS if one in now]
        self._mix(part)

    def _mix(self, part: str) -> None:
        if self._shoot:
            self._shoot.camera.level(part, self._gain(part))
        self.changed.emit()

    @Slot()
    def chooseFolder(self) -> None:
        dialog = QFileDialog()
        dialog.setWindowTitle(tr("vid_folder"))
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly, True)
        dialog.setDirectory(str(films.folder(self._config["video_folder"]).parent))
        dialog.winId()  # создаёт окно, чтобы привязать его к нашему
        dialog.windowHandle().setTransientParent(QGuiApplication.focusWindow())
        if dialog.exec() and dialog.selectedFiles():
            self.tune("folder", os.path.normpath(dialog.selectedFiles()[0]))

    # --- снятое ------------------------------------------------------------------------------------------------------

    def _fill(self) -> None:
        """Перечитывает папку с видео и считает, сколько ещё поместится."""
        place, busy = films.folder(self._config["video_folder"]), self._shoot.film if self._shoot else ""

        def look() -> tuple[list[dict], int]:
            rows, today = [], time.strftime("%Y%m%d")
            for film in films.every(place, busy):
                mark = film.path, film.size, film.when
                if mark not in self._lengths:
                    self._lengths[mark] = films.length(film.path)
                when = time.localtime(film.when)
                rows.append({"key": film.path, "name": film.name, "length": self._lengths[mark], "bytes": float(film.size),
                             "when": time.strftime("%H:%M" if time.strftime("%Y%m%d", when) == today else "%d.%m.%Y %H:%M", when),
                             "shot": f"image://film/{film.when:.0f}/{QUrl.toPercentEncoding(film.path).data().decode()}"})
            at = next((folder for folder in (place, *place.parents) if folder.exists()), None)
            return rows, shutil.disk_usage(at).free if at else 0

        def done(found: tuple[list[dict], int]) -> None:
            rows, self._free = found
            self._films.reset(rows)
            self.changed.emit()

        self._jobs.run(look, done)

    @Slot(str)
    def play(self, path: str) -> None:
        """Открывает в обычном проигрывателе. Через проводник, чтобы он не получил права администратора."""
        if winapi.WINDOWS and os.path.exists(path):
            subprocess.Popen([winapi.explorer_exe(), path])

    @Slot(str)
    def reveal(self, path: str) -> None:
        if winapi.WINDOWS and os.path.exists(path):
            subprocess.Popen(f'"{winapi.explorer_exe()}" /select,"{path}"')

    @Slot()
    def openFolder(self) -> None:
        place = films.folder(self._config["video_folder"])
        if winapi.WINDOWS:
            place.mkdir(parents=True, exist_ok=True)
            subprocess.Popen([winapi.explorer_exe(), str(place)])

    @Slot(str)
    def copy(self, path: str) -> None:
        """Кладёт сам файл в буфер обмена: в Discord и Telegram его потом вставляют через Ctrl+V."""
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(path)])
        QGuiApplication.clipboard().setMimeData(data)
        if winapi.WINDOWS:  # отдаёт буфер самой Windows: так вставить может любая программа, и даже когда Нигими закрыта
            ctypes.windll.ole32.OleFlushClipboard()
        self.toast.emit("ok", tr("vid_copied"))

    @Slot(str)
    def remove(self, path: str) -> None:
        def done(gone: bool) -> None:
            if gone:
                self.toast.emit("ok", tr("vid_removed", name=Path(path).stem))
            self._fill()

        self._jobs.run(lambda: files.recycle(path), done, lambda error: self.toast.emit("bad", explain(error)))

    # --- прочее ---------------------------------------------------------------------------------------------------------

    def relabel(self) -> None:
        self.changed.emit()

    def close(self) -> None:
        """Выход: начатое видео дописываем до конца."""
        self._closed = True
        self._timer.stop()
        self._peek.stop()
        self._config["video_levels"] = dict(self._levels)
        self._sounds.film(None)
        helpers = [one.camera for one in (self._shoot, self._old, *self._leaving) if one] + ([self._pictures] if self._pictures else [])
        for helper in helpers:
            helper.leave()
        for helper in helpers:
            helper.close()

    def _state(self) -> str:
        """film: пишется файл, wait: вот-вот начнётся или закончится, keep: помним последние минуты, off: ничего."""
        shoot = self._shoot
        if self._starting or shoot and (shoot.next or shoot.ending):
            return "wait"
        if shoot and shoot.film:
            return "film"
        return "keep" if shoot and shoot.keep and shoot.ready and not shoot.gone else "off"

    def _goal(self) -> dict:
        """Что в кадре."""
        target = self._shoot.target if self._shoot else self._aim
        choice = self._config["video_target"]
        if target is None:
            path = choice.removeprefix(APP) if choice.startswith(APP) else ""
            return {"name": targets.title(path) if path else tr("vid_auto"), "path": path, "kind": "none" if path else "auto",
                    "size": "", "sound": False}
        return {"name": self._named(target), "path": target.path, "size": f"{target.size[0]}×{target.size[1]}",
                "kind": "game" if target.game else "app" if target.window else "screen", "sound": bool(target.pid)}

    def _sizes(self) -> list[dict]:
        """Какой может быть картинка: как на экране или меньше."""
        size = (self._aim or Target()).size
        heights = [height for height in modes.HEIGHTS if height < size[1] or height == self._config["video_height"]]
        return [{"key": str(height), "text": tr("vid_size_same", size=f"{size[0]}×{size[1]}") if not height
                 else "{}×{}".format(*modes.size_of(height, size))} for height in heights]

    def _hours(self) -> float:
        return max(0.0, self._free - 300 * 1024 ** 2) / self._shot(self._aim).minute / 60 if self._free else 0.0

    def _live(self, name: str) -> float:
        return float(getattr(self._shoot, name)) if self._shoot else 0.0

    state = Property(str, _state, notify=changed)
    goal = Property("QVariantMap", _goal, notify=changed)
    note = Property(str, lambda self: self._note, notify=changed)
    black = Property(bool, lambda self: bool(self._shoot and self._shoot.black), notify=changed)
    known = Property(bool, lambda self: self._card is not None, notify=changed)
    card = Property(str, lambda self: self._card or "", notify=changed)
    minute = Property(float, lambda self: float(self._shot(self._aim).minute), notify=changed)
    hours = Property(float, _hours, notify=changed)
    folder = Property(str, lambda self: str(films.folder(self._config["video_folder"])), notify=changed)
    auto = Property(bool, lambda self: self._config["video_target"] == AUTO, notify=changed)
    mode = Property(str, lambda self: self._config["video_mode"], notify=changed)
    height = Property(int, lambda self: self._config["video_height"], notify=changed)
    sizes = Property("QVariantList", _sizes, notify=changed)
    fps = Property(int, lambda self: self._config["video_fps"], notify=changed)
    quality = Property(str, lambda self: self._config["video_quality"], notify=changed)
    proof = Property(str, lambda self: self._config["video_proof"], notify=changed)
    keep = Property(bool, lambda self: self._config["video_keep"], notify=changed)
    minutes = Property(int, lambda self: self._config["video_minutes"], notify=changed)
    cursor = Property(bool, lambda self: self._config["video_cursor"], notify=changed)
    levels = Property("QVariantMap", lambda self: dict(self._levels), notify=changed)
    parts = Property("QVariantList", lambda self: self._config["video_parts"], notify=changed)
    loud = Property("QVariantMap", lambda self: dict(self._loud), notify=heard)
    together = Property(bool, lambda self: self._together, notify=changed)
    length = Property(float, lambda self: self._live("length"), notify=ticked)
    size = Property(float, lambda self: self._live("size"), notify=ticked)
    kept = Property(float, lambda self: self._live("kept"), notify=ticked)
    live = Property(int, lambda self: int(self._live("fps")), notify=ticked)
    skipped = Property(int, lambda self: int(self._live("skipped")), notify=ticked)
    view = Property(str, lambda self: f"image://shot/view/{self._frame}" if self._shoot and "view" in self.album.pictures else "",
                    notify=framed)
    apps = Property(QObject, lambda self: self._apps, constant=True)
    screens = Property(QObject, lambda self: self._screens, constant=True)
    list = Property(QObject, lambda self: self._films, constant=True)
