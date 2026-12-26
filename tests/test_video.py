"""Страница «Запись» без Windows и без камеры: режимы, имена файлов, что снимать и пульт."""

import os
import struct
from collections import deque
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QGuiApplication

from nigimi.core import i18n
from nigimi.core.config import Config
from nigimi.sound.player import Player
from nigimi.ui.bridge import video as page
from nigimi.ui.bridge.settings import Settings
from nigimi.video import camera, films, modes, targets
from nigimi.video.targets import Target, Window

FULL_HD = 1920, 1080
GTA = Target(window=11, pid=7, name="GTA V", path=r"D:\g\GTA5.exe", size=FULL_HD, game=True)
DESK = Target(screen=r"\\.\DISPLAY1", size=FULL_HD)


# --- режимы ----------------------------------------------------------------------------------------

def test_proof_is_much_lighter_than_normal():
    usual = modes.normal(0, 60, "good", FULL_HD)
    small, middle, clear = (modes.proof(kind, FULL_HD) for kind in ("small", "middle", "clear"))
    assert small.minute < middle.minute < clear.minute < usual.minute
    assert (small.height, middle.height, clear.height) == (480, 720, 1080)
    assert middle.minute * 5 < 200 * 1024 ** 2  # пять минут для разбора: меньше двухсот мегабайт
    assert small.fps == middle.fps == clear.fps == 60


def test_normal_follows_size_and_speed():
    rate = {(height, fps): modes.normal(height, fps, "good", (3840, 2160)).rate for height in (2160, 1080, 720) for fps in (30, 60, 120)}
    assert rate[2160, 60] > 2 * rate[1080, 60] > 2 * rate[720, 60]
    assert rate[1080, 120] > rate[1080, 60] > rate[1080, 30] > rate[1080, 60] / 2
    assert [modes.normal(1080, 60, one, FULL_HD).calm for one in ("light", "good", "high", "best")] == [26, 23, 20, 17]


def test_unknown_settings_do_not_break_filming():
    assert modes.normal(0, 60, "что-то", FULL_HD) == modes.normal(0, 60, "good", FULL_HD)
    assert modes.proof("что-то", FULL_HD) == modes.proof("middle", FULL_HD)


def test_video_is_never_bigger_than_the_screen():
    assert modes.size_of(1440, FULL_HD) == FULL_HD
    assert modes.size_of(720, FULL_HD) == (1280, 720)
    assert modes.size_of(480, (2560, 1080)) == (1137, 480)
    assert modes.proof("clear", (1280, 720)).rate < modes.proof("clear", FULL_HD).rate


# --- файлы -----------------------------------------------------------------------------------------------

def test_file_name_suits_windows(tmp_path):
    assert films.named('GTA: "V"?', "Откат", 0).startswith("Откат GTA V 1970-01-01 ")
    assert films.named(" . ", now=0).startswith("1970-01-01 ")
    for file, name in (("Откат GTA V 2026-12-26 21-47-03.mp4", "Откат GTA V"), ("Dota 2 2026-12-26 21-47-03 (2).mp4", "Dota 2 (2)"),
                       ("2026-12-26 21-47-03.mp4", "2026-12-26 21-47-03"), ("отпуск 2026.mp4", "отпуск 2026")):
        assert films.Film(file, 1, 0).name == name
    one = films.fresh(tmp_path / "новая", "Dota 2")
    one.write_bytes(b"x")
    two = films.fresh(tmp_path / "новая", "Dota 2")
    assert one != two and one.parent.is_dir()


def test_newest_films_come_first(tmp_path):
    for name, when in (("a.mp4", 100), ("b.MP4", 300), ("c.txt", 400), ("d.mp4", 200), ("пишется.mp4", 500)):
        path = tmp_path / name
        path.write_bytes(b"12345")
        os.utime(path, (when, when))
    (tmp_path / "пустой.mp4").touch()
    assert [film.name for film in films.every(tmp_path, str(tmp_path / "пишется.mp4"))] == ["b", "d", "a"]
    assert films.every(tmp_path / "нет такой") == []


