"""Сторож служб: останавливает проснувшуюся сразу, но не устраивает с Windows бесконечный спор."""

import time

import pytest

from nigimi.system import services


@pytest.fixture
def pc(monkeypatch):
    awake, asked = set(), []

    def nudge(name):
        if name not in awake:
            return False
        asked.append((name, time.monotonic()))
        awake.discard(name)
        return True

    monkeypatch.setattr(services, "nudge", nudge)
    monkeypatch.setattr(services.Keeper, "PAUSE", 0.4)
    return awake, asked


def wait_for(ready) -> bool:
    until = time.monotonic() + 3
    while time.monotonic() < until and not ready():
        time.sleep(0.005)
    return ready()


def test_service_is_stopped_at_once(pc):
    awake, asked = pc
    keeper = services.Keeper(("BITS", "DoSvc"))
    try:
        time.sleep(0.05)
        awake.add("BITS")
        began = time.monotonic()
        keeper._bell.set()  # так звонит сообщение Windows
        assert wait_for(lambda: asked) and asked[0][1] - began < 0.2
        assert keeper.woken == 1 and not awake
    finally:
        keeper.close()
    awake.add("BITS")
    time.sleep(0.5)
    assert awake == {"BITS"}  # после игры сторож никого не трогает


def test_stubborn_service_is_not_chased_forever(pc):
    """Первые попытки пресекаем сразу, а если службу будят без остановки, перестаём спорить каждый миг."""
    awake, asked = pc
    keeper = services.Keeper(("BITS",))
    try:
        until = time.monotonic() + 1.4
        while time.monotonic() < until:
            awake.add("BITS")
            keeper._bell.set()
            time.sleep(0.01)
    finally:
        keeper.close()
    quick, later = asked[:services.Keeper.QUICK], asked[services.Keeper.QUICK:]
    assert quick[-1][1] - quick[0][1] < 0.3
    assert 2 <= len(later) <= 4 and all(b[1] - a[1] >= 0.3 for a, b in zip(later, later[1:]))


def test_silent_windows_is_not_a_problem(pc):
    """Сообщений о службах может не быть: тогда хватает осмотра раз в несколько секунд."""
    awake, asked = pc
    keeper = services.Keeper(("DoSvc",))
    try:
        awake.add("DoSvc")
        assert wait_for(lambda: asked)
    finally:
        keeper.close()
