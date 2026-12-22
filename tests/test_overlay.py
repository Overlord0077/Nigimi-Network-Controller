"""Мини-панель: одна и та же на рабочем столе, в игре и в настройках. Поверх кино её нет."""

import json
from types import SimpleNamespace

import pytest

from nigimi.core.config import Config
from nigimi.system import screen, winapi
from nigimi.system.screen import Box, Monitor
from nigimi.ui.bridge import overlay
from nigimi.ui.bridge.link import AGAIN, FIRST, SELDOM, Link
from nigimi.ui.bridge.overlay import DESK, FULL, GAME, Look, Overlay, Place
from nigimi.ui.bridge.settings import Settings

GTA = (100, r"D:\GTA V\GTA5.exe", "GTA V")
CS2 = (200, r"D:\CS\cs2.exe", "Counter-Strike 2")
PATHS = {100: GTA[1], 101: r"D:\GTA V\PlayGTAV.exe", 200: CS2[1], 300: r"C:\Windows\explorer.exe", 400: r"C:\Apps\vlc.exe",
         500: r"C:\Apps\SnippingTool.exe", 600: r"D:\Foo\foo.exe", 700: r"C:\Apps\Nigimi.exe"}
ONE = Monitor("one", 0, 0, 1920, 1080, 60, Box(0, 0, 1920, 1032))
TWO = Monitor("two", 1920, 0, 3840, 1080, 144, Box(1920, 0, 3840, 1032))
SIZE = 460, 30


@pytest.fixture()
def desk(monkeypatch):
    """Рабочий стол, на котором меняется только то, что впереди."""
    state = SimpleNamespace(front=300, full=False, game=None, mouse=None, at=None, on=ONE, lifted=False)
    monkeypatch.setattr(winapi, "WINDOWS", True)
    monkeypatch.setattr(winapi, "process_path", lambda pid: PATHS.get(pid, ""))
    monkeypatch.setattr(screen, "front", lambda: (state.front, state.front))
    monkeypatch.setattr(screen, "covers", lambda _window: state.full)
    monkeypatch.setattr(screen, "monitor_of", lambda _window: state.on)
    monkeypatch.setattr(screen, "monitor_called", lambda name: {"two": TWO}.get(name, ONE))
    monkeypatch.setattr(screen, "size_of", lambda _window: SIZE)
    monkeypatch.setattr(screen, "area_of", lambda _window: Box(*state.at, state.at[0] + SIZE[0], state.at[1] + SIZE[1]))
    monkeypatch.setattr(screen, "pin", lambda _window, x, y, lift: vars(state).update(at=(x, y), lifted=lift))
    monkeypatch.setattr(screen, "cursor", lambda: state.mouse)
    config = Config()
    config["mini_visible"] = True
    state.settings = Settings(config)
    state.config = config
    state.overlay = Overlay(config, state.settings, lambda: state.game)

    def look():
        state.overlay.look()
        if state.overlay.shown:
            state.overlay.place(1)

    def see(front, full=False, game=None):
        state.front, state.full, state.game = front, full, game
        look()
        return state.overlay.where, state.overlay.shown

    def drop(x, y):
        state.at = x, y
        state.overlay.settle(1)

    state.settings.updated.connect(lambda _key: look())
    state.see, state.drop = see, drop
    yield state
    state.overlay.close()


def test_one_panel_everywhere(desk):
    """Что выбрано в настройках, то и на рабочем столе, и в игре: ни другого вида, ни другого места."""
    for key, value in (("look", "column"), ("scale", 0.95), ("back", 0.36), ("spot", "tl")):
        desk.overlay.tune(key, value)
    mine, seen = Look(Place("tl"), "column", 0.95, 0.36), []
    for front, full, game, where in ((300, True, None, DESK), (700, False, None, DESK), (100, True, GTA, GAME),
                                     (101, False, GTA, DESK), (200, True, CS2, GAME), (600, True, None, GAME)):
        assert desk.see(front, full, game) == (where, True)
        assert desk.overlay.style == mine
        seen.append(desk.at)
        assert desk.lifted == (where == GAME)  # на столе не лезет поверх открытых меню
    assert set(seen) == {(4, 4)}
    assert desk.see(400, True) == (FULL, False)  # кино она не закрывает


