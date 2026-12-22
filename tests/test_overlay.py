"""Что лежит поверх экрана: полоска в игре, панель на рабочем столе, ничего поверх кино."""

from types import SimpleNamespace

import pytest

from nigimi.core.config import Config
from nigimi.system import screen, winapi
from nigimi.system.screen import Monitor
from nigimi.ui.bridge import overlay
from nigimi.ui.bridge.link import AGAIN, FIRST, SELDOM, Link
from nigimi.ui.bridge.overlay import DESK, FULL, GAME, Overlay
from nigimi.ui.bridge.settings import Settings

GTA = (100, r"D:\GTA V\GTA5.exe", "GTA V")
CS2 = (200, r"D:\CS\cs2.exe", "Counter-Strike 2")
PATHS = {100: GTA[1], 101: r"D:\GTA V\PlayGTAV.exe", 200: CS2[1], 300: r"C:\Windows\explorer.exe", 400: r"C:\Apps\vlc.exe",
         500: r"C:\Apps\SnippingTool.exe", 600: r"D:\Foo\foo.exe", 700: r"C:\Apps\Nigimi.exe"}


@pytest.fixture()
def desk(monkeypatch):
    """Рабочий стол, на котором меняется только то, что впереди."""
    state = SimpleNamespace(front=300, full=False, game=None, mouse=None)
    monkeypatch.setattr(winapi, "WINDOWS", True)
    monkeypatch.setattr(winapi, "process_path", lambda pid: PATHS.get(pid, ""))
    monkeypatch.setattr(screen, "front", lambda: (state.front, state.front))
    monkeypatch.setattr(screen, "covers", lambda _window: state.full)
    monkeypatch.setattr(screen, "monitor_of", lambda _window: Monitor("one", 0, 0, 1920, 1080, 60))
    monkeypatch.setattr(screen, "size_of", lambda _window: (460, 30))
    monkeypatch.setattr(screen, "pin", lambda *_place: None)
    monkeypatch.setattr(screen, "cursor", lambda: state.mouse)
    config = Config()
    config["mini_visible"] = True
    state.settings = Settings(config)
    state.config = config
    state.overlay = Overlay(config, state.settings, lambda: state.game)
    state.settings.updated.connect(lambda _key: state.overlay.look())

    def see(front, full=False, game=None):
        state.front, state.full, state.game = front, full, game
        state.overlay.look()
        return state.overlay.where, state.overlay.mode

    state.see = see
    yield state
    state.overlay.close()


def test_strip_in_the_game_and_panel_on_the_desktop(desk):
    assert desk.see(300, True) == (DESK, "panel")  # пустой рабочий стол закрывает весь экран, но это не игра
    assert desk.see(700) == (DESK, "panel")
    assert desk.see(100, True, GTA) == (GAME, "strip")
    assert desk.see(101, False, GTA) == (DESK, "panel")  # лаунчер рядом с игрой
    assert desk.see(0, False, GTA) == (DESK, "panel")
    assert desk.see(600, True) == (GAME, "strip")  # игра, которую ещё не узнали
    assert desk.see(400, True) == (FULL, "")  # кино панель не закрывает


def test_screenshot_does_not_bring_the_panel_back(desk):
    """Снимок экрана на миг выходит вперёд игры: полоска остаётся, большая панель не выскакивает."""
    desk.see(100, True, GTA)
    assert desk.see(500, True, GTA) == (GAME, "strip")


def test_auto_finds_a_free_place(desk):
    desk.see(100, True, GTA)
    look = desk.overlay.style
    assert (look.spot, look.column, look.scale) == ("t", False, 1.0)
    desk.see(200, True, CS2)
    assert desk.overlay.style.spot == "tr"


@pytest.mark.parametrize("height,scale", [(720, 0.8), (1080, 1.0), (1440, 1.33), (2160, 1.8)])
def test_size_follows_the_screen(height, scale):
    assert overlay.fitting(height) == scale


def test_old_settings_do_not_spoil_auto(desk):
    """До этого обновления полоску крутили вслепую: старый выбор остаётся, но сначала работает «Авто»."""
    for key, value in (("strip_spot", "tl"), ("strip_column", True), ("strip_scale", 0.8), ("strip_back", 0.36)):
        desk.config[key] = value
    desk.see(100, True, GTA)
    assert desk.overlay.style == overlay.Look("t", False, 1.0, overlay.BACK)


def test_touching_anything_turns_auto_off(desk):
    desk.see(200, True, CS2)
    desk.overlay.tune("scale", 1.3)
    assert not desk.config["strip_auto"] and desk.overlay.style == overlay.Look("tr", False, 1.3, overlay.BACK)
    desk.overlay.tune("spot", "bl")
    desk.see(100, True, GTA)
    assert desk.overlay.style.spot == "bl"
    desk.overlay.setAuto(True)
    assert desk.overlay.style.spot == "t"
    desk.overlay.setAuto(False)
    assert desk.overlay.style == overlay.Look("bl", False, 1.3, overlay.BACK)  # свой вид не потерялся


def test_hotkey_moves_the_strip_in_this_game_only(desk):
    desk.see(200, True, CS2)
    assert desk.overlay.move_on() == "br" and desk.overlay.style.spot == "br" and desk.config["strip_auto"]
    desk.see(100, True, GTA)
    assert desk.overlay.style.spot == "t"
    desk.settings.change("strip_spots", {"gta5.exe": "off"})
    assert desk.overlay.mode == ""
    desk.overlay.setAuto(True)
    assert desk.overlay.mode == "strip"


def test_strip_is_on_the_screen_while_being_set_up(desk):
    assert desk.see(700) == (DESK, "panel")
    desk.overlay.edit(True)
    assert desk.overlay.mode == "strip" and desk.overlay.hertz == 60 and desk.overlay.place(1)
    desk.settings.change("mini_game", "panel")
    assert desk.overlay.mode == "panel"
    desk.settings.change("mini_game", "strip")
    desk.overlay.edit(False)
    assert desk.overlay.mode == "panel"


def test_strip_steps_aside_for_the_mouse(desk):
    desk.see(100, True, GTA)
    desk.overlay.place(1)  # 460 точек по центру сверху: от 730 до 1190, от 8 до 38
    seen = []
    for desk.mouse in (None, (960, 20), (960, 60), (960, 300), (710, 20), (500, 20)):
        desk.overlay._dodge()
        seen.append(desk.overlay.shy)
    assert seen == [False, True, True, False, True, False]
    desk.mouse = (960, 20)
    desk.overlay._dodge()
    desk.see(700)
    assert not desk.overlay.shy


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
