"""Игровой режим на поддельной Windows: что он обязан вернуть, а что не имеет права трогать."""

import types

import pytest

from nigimi.core import i18n
from nigimi.core.config import Config
from nigimi.core.journal import Journal
from nigimi.system import gamemode
from nigimi.system.gamemode import GameMode

BALANCED, HIGH, OURS = "balanced", "high", "ours"


@pytest.fixture
def pc(monkeypatch):
    """Кусочек Windows: план питания, одно значение реестра, службы обновлений и фоновые программы."""
    state = types.SimpleNamespace(plan=BALANCED, bar=None, running={"DoSvc", "BITS"}, stubborn=set(), broken=False,
                                  wall=True, fenced=False, keeper=None, apps={}, weight={}, squeezed=[], priority={})

    class Keeper:
        def __init__(self, names):
            self.names, self.woken, state.keeper = names, 0, self

        def close(self):
            state.keeper = None

    def restore(before):
        if state.broken:
            raise OSError("занято")
        state.plan = before["scheme"]

    def boost():
        state.plan = OURS
        return OURS

    monkeypatch.setattr(gamemode, "power", types.SimpleNamespace(
        snapshot=lambda: {"scheme": state.plan, "overlay": ""}, boost=boost, restore=restore, name=str, OVERLAY_BEST="-"))
    monkeypatch.setattr(gamemode, "registry", types.SimpleNamespace(
        DWORD=4, read=lambda *_: state.bar, write=lambda *a: setattr(state, "bar", (a[3], a[4])),
        restore=lambda *a: setattr(state, "bar", a[3] and tuple(a[3]))))
    def close_road(mode):
        state.fenced = state.wall
        mode._fence = types.SimpleNamespace(close=lambda: setattr(state, "fenced", False)) if state.wall else None
        return state.wall

    monkeypatch.setattr(gamemode, "services", types.SimpleNamespace(
        running=lambda n: n in state.running, start=state.running.add, Keeper=Keeper,
        stop=lambda n: n not in state.stubborn and (state.running.discard(n) or True)))
    monkeypatch.setattr(gamemode, "procs", types.SimpleNamespace(
        by_exe=lambda: state.apps, KNOWN={"browser.exe": ("Браузер", 0)}, UNTOUCHABLE=set(), FREE=0, LIMIT=1, MUTE=2,
        calm=lambda pid: state.priority.setdefault(pid, 32) and state.priority.update({pid: 64}) or 32,
        wake=lambda pid, was: state.priority.update({pid: was})))
    monkeypatch.setattr(gamemode, "memory", types.SimpleNamespace(
        VERY_LOW=1, importance=lambda pid: state.weight.setdefault(pid, 5), let_go=state.squeezed.append,
        set_importance=lambda pid, level: state.weight.update({pid: level}) is None))
    monkeypatch.setattr(GameMode, "_close_road", close_road)
    return state


def new_mode() -> GameMode:
    return GameMode(Config(), Journal(), lambda _rules: {}, lambda *_: None)


def test_everything_comes_back(pc):
    mode = new_mode()
    mode.start()
    assert (pc.plan, pc.bar, pc.running) == (OURS, (1, 4), set())
    assert mode.stop() == []
    assert (pc.plan, pc.bar, pc.running) == (BALANCED, None, {"DoSvc", "BITS"})
    assert Journal().active("session", "game") is None


def test_choice_made_during_the_game_stays(pc):
    mode = new_mode()
    mode.start()
    pc.plan, pc.bar = HIGH, (0, 4)  # человек сам сменил план и выключил режим Windows
    assert mode.stop() == []
    assert (pc.plan, pc.bar) == (HIGH, (0, 4))


def test_same_plan_chosen_by_hand_stays_too(pc):
    mode = new_mode()
    mode.start()
    assert mode.original_power()["scheme"] == BALANCED
    mode.keep_power()
    mode.stop()
    assert pc.plan == OURS