def box(name: bytes, data: bytes = b"", wide: bool = False) -> bytes:
    return struct.pack(">I4sQ", 1, name, len(data) + 16) + data if wide else struct.pack(">I4s", len(data) + 8, name) + data


def test_length_is_read_from_the_file(tmp_path):
    def head(scale, duration):
        return box(b"moov", box(b"mvhd", struct.pack(">IIIII", 0, 0, 0, scale, duration) + bytes(80)))

    path = tmp_path / "a.mp4"
    path.write_bytes(box(b"ftyp", b"isom") + head(1000, 0) + box(b"mdat", bytes(5000), wide=True) + head(1000, 83_500))
    assert films.length(str(path)) == 83.5
    path.write_bytes(box(b"ftyp", b"isom") + box(b"mdat", bytes(50))[:20])
    assert films.length(str(path)) == films.length(str(tmp_path / "нет.mp4")) == 0


# --- что снимать --------------------------------------------------------------------------------------------

@pytest.fixture
def windows(monkeypatch):
    """Окна компьютера: у игры их два, большое и заставка."""
    known = [Window(5, 3, "Чат", (900, 700)), Window(12, 7, "GTA V Launcher", (400, 300)), Window(11, 7, "GTA V", FULL_HD),
             Window(6, 3, "Чат 2", (300, 200))]
    monitor = SimpleNamespace(left=0, top=0, right=2560, bottom=1440, device=r"\\.\DISPLAY1")
    second = SimpleNamespace(left=2560, top=0, right=4480, bottom=1080, device=r"\\.\DISPLAY2")
    monkeypatch.setattr(targets, "windows", lambda: list(known))
    monkeypatch.setattr(targets.winapi, "process_path", lambda pid: {3: r"C:\Chat.exe", 7: GTA.path}[pid])
    monkeypatch.setattr(targets, "title", lambda path: {"c": "Чат", "d": "GTA5"}[path[0].lower()])
    monkeypatch.setattr(targets.screen, "front", lambda: (5, 3))
    monkeypatch.setattr(targets.screen, "monitor_of", lambda window: monitor if window else None)
    monkeypatch.setattr(targets.screen, "monitor_called", lambda name: {"": monitor, monitor.device: monitor, second.device: second}.get(name))
    return known


def test_game_is_found_by_itself(windows):
    playing = 7, GTA.path, "GTA V"
    assert targets.find("auto", playing) == GTA
    assert targets.find("auto", None) == Target(screen=DESK.screen, size=(2560, 1440))  # игры нет: весь экран
    windows[2] = Window(11, 7, "GTA V", (160, 28), asleep=True)  # свернули: берём ту заставку, которую видно
    assert targets.find("auto", playing).window == 12
    del windows[1]
    assert targets.find("auto", playing).size == (2560, 1440)  # вернётся она во весь экран


def test_chosen_program_and_screen(windows):
    chosen = "app:" + r"c:\chat.EXE"
    assert (one := targets.find(chosen, None)).window == 5 and one.name == "Чат" and not one.game
    assert targets.find(chosen, None, pinned=6).window == 6
    assert targets.find("app:" + GTA.path, (7, GTA.path, "GTA V")).game
    del windows[:]
    assert targets.find(chosen, None) is None
    assert targets.find("screen:" + r"\\.\DISPLAY2", (7, GTA.path, "GTA V")) == Target(screen=r"\\.\DISPLAY2", pid=7, size=FULL_HD)
    assert targets.find("screen:" + r"\\.\DISPLAY9", None) is None


# --- слова для камеры ------------------------------------------------------------------------------------------

