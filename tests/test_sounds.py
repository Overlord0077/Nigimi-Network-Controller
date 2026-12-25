"""Страница «Саундпад» без Windows: список, клавиши, меню поверх игры, рация и громкость."""

import os
from types import SimpleNamespace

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
    assert names(desk) == ["Новый Год", "Песня", "старый"] and desk.view == "mine"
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
    assert wanted == {"sound_menu": "Ctrl+Alt+S", f"sound:{key}": "F9"} and not alone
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
        assert hotkeys.parse(combo, alone.get(name, hotkeys.ALONE))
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
    desk._told({"playing": False, "path": path, "at": 2.0, "length": 2.0, "paused": False, "error": None, "ended": True})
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
    desk._told({"path": desk._shelf.get(key).path, "playing": False, "error": None, "ended": True})
    assert not mic.quiet


def test_order_is_chosen_and_remembered(desk):
    for n, name in enumerate(("Трек 10.mp3", "Трек 2.mp3", "ёж.mp3", "Ель.mp3", "zebra.mp3", "Apple.mp3")):
        desk.put(name, length=10.0 - n, changed=n)
    letters = ["Ель", "ёж", "Трек 2", "Трек 10"]
    desk.setSort("name")
    assert names(desk) == [*letters, "Apple", "zebra"]
    desk.setSort("latin")
    assert names(desk) == ["Apple", "zebra", *letters]
    desk.flip()
    assert names(desk) == ["zebra", "Apple", *reversed(letters)] and desk.back
    assert Config()["sound_sort"] == "latin" and Config()["sound_back"]
    desk.setSort("length")
    assert names(desk)[0] == "Apple" and not desk.back
    for one, size in zip(desk._shelf.all(), (5, 9, 1, 2, 3, 4)):
        one.size = size
    desk.setSort("size")
    assert names(desk) == ["Трек 2", "Трек 10", "Apple", "zebra", "Ель", "ёж"]
    desk.setSort("чепуха")
    assert desk.sort == "new"


def test_game_sounds_stay_out_of_the_way(desk, tmp_path):
    """Звуки игры видны только во «Всех» и в «Лишних», а папку можно вернуть одной кнопкой."""
    desk.put("Песня.mp3", 200.0)
    steps = [desk.put(f"шаг {n}.mp3") for n in range(3)]
    for key in steps:
        desk._shelf.get(key).owner = str(tmp_path / "Игра")
    desk._fill()
    seen = {}
    for view in page.VIEWS:
        desk.setView(view)
        seen[view] = len(names(desk))
    assert seen == {"mine": 1, "all": 4, "stars": 0, "short": 0, "music": 1, "extra": 3}
    desk.openMenu()
    assert not desk.menuOpen  # и в меню поверх игры чужих шагов нет
    own, game = desk.groups
    assert (own["count"], own["wanted"], game["name"], game["count"], game["wanted"]) == (1, True, "Игра", 3, False)
    desk.star(steps[0])
    desk.setView("mine")
    assert names(desk) == ["шаг 0", "Песня"]  # избранное нужно всегда
    desk.want(game["key"], True)
    assert len(names(desk)) == 4
    desk.want(own["key"], False)
    assert "Песня" not in names(desk)
    desk.openFolder(own["key"])
    assert names(desk) == ["Песня"] and desk.view == "" and desk.folder == own["name"]
    desk.setView("all")
    assert desk.folder == "" and len(names(desk)) == 4


def end(desk, error=None):
    """Запись доиграла сама."""
    path = desk._shelf.get(desk.current).path
    desk._told({"playing": False, "path": path, "error": error, "ended": error is None})


def three(desk):
    desk.setSort("name")
    return [desk.put(f"{name}.mp3", 200.0) for name in "абв"]


def test_plays_once_repeats_or_goes_on(desk):
    a, b, c = three(desk)
    desk.play(a)
    end(desk)
    assert desk.current == ""
    desk.setRepeat("one")
    desk.play(b)
    end(desk)
    end(desk)
    assert desk.current == b and len([x for x in desk._player.did if x[0] == "play"]) == 4
    desk.setRepeat("list")
    end(desk)
    assert desk.current == c
    end(desk)
    assert desk.current == a  # по кругу
    desk.setSort("name")
    desk.flip()  # порядок сменили на ходу: после «а» теперь снова «в»
    end(desk)
    assert desk.current == c
    desk.stop()
    desk._told({"playing": False, "path": desk._shelf.get(c).path, "error": None, "ended": False})
    assert desk.current == "" and Config()["sound_repeat"] == "list"


def test_next_and_previous(desk, tmp_path):
    a, b, c = three(desk)
    desk.toggle()
    assert desk.current == a  # ничего не играло: начинаем с начала списка
    (tmp_path / "б.mp3").unlink()
    desk.next()
    assert desk.current == c  # файла «б» больше нет
    desk.previous()
    assert desk.current == a
    desk._now["at"] = 50.0
    desk.previous()
    assert desk.current == a and desk._player.did[-1] == ("seek", 0.0) and b


def test_shuffle_plays_everything_before_repeating(desk):
    keys = [desk.put(f"{n}.mp3", 200.0) for n in range(8)]
    desk.setRepeat("mix")
    desk.play(keys[0])
    heard = [keys[0]]
    for _ in range(7):
        end(desk)
        heard.append(desk.current)
    assert sorted(heard) == sorted(keys)
    desk.previous()
    assert desk.current == heard[-2]
    end(desk)
    assert desk.current in keys