def test_switched_off_steps_touch_nothing(pc):
    mode = new_mode()
    for step in GameMode.STEPS:
        mode._config[f"game_{step}"] = False
    mode.start()
    assert (pc.plan, pc.bar, pc.running) == (BALANCED, None, {"DoSvc", "BITS"})
    pc.plan, pc.bar = HIGH, (0, 4)
    pc.running.clear()
    assert mode.stop() == []
    assert (pc.plan, pc.bar, pc.running) == (HIGH, (0, 4), set())


def test_crash_is_repaired_by_the_next_start(pc):
    new_mode().start()
    fresh = new_mode()
    assert fresh.recover() and not fresh.recover()
    assert (pc.plan, pc.bar, pc.running) == (BALANCED, None, {"DoSvc", "BITS"})


def test_failed_recovery_does_not_lose_the_original(pc):
    """После сбоя план не вернулся, а человек снова включил режим: исходный план не должен затереться."""
    new_mode().start()
    pc.broken = True
    mode = new_mode()
    assert mode.recover()
    mode.start()
    assert Journal().active("session", "game")["before"]["power"]["scheme"] == BALANCED
    pc.broken = False
    assert mode.stop() == []
    assert pc.plan == BALANCED and pc.running == {"DoSvc", "BITS"}


def test_updates_stay_without_internet_until_the_end(pc):
    mode = new_mode()
    mode.start()
    assert pc.fenced and not pc.running
    assert pc.keeper.names == gamemode.UPDATE_SERVICES  # поднимет их сама Windows, сторож остановит снова
    pc.keeper.woken = 2
    assert mode.woken == 2
    mode.stop()
    assert not pc.fenced and pc.keeper is None and mode.woken == 0
    assert pc.running == {"DoSvc", "BITS"}


def test_updates_are_stopped_even_without_the_wall(pc):
    seen = {}
    pc.wall = False
    mode = GameMode(Config(), Journal(), lambda _rules: {}, lambda step, state, text: seen.setdefault(step, []).append(state))
    mode.start()
    assert not pc.running and seen["updates"][-1] == gamemode.OK and pc.keeper
    mode.stop()
    assert pc.keeper is None and pc.running == {"DoSvc", "BITS"}


def test_service_that_refused_to_stop_is_not_hidden(pc):
    i18n.use("ru")
    pc.stubborn, seen = {"BITS"}, {}
    GameMode(Config(), Journal(), lambda _rules: {}, lambda *step: seen.__setitem__(step[0], step[1:])).start()
    assert seen["updates"] == (gamemode.OK, i18n.tr("step_updates_part", n=1, all=2))


def test_background_gives_memory_and_takes_it_back(pc):
    pc.apps = {"browser.exe": [10, 11], "game.exe": [99]}
    mode = new_mode()
    mode.start()
    assert pc.weight == {10: 1, 11: 1} and pc.squeezed == [10, 11] and pc.priority == {10: 64, 11: 64}
    pc.apps["browser.exe"].append(12)
    mode.keep()
    mode.keep()
    assert pc.weight[12] == 1 and pc.squeezed == [10, 11, 12]
    mode.stop()
    assert pc.weight == {10: 5, 11: 5, 12: 5} and pc.priority == {10: 32, 11: 32, 12: 32}


def test_crash_gives_memory_back_only_to_the_same_program(pc):
    pc.apps = {"browser.exe": [10, 11]}
    new_mode().start()
    pc.apps = {"browser.exe": [10], "game.exe": [11]}  # номер 11 после сбоя достался другой программе
    assert new_mode().recover()
    assert pc.weight == {10: 5, 11: 1}


def test_errors_speak_the_chosen_language():
    try:
        i18n.use("en")
        assert i18n.explain(OSError("Windows не приняла настройку")) == "Windows refused"
        assert i18n.explain("Access is denied\nдальше") == "Access is denied"
        i18n.use("ru")
        assert i18n.explain(OSError("Windows не приняла настройку")) == "Windows не приняла настройку"
    finally:
        i18n.use("ru")