def test_plan_is_told_in_plain_words():
    words = camera.Plan(window=11, game=True, program=7, height=720, mic="{0.0.1}.{a b}", levels=(1.0, 0.25, 0.0, 2.0)).words()
    assert {"window=11", "game=1", "program=7", "height=720", "cursor=1", "clean=1", "mic={0.0.1}.{a b}", "level_game=1.000",
            "level_desk=0.250", "level_music=0.000", "level_mic=2.000"} <= set(words)
    assert not any(word.startswith(("screen=", "ring=")) for word in words)


# --- музыка из проигрывателя --------------------------------------------------------------------------------------

class Singer:
    def __init__(self):
        self.did = []

    def sing(self, wait, rate, channels, gain, data):
        self.did.append((round(wait, 3), rate, channels, gain, data))

    def hush(self):
        self.did.append("тишина")


def test_music_reaches_the_camera_in_time():
    one, heard, singer = Player.__new__(Player), [0], Singer()
    one._voices = {"me": SimpleNamespace(played=lambda: heard[0], stop=lambda: None, start=lambda: None, close=lambda: None)}
    one._decoder = SimpleNamespace(rate=1000, channels=2, length=9)
    one._coming = deque([(0, 200, b"a"), (200, 400, b"b"), (400, 600, b"c")])
    one._camera, one._gain, one._given, one._queued, one._paused = None, 0.5, 0, 600, False
    one._told, one._path, one._base = lambda _news: None, "", 0.0
    heard[0] = 250
    one._do_film(singer)  # съёмку включили посреди песни
    assert singer.did == [(-0.05, 1000, 2, 0.5, b"b"), (0.15, 1000, 2, 0.5, b"c")]
    one._sing()
    assert len(singer.did) == 2  # второй раз то же самое не отправляем
    one._do_pause(True)
    assert singer.did[2:] == ["тишина"]
    one._do_pause(False)
    assert singer.did[3:] == [(-0.05, 1000, 2, 0.5, b"b"), (0.15, 1000, 2, 0.5, b"c")]
    one._mute()
    assert singer.did[5:] == ["тишина"] and not one._coming and not one._queued


# --- пульт ----------------------------------------------------------------------------------------------------------

class Jobs:
    """Работа выполняется сразу. Если попросить, ждёт: так видно, что будет, пока она ещё идёт."""

    def __init__(self):
        self.wait, self.waiting = False, []

    def run(self, job, done=None, fail=None):
        def work():
            try:
                result = job()
            except OSError as error:
                return fail and fail(error)
            return done and done(result)

        self.waiting.append(work) if self.wait else work()

    def go(self):
        self.wait, waiting, self.waiting = False, self.waiting, []
        for work in waiting:
            work()

    def ui(self, job):
        job()


class Game(QObject):
    changed = Signal()
    current = None


class Camera:
    made = []

    def __init__(self, plan, heard):
        self.plan, self.heard, self.did, self.leaving = plan, heard, [], False
        Camera.made.append(self)

    def __getattr__(self, name):
        return lambda *args: self.did.append((name, *args))

    def leave(self):
        self.leaving = True
        self.did.append(("leave",))

    def tell(self, what, rest="", data=b""):
        self.heard(what, rest, data)

    def names(self):
        return [one[0] for one in self.did if one[0] not in ("look", "open")]


