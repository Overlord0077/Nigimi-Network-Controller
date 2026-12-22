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
    """Кусочек Windows: план питания, одно значение реестра и службы обновлений."""
    state = types.SimpleNamespace(plan=BALANCED, bar=None, running={"DoSvc", "BITS"}, broken=False)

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
    monkeypatch.setattr(gamemode, "services", types.SimpleNamespace(
        running=lambda n: n in state.running, start=state.running.add,
        stop=lambda n: state.running.discard(n) or True))
    monkeypatch.setattr(gamemode, "procs", types.SimpleNamespace(by_exe=dict, KNOWN={}, UNTOUCHABLE=set(), FREE=0, LIMIT=1, MUTE=2))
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


def test_errors_speak_the_chosen_language():
    try:
        i18n.use("en")
        assert i18n.explain(OSError("Windows не приняла настройку")) == "Windows refused"
        assert i18n.explain("Access is denied\nдальше") == "Access is denied"
        i18n.use("ru")
        assert i18n.explain(OSError("Windows не приняла настройку")) == "Windows не приняла настройку"
    finally:
        i18n.use("ru")
