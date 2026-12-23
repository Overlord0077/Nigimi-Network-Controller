"""Страница «Саундпад» без Windows: список, клавиши, меню поверх игры, рация и громкость."""

import os

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QGuiApplication

from nigimi.core import i18n
from nigimi.core.config import Config
from nigimi.sound.library import Found
from nigimi.sound.player import ME, THEM
from nigimi.system import hotkeys
from nigimi.ui.bridge import sounds as page


class Jobs:
    def run(self, job, done=None, _fail=None):
        result = job()
        if done:
            done(result)

    def ui(self, job):
        job()


class Mic(QObject):
    changed = Signal()
    switched = Signal(bool)
    on, entry, ears = True, "кабель", ""
    quiet = False

    def hush(self, playing):
        self.quiet = playing

    def look(self, _on):
        pass


class Game(QObject):
    changed = Signal()
    current, library = None, []


class Player:
    def __init__(self, told):
        self.told, self.did = told, []

    def __getattr__(self, name):
        return lambda *args: self.did.append((name, *args))


class Talk:
    def __init__(self):
        self.did = []

    def press(self, name):
        self.did.append(name)

    def release(self):
        self.did.append("")


@pytest.fixture
def desk(tmp_path, monkeypatch):
    app = QGuiApplication.instance() or QGuiApplication([])
    i18n.use("ru")
    monkeypatch.setattr(page, "Player", Player)
    monkeypatch.setattr(page.keys, "Talk", Talk)
    monkeypatch.setattr(page.screen, "front", lambda: (1, one.front))
    one = page.Sounds(Config(), Jobs(), Mic(), Game())
    one.told, one.said, one.front = [], [], 0  # впереди чужое окно, как в игре
    one.toast.connect(lambda kind, text: one.told.append((kind, text)))
    one.say.connect(lambda _icon, text, _tone: one.said.append(text))

    def put(name, length=3.0, changed=1):
        path = tmp_path / name
        path.write_bytes(b"x")
        found = Found(str(path), 1, changed)
        one._shelf.add(found, length)
        one._fill()
        return str(path).lower()

    one.put = put
    yield one
    app.processEvents()


def names(desk):
    return [row["name"] for row in desk.rows.rows()]


def test_list_views_and_search(desk):
    old, new, song = desk.put("старый.mp3", changed=1), desk.put("Новый Год.mp3", changed=9), desk.put("Песня.mp3", 200.0, 5)
    assert names(desk) == ["Новый Год", "Песня", "старый"]
    desk.star(old)
    assert names(desk)[0] == "старый" and desk.rows.rows()[0]["star"]
    for view, wanted in (("stars", ["старый"]), ("music", ["Песня"]), ("short", ["старый", "Новый Год"])):
        desk.setView(view)
        assert names(desk) == wanted
    desk.setView("all")
    desk.search("  год НОВ ")
    assert names(desk) == ["Новый Год"] and desk.known == 3
    desk.search("")
    desk.hide(new)
    assert names(desk) == ["старый", "Песня"] and song


def test_keys_work_only_while_soundpad_is_on(desk):
    key = desk.put("гудок.mp3")
    desk.setKey(key, "F9")
    own = {"sound_menu": "Ctrl+Alt+S"}
    wanted, alone = desk.keys(own)
    assert wanted == {"sound_menu": "Ctrl+Alt+S", f"sound:{key}": "F9"} and alone[f"sound:{key}"] == hotkeys.HANDY
    desk._mic.on = False
    assert desk.keys(own) == ({}, {})
    other = desk.put("второй.mp3")
    desk.setKey(other, "F9")  # клавиша одна, её забирает новый звук
    assert {row["name"]: row["combo"] for row in desk.rows.rows()} == {"гудок": "", "второй": "F9"}
    desk.show_errors({f"sound:{other}": "занято"})
    assert next(row for row in desk.rows.rows() if row["key"] == other)["wrong"] == "занято"