@pytest.fixture
def desk(tmp_path, monkeypatch):
    app = QGuiApplication.instance() or QGuiApplication([])
    i18n.use("ru")
    Camera.made = []
    config = Config()
    config["video_folder"] = str(tmp_path / "видео")
    monkeypatch.setattr(page, "winapi", SimpleNamespace(WINDOWS=True, process_path=lambda pid: {7: GTA.path}.get(pid, "")))
    monkeypatch.setattr(page, "Camera", Camera)
    monkeypatch.setattr(page, "Pictures", lambda heard: SimpleNamespace(open=lambda: None, ask=lambda *a: None, leave=lambda: None))
    monkeypatch.setattr(page, "about", lambda: {"card": "NVIDIA"})
    stats = SimpleNamespace(playing=True, fps=90.0)
    sounds = SimpleNamespace(film=lambda camera: one.music.append(camera))
    game, jobs = Game(), Jobs()
    monkeypatch.setattr(page.targets, "find", lambda choice, playing, pinned=0: one.found)
    one = page.Video(config, Settings(config), jobs, game, stats, sounds)
    one.found, one.music, one.told, one.said, one.jobs, one.game, one.stats = GTA, [], [], [], jobs, game, stats
    one.toast.connect(lambda kind, text: one.told.append((kind, text)))
    one.say.connect(lambda _icon, text, _tone: one.said.append(text))
    yield one
    one._timer.stop()
    app.processEvents()


def last() -> Camera:
    return Camera.made[-1]


def test_key_starts_and_stops_a_film(desk):
    desk.start_up()
    assert desk.state == "off" and not Camera.made  # никто не смотрит и ничего не просил: камера не нужна
    desk.toggle()
    shot = last()
    assert desk.state == "wait" and shot.names() == [] and shot.plan.window == 11 and shot.plan.game
    desk.toggle()  # нажал ещё раз, пока камера просыпалась: передумал
    assert desk.state == "off" and shot.leaving
    desk.toggle()
    shot = last()
    shot.tell("ready", "1920 1080 60")
    start = shot.did[-1]
    assert start[0] == "start" and "GTA V 20" in start[1] and start[1].endswith(".mp4")
    shot.tell("filming", start[1])
    assert desk.state == "film" and desk.said == ["Снимаю: GTA V"]
    shot.tell("beat", "3.5 1048576 60 2 0")
    assert (desk.length, desk.size, desk.live, desk.skipped) == (3.5, 1048576, 60, 2)
    desk.toggle()
    assert desk.state == "wait" and shot.did[-1] == ("stop",)
    desk.toggle()  # второй раз останавливать нечего
    assert shot.names().count("stop") == 1
    shot.tell("done", f"65.2 5242880 {start[1]}")
    assert desk.state == "off" and shot.leaving and desk.length == 0
    assert "1:05" in desk.said[-1] and "5,0 МБ" in desk.said[-1]


def test_stop_before_the_first_frame(desk):
    desk.toggle()
    last().tell("ready", "1920 1080 60")
    desk.toggle()
    assert desk.state == "wait" and last().did[-1] == ("stop",)
    last().tell("done", "0 0 -")
    assert desk.state == "off" and desk.said == []


def test_page_shows_the_picture_and_lets_the_camera_go(desk):
    desk.look(True)
    shot = last()
    assert ("look", True) in shot.did and desk.card == "NVIDIA" and shot.plan.keep == 0 and shot.plan.ring == ""
    shot.tell("ready", "1920 1080 60")
    assert desk.state == "off" and desk.view == ""
    shot.tell("picture", "view 2 1 8", bytes(range(8)))
    assert desk.view == "image://shot/view/1" and desk.album.pictures["view"].width() == 2
    shot.tell("loud", "0.5 0.25 0 1")
    assert desk.loud == {"game": 0.5, "desk": 0.25, "music": 0.0, "mic": 1.0}
    desk.toggle()
    assert len(Camera.made) == 1 and shot.did[-1][0] == "start"  # снимает та же камера, новую не запускаем
    shot.tell("filming", shot.did[-1][1])
    desk.look(False)
    assert not shot.leaving and desk.state == "film"  # ушёл со страницы, съёмка идёт
    shot.tell("done", "5 100 x")
    assert shot.leaving and desk.loud["game"] == 0
    assert desk.music == [shot, None]