def test_when_to_show(desk):
    for when, on_desk, in_game in (("always", True, True), ("game", False, True), ("desk", True, False)):
        desk.settings.change("mini_when", when)
        assert desk.see(300)[1] is on_desk and desk.see(100, True, GTA)[1] is in_game
    desk.settings.change("mini_when", "game")
    desk.see(700)
    desk.overlay.edit(True)  # настраивает и сразу видит, даже если обычно она только в игре
    assert desk.overlay.shown
    desk.overlay.edit(False)
    assert not desk.overlay.shown


def test_dragged_panel_stays_there_in_the_game(desk):
    desk.see(300, True)
    assert desk.overlay.auto
    desk.drop(100, 400)
    assert not desk.overlay.auto and desk.config["strip_spot"] == "tl:96:396" and desk.at == (100, 400)
    assert desk.overlay.spot == "" and desk.overlay.style.kind == "row"
    desk.see(100, True, GTA)
    assert desk.at == (100, 400)
    mark = desk.overlay.mark
    assert (round(mark.x() * 1920), round(mark.y() * 1080), round(mark.width() * 1920)) == (100, 400, 460)


def test_dropped_near_a_place_it_sticks(desk):
    desk.see(300)
    desk.drop(1920 - 460 - 12, 1032 - 30 - 10)
    assert desk.config["strip_spot"] == "br" and desk.at == (1456, 998)  # над панелью задач
    desk.see(100, True, GTA)
    assert desk.at == (1456, 1046)  # в игре панели задач нет, угол настоящий


def test_dragged_to_another_monitor(desk):
    desk.see(300)
    desk.on = TWO
    desk.drop(3000, 300)
    assert desk.config["strip_screen"] == "two" and desk.at == (3000, 300)
    desk.see(700)
    assert desk.at == (3000, 300) and desk.overlay.hertz == 144


def test_never_leaves_the_screen(desk):
    desk.overlay.tune("spot", "tr:900:-300")
    desk.see(300)
    assert desk.at == (1460, 0)


def test_held_panel_is_not_pulled_back(desk):
    desk.see(300)
    desk.overlay.hold(True)
    assert desk.overlay.held
    desk.drop(700, 500)
    assert not desk.overlay.held


@pytest.mark.parametrize("text,place", [("tl", Place("tl")), ("br:-12:40", Place("br", -12, 40)), ("off", Place("off")),
                                        ("t:1", Place("t", 1)), ("t:x:y", Place("t")), ("t:1:2:3", Place("t")), ("", None), (5, None)])
def test_place_is_read_back(text, place):
    assert Place.read(text) == place
    if place and place.dy:
        assert str(place) == text


def test_screenshot_changes_nothing(desk):
    """Снимок экрана на миг выходит вперёд игры."""
    desk.see(100, True, GTA)
    assert desk.see(500, True, GTA) == (GAME, True)


def test_minimised_game_keeps_its_monitor(desk):
    desk.on = TWO
    desk.see(100, True, GTA)
    assert desk.see(300, True, GTA) == (DESK, True) and desk.overlay.hertz == 144
    desk.see(300, True)
    assert desk.overlay.hertz == 60


def test_auto_finds_a_free_place(desk):
    desk.see(100, True, GTA)
    assert desk.overlay.style == Look(Place("t"), "row", 1.0, overlay.BACK)
    desk.see(200, True, CS2)
    assert desk.overlay.style.place == Place("tr")


@pytest.mark.parametrize("height,scale", [(720, 0.8), (1080, 1.0), (1440, 1.33), (2160, 1.8)])
def test_size_follows_the_screen(height, scale):
    assert overlay.fitting(height) == scale


def test_touching_anything_turns_auto_off(desk):
    desk.see(200, True, CS2)
    desk.overlay.tune("scale", 1.3)
    assert not desk.config["strip_auto"] and desk.overlay.style == Look(Place("tr"), "row", 1.3, overlay.BACK)
    desk.overlay.tune("spot", "bl")
    desk.see(100, True, GTA)
    assert desk.overlay.style.place == Place("bl")
    desk.overlay.setAuto(True)
    assert desk.overlay.style.place == Place("t")
    desk.overlay.setAuto(False)
    assert desk.overlay.style == Look(Place("bl"), "row", 1.3, overlay.BACK)  # свой вид не потерялся