def test_key_plays_a_short_sound_once(desk):
    """В игре звук по клавише не должен зациклиться, а за ним начаться весь список."""
    meme, song = desk.put("ой.mp3", 2.0), desk.put("Песня.mp3", 200.0)
    for way in ("one", "list", "mix"):
        desk.setRepeat(way)
        desk.shoot(meme)
        end(desk)
        assert desk.current == ""
    desk.setRepeat("one")
    desk.shoot(song)
    end(desk)
    assert desk.current == song


def test_broken_files_do_not_spin_forever(desk):
    three(desk)
    desk.setRepeat("list")
    desk.toggle()
    for _ in range(page.FAILS):
        assert desk.current
        end(desk, OSError("битый"))
    assert desk.current == "" and len(desk.told) == page.FAILS


def test_file_removed_while_repeating(desk, tmp_path):
    key = desk.put("ой.mp3")
    desk.setRepeat("one")
    desk.play(key)
    (tmp_path / "ой.mp3").unlink()
    end(desk)
    assert desk.current == "" and desk._let_go.isActive()


def test_key_can_be_removed(desk):
    key = desk.put("гудок.mp3")
    desk.setKey(key, "F9")
    desk.setKey(key, "")
    assert desk.rows.rows()[0]["combo"] == "" and f"sound:{key}" not in desk.keys({})[0]


# --- новые звуки ---------------------------------------------------------------------------------

@pytest.fixture
def home(desk, tmp_path, monkeypatch):
    """Папка «Музыка» и поиск, который работает без Windows: каждый файл длится 5 секунд, а «битый» не открывается."""
    folder = tmp_path / "Музыка"
    folder.mkdir()
    monkeypatch.setattr(page, "winapi", SimpleNamespace(WINDOWS=True, may_open=lambda _path: True))
    monkeypatch.setattr(page.com, "inside", lambda job: job)
    monkeypatch.setattr(page.library, "own_folders", lambda: [str(folder)])
    monkeypatch.setattr(page.library, "other_places", lambda _games, _known: ([], []))
    monkeypatch.setattr(page.library, "soundpad", list)
    monkeypatch.setattr(page.library, "BREATH", 0)
    monkeypatch.setattr(page.library, "WET", 0)
    desk._scout._measure = measure = lambda path: 0.0 if "битый" in path else 5.0
    monkeypatch.setattr(page, "measure", measure)
    yield folder
    desk.look(False)


def test_music_is_taken_during_a_game(desk, home, tmp_path):
    desk._game.current = object()
    song = tmp_path / "другая папка" / "Гимн.mp3"
    song.parent.mkdir()
    song.write_bytes(b"x")
    places = []
    desk.arrived.connect(places.append)
    desk.bring([str(song)], asked=True)
    assert names(desk) == ["Гимн"] and desk.rows.rows()[0]["fresh"] and places == [0]
    assert desk.told == [("ok", f"{i18n.tr('snd_added', n=1)}. {i18n.tr('snd_drop_tip')}")]
    desk.bring([str(song)])
    assert names(desk) == ["Гимн"] and desk.told[-1] == ("ok", i18n.tr("snd_added", n=1))  # подсказка одна на всю жизнь


def test_brought_sound_is_seen_whatever_was_on_the_page(desk, home, tmp_path):
    desk.put("старый.mp3")
    (tmp_path / "Гимн.mp3").write_bytes(b"x")
    desk.setView("stars")
    desk.search("кот")
    desk.bring([str(tmp_path / "Гимн.mp3")])
    assert desk.view == "mine" and desk.query == "" and names(desk) == ["Гимн", "старый"]


def test_what_does_not_fit_is_told(desk, home, tmp_path):
    for name in ("битый.mp3", "фото.png", "Гимн.mp3"):
        (tmp_path / name).write_bytes(b"x")
    assert desk.fits([str(tmp_path / "Гимн.mp3")]) and desk.fits([str(home)]) and not desk.fits([str(tmp_path / "фото.png")])
    desk.bring([str(tmp_path / "битый.mp3"), str(tmp_path / "фото.png")])
    assert desk.told[-1][0] == "warn" and names(desk) == []
    desk.bring([str(tmp_path / "битый.mp3"), str(tmp_path / "Гимн.mp3")])
    assert desk.told[-1][0] == "warn" and names(desk) == ["Гимн"]
    desk.bring([str(home)])
    assert desk.told[-1] == ("warn", i18n.tr("snd_folder_none"))


def test_folder_of_the_running_game_is_left_alone(desk, home, monkeypatch):
    monkeypatch.setattr(page.winapi, "may_open", lambda _path: False)
    desk.bring([str(home)])
    assert desk.told == [("info", i18n.tr("snd_game_folder"))] and not desk.scanning


def test_search_during_a_game_says_what_is_left(desk, home):
    (home / "Песня.mp3").write_bytes(b"x")
    desk._game.current = object()
    desk.scan(True)
    assert names(desk) == ["Песня"] and desk.told[-1] == ("ok", f"{i18n.tr('snd_found', n=1)}. {i18n.tr('snd_later')}")
    desk._game.current = None
    desk.scan(True)
    assert desk.told[-1] == ("ok", i18n.tr("snd_found_none"))


def test_downloaded_file_appears_by_itself(desk, home):
    (home / "Песня.mp3").write_bytes(b"x")
    desk.look(True)
    assert names(desk) == ["Песня"] and not desk.rows.rows()[0]["fresh"]  # весь первый список новинкой не считается
    desk._peep()
    assert names(desk) == ["Песня"]
    (home / "Гимн.mp3").write_bytes(b"x")
    os.utime(home, ns=(7, 7))
    desk._peep()
    assert sorted(names(desk)) == ["Гимн", "Песня"] and next(r for r in desk.rows.rows() if r["name"] == "Гимн")["fresh"]
    assert desk._watch.isActive()
    desk.look(False)
    assert not desk._watch.isActive()