def test_last_minutes_are_kept_only_in_a_game(desk):
    desk.found = DESK
    desk.start_up()
    desk.tune("keep", True)
    assert not Camera.made and desk.state == "off"  # рабочий стол весь день не снимаем
    desk.save()
    desk.found = GTA
    desk._check()
    shot = last()
    assert shot.plan.keep == 300 and shot.plan.ring.endswith(".tmp")
    shot.tell("ready", "1920 1080 60")
    assert desk.state == "keep"
    shot.tell("beat", "0 0 60 0 2")
    desk.save()
    assert desk.said == [i18n.tr("vid_keep_wait"), i18n.tr("vid_keep_early")] and "save" not in shot.names()
    shot.tell("beat", "0 0 60 0 120")
    desk.tune("mode", "proof")
    shot = last()
    shot.tell("ready", "1280 720 60")
    shot.tell("beat", "0 0 60 0 120")
    desk.save()
    name, seconds, path = shot.did[-1]
    assert (name, seconds) == ("save", 300) and "Откат GTA V" in path
    shot.tell("saved", "120.4 41943040 x")
    assert "2:00" in desk.said[-1] and desk.state == "keep"
    desk.tune("keep", False)
    assert shot.leaving and desk.state == "off"
    desk.save()
    assert desk.said[-1] == i18n.tr("vid_keep_off")


def test_closed_game_can_still_be_saved(desk):
    desk._config["video_keep"] = True
    desk.start_up()
    shot = last()
    shot.tell("ready", "1920 1080 60")
    shot.tell("beat", "0 0 60 0 200")
    desk.found = DESK
    shot.tell("gone")
    assert desk.state == "off" and not shot.leaving
    desk.save()
    assert shot.did[-1][0] == "save"
    desk._forget(desk._old)
    assert shot.leaving
    desk.save()
    assert desk.said[-1] == i18n.tr("vid_keep_wait")


def test_game_closed_while_filming_keeps_the_film(desk):
    desk.toggle()
    shot = last()
    shot.tell("ready", "1920 1080 60")
    shot.tell("filming", "x.mp4")
    shot.tell("gone")
    assert desk.state == "film"  # камера сейчас сама допишет файл
    shot.tell("done", "9 100 x.mp4")
    assert desk.state == "off" and shot.leaving


def test_new_window_of_the_game_needs_a_new_camera(desk):
    desk.found = Target(window=12, pid=7, name="GTA V", path=GTA.path, size=(400, 300), game=True)
    desk._config["video_keep"] = True
    desk.start_up()
    first = last()
    desk.found = GTA
    desk._check()
    assert first.leaving and last().plan.window == 11
    desk._check()
    assert len(Camera.made) == 2  # всё то же самое: камеру не дёргаем


def test_sliders_change_the_sound_at_once(desk):
    desk.look(True)
    shot = last()
    assert shot.plan.levels == (1.0, 1.0, 1.0, 1.0)
    desk.setLevel("game", 0.5)
    desk.setPart("mic", False)
    desk.setLevel("mic", 0.7)
    desk.setPart("mic", True)
    levels = [one[1:] for one in shot.did if one[0] == "level"]
    assert levels == [("game", 0.25), ("mic", 0.0), ("mic", 0.0), ("mic", pytest.approx(0.49))]
    assert desk.levels["game"] == 0.5 and desk.parts == ["game", "desk", "music", "mic"] and len(Camera.made) == 1


def test_settings_during_a_film_wait_for_the_next_one(desk):
    desk.toggle()
    shot = last()
    shot.tell("ready", "1920 1080 60")
    shot.tell("filming", "x.mp4")
    desk.tune("height", 720)
    assert not shot.leaving and desk.told[-1] == ("info", i18n.tr("vid_next_time"))
    shot.tell("done", "9 100 x.mp4")
    desk.toggle()
    assert last().plan.height == 720 and last() is not shot