def test_menu_pages_and_digits(desk):
    desk.openMenu()
    assert desk.said and not desk.menuOpen  # звуков ещё нет, меню показывать нечего
    every = [desk.put(f"звук {n:02}.mp3", changed=100 - n) for n in range(1, 13)]
    desk.setKey(every[0], "Num5")
    desk.openMenu()
    assert [row["digit"] for row in desk.menuRows] == list("123456789") and desk.menuMore
    wanted, alone = desk.keys({})
    assert wanted["pick:3"] == "3" and wanted["pick:3:pad"] == "Num3" and alone["pick:3"] == hotkeys.ANY
    assert wanted["pick:esc"] == "Esc" and "pick:5:pad" not in wanted  # Num5 уже отдана звуку
    for name, combo in wanted.items():
        assert hotkeys.parse(combo, alone[name])
    desk.pressed("pick:0")
    assert [row["name"] for row in desk.menuRows] == ["звук 10", "звук 11", "звук 12"] and not desk.menuMore
    desk.pressed("pick:2:pad")
    assert not desk.menuOpen and desk.title == "звук 11" and desk.said[-1] == "звук 11"
    assert "pick:1" not in desk.keys({})[0]
    for _ in range(3):  # последний лист, дальше меню закрывается
        desk.pressed("sound_menu")
    assert not desk.menuOpen
    desk.openMenu()
    desk.pressed("pick:esc")
    assert not desk.menuOpen and desk.title == "звук 11"


def test_favourites_come_first_in_menu(desk):
    desk.put("просто.mp3")
    song = desk.put("Песня.mp3", 200.0)
    desk.star(song)
    desk.openMenu()
    assert [row["name"] for row in desk.menuRows] == ["Песня"]


def test_second_press_repeats_short_and_stops_music(desk):
    short, song = desk.put("ой.mp3", 2.0), desk.put("Песня.mp3", 200.0)
    for _ in range(2):
        desk.shoot(short)
    assert [what[0] for what in desk._player.did if what[0] in ("play", "stop")] == ["play", "play"]
    desk.shoot(song)
    desk.shoot(song)
    assert desk._player.did[-1] == ("stop",)


def test_radio_key_is_held_while_playing(desk):
    key = desk.put("ой.mp3", 2.0)
    path = desk._shelf.get(key).path
    desk.play(key)
    assert desk._talk.did == [] and desk._player.did[-1][3] == 0.0
    desk.setTalk("N")
    desk._talk.did.clear()
    desk.play(key)
    assert desk._talk.did == ["N"] and desk._player.did[-1][3] == page.TALK_LEAD
    desk.toggle()
    desk.toggle()
    assert desk._talk.did == ["N", "", "N"]
    desk.front = os.getpid()  # впереди сама Нигими: буква попала бы в строку поиска
    desk._talk.did.clear()
    desk.play(key)
    assert desk._talk.did == [] and desk._player.did[-1][3] == 0.0
    desk.front = 0
    desk._told({"playing": False, "path": path, "at": 2.0, "length": 2.0, "paused": False, "error": None})
    assert desk.current == "" and desk._let_go.isActive()
    desk._mic.on = False  # другие нас не слышат: рацию не трогаем
    desk._talk.did.clear()
    desk.play(key)
    assert desk._talk.did == []


def test_volume_keys_change_both(desk):
    desk.setMe(0.95)
    desk.setThem(1.95)
    desk.pressed("sound_up")
    assert (desk.me, desk.them) == (1.0, 2.0)
    desk.pressed("sound_down")
    assert (desk.me, desk.them) == (0.9, 1.9) and "190" in desk.said[-1]
    desk._save_volumes()
    assert Config()["sound_them"] == 1.9
    desk._ready_player()
    assert ("volume", ME, 0.9) in desk._player.did and ("volume", THEM, 1.9) in desk._player.did
    assert ("route", THEM, "кабель") in desk._player.did


def test_missing_file_is_told(desk, tmp_path):
    key = desk.put("ой.mp3")
    (tmp_path / "ой.mp3").unlink()
    desk.play(key)
    assert desk.told[-1][0] == "warn" and desk.current == ""


def test_switching_off_silences(desk):
    key = desk.put("ой.mp3")
    desk.play(key)
    desk.openMenu()
    desk._mic.switched.emit(False)
    assert desk._player.did[-1] == ("stop",) and not desk.menuOpen


def test_voice_gets_quieter_only_while_others_hear_a_sound(desk):
    key, mic = desk.put("песня.mp3", 200.0), desk._mic
    desk.play(key)
    assert mic.quiet
    desk.toggle()
    assert not mic.quiet
    desk.toggle()
    desk.setThem(0)  # звук слышит только сам человек
    assert not mic.quiet
    desk.setThem(1)
    assert mic.quiet
    desk._told({"path": desk._shelf.get(key).path, "playing": False, "error": None})
    assert not mic.quiet