def test_hotkey_in_a_game_moves_it_there_only(desk):
    desk.see(200, True, CS2)
    assert desk.overlay.move_on() == "br" and desk.overlay.style.place.spot == "br" and desk.config["strip_auto"]
    desk.see(100, True, GTA)
    assert desk.overlay.style.place.spot == "t"
    desk.settings.change("strip_spots", {"gta5.exe": "off"})
    assert not desk.overlay.shown
    desk.see(700, False, GTA)
    desk.overlay.edit(True)  # в настройках видно и ту, что спрятали клавишей
    assert desk.overlay.shown
    desk.overlay.tune("spot", "b")
    desk.overlay.edit(False)
    desk.see(100, True, GTA)
    assert desk.overlay.shown and desk.overlay.style.place.spot == "b"


def test_hotkey_on_the_desktop_goes_round_and_hides(desk):
    desk.see(300, True)
    seen = [desk.overlay.move_on() for _ in range(5)]
    assert seen == ["tr", "br", "b", "bl", "off"]
    assert not desk.config["mini_visible"] and desk.config["strip_spot"] == "tl"


def test_mouse_makes_it_transparent_in_the_game_only(desk):
    desk.see(100, True, GTA)  # 460 точек по центру сверху: от 730 до 1190, от 4 до 34
    seen = []
    for desk.mouse in (None, (960, 20), (960, 56), (960, 300), (710, 20), (500, 20)):
        desk.overlay._dodge()
        seen.append(desk.overlay.shy)
    assert seen == [False, True, True, False, True, False] and not desk.overlay.loose
    desk.mouse = (960, 20)
    desk.overlay._dodge()
    desk.see(700)
    assert not desk.overlay.shy and desk.overlay.loose


OLD = {"mini_visible": True, "mini_pos": [535, 12], "mini_opacity": 0.7, "mini_game": "strip", "strip_auto": False, "strip_spot": "tl",
       "strip_spots": {}, "strip_fps": "game", "strip_column": False, "strip_scale": 0.95, "strip_back": 0.36}


@pytest.mark.parametrize("change,look,when", [
    ({}, Look(Place("tl"), "row", 0.95, 0.36), "always"),
    ({"strip_column": True}, Look(Place("tl"), "column", 0.95, 0.36), "always"),
    ({"mini_game": "panel", "strip_auto": True}, Look(Place("tl"), "card", 0.95, 0.7), "always"),
    ({"mini_game": "off"}, Look(Place("tl"), "row", 0.95, 0.36), "desk")])
def test_old_settings_become_one_panel(change, look, when):
    path = Config()._path
    path.write_text(json.dumps(OLD | change), encoding="utf-8")
    config = Config()
    panel = Overlay(config, Settings(config), lambda: None)
    assert panel.style == look and config["mini_when"] == when and config["strip_fps"] == "game"
    config["mini_look"] = "column"
    assert Config()["mini_look"] == "column"  # второй раз ничего не переводится


def test_server_search_gets_calmer(monkeypatch):
    """Игра без сети: сервер ищем всё реже, а не каждые двадцать секунд до конца игры."""
    waits = []

    class Jobs:
        @staticmethod
        def run(_job, done, _fail):
            done(None)

    signal = SimpleNamespace(connect=lambda _slot: None)
    game = SimpleNamespace(changed=signal, current=GTA)
    stats = SimpleNamespace(pings=SimpleNamespace(aim=lambda *_a: None))
    link = Link(Jobs, stats, game)
    monkeypatch.setattr(link, "_timer", SimpleNamespace(start=waits.append, stop=lambda: None))
    link.on_game()
    for _ in range(5):
        link._find()
    assert waits == [FIRST, 2 * FIRST, 4 * FIRST, 8 * FIRST, SELDOM, SELDOM]
    link._server = "1.2.3.4"
    link._find()
    assert waits[-1] == AGAIN