def test_black_full_screen_is_noticed(desk):
    desk.toggle()
    shot = last()
    shot.tell("ready", "1920 1080 60")
    shot.tell("filming", "x.mp4")
    for _ in range(page.STUCK):
        assert not desk.black
        shot.tell("beat", "1 1 0 0 0")  # картинка стоит, а игра рисует
    assert desk.black and desk.said[-1] == i18n.tr("vid_black_hud")
    shot.tell("beat", "2 2 60 0 0")
    assert not desk.black
    desk.stats.playing = False  # свернул игру: картинка и должна стоять
    for _ in range(page.STUCK + 1):
        shot.tell("beat", "1 1 0 0 0")
    assert not desk.black


def test_broken_camera_is_not_started_forever(desk):
    desk.look(True)
    for _ in range(page.FAILS):
        last().tell("end", "2")
        desk._check()
    assert len(Camera.made) == page.FAILS and desk.note == i18n.tr("vid_err_start")
    desk.toggle()  # человек просит сам: пробуем ещё раз
    assert len(Camera.made) == page.FAILS + 1


def test_camera_that_died_while_filming_is_told(desk):
    desk.toggle()
    last().tell("ready", "1920 1080 60")
    last().tell("filming", "x.mp4")
    last().tell("end", "2")
    assert desk.state == "off" and ("ok", i18n.tr("vid_broke")) not in desk.told and desk.said[-1] == i18n.tr("vid_broke")


def test_file_that_cannot_be_written(desk):
    desk.toggle()
    last().tell("ready", "1920 1080 60")
    last().tell("trouble", "open 80070005")
    assert desk.state == "off" and desk.note == i18n.tr("vid_err_open") and last().leaving


def test_cards_to_choose_from(desk, monkeypatch):
    monkeypatch.setattr(page.targets, "windows", lambda: [Window(5, 3, "Чат", (900, 700)), Window(11, 7, "GTA V", FULL_HD)])
    monkeypatch.setattr(page.targets, "screens", lambda: [DESK])
    monkeypatch.setattr(page.targets, "title", lambda path: "GTA V")
    desk.game.current = 7, GTA.path, "GTA V"
    desk.pick(True)
    rows = {row["key"]: row for row in desk.apps.rows()}
    assert list(rows) == ["auto", "window-5", "window-11"] and [row["key"] for row in desk.screens.rows()] == ["screen-DISPLAY1"]
    assert rows["auto"]["chosen"] and rows["auto"]["note"] == "GTA V" and rows["window-5"]["name"] == "Чат"
    desk._pictured("picture", r"\\.\DISPLAY1 1 1 4", bytes(4))
    desk._pictured("picture", "11 1 1 4", bytes(4))
    desk._list_targets()  # список перечитали, а картинки остались
    shots = {row["key"]: row["shot"] for row in desk.apps.rows() + desk.screens.rows()}
    assert shots["screen-DISPLAY1"].startswith("image://shot/screen-DISPLAY1/") and shots["window-11"] and not shots["window-5"]
    desk.choose("window-11")
    assert desk._config["video_target"] == "app:" + GTA.path and desk._pinned == 11
    desk._list_targets()
    chosen = [row["key"] for row in desk.apps.rows() if row["chosen"]]
    assert chosen == ["window-11"]
    desk.choose("screen-DISPLAY1")
    assert desk._config["video_target"] == "screen:" + r"\\.\DISPLAY1"
    desk.choose("auto")
    assert desk.auto


def test_films_on_the_page(desk, tmp_path):
    folder = tmp_path / "видео"
    folder.mkdir()
    (folder / "a.mp4").write_bytes(b"12345")
    desk.look(True)
    row = desk.list.get(0)
    assert row["name"] == "a" and row["bytes"] == 5 and row["shot"].startswith("image://film/") and desk.hours > 0


def test_exit_lets_the_film_finish(desk):
    desk.toggle()
    shot = last()
    shot.tell("ready", "1920 1080 60")
    shot.tell("filming", "x.mp4")
    desk.close()
    assert shot.names()[-2:] == ["leave", "close"]
