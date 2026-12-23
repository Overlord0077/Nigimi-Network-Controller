"""Чёрный ящик: причины подвисаний, счёт сессии и живой счётчик кадров без Windows."""

import json

import pytest

from nigimi.system import blackbox, fps, winapi
from nigimi.system.blackbox import GB, MB, Box, History, Sample, judge
from nigimi.ui.bridge.stats import Stats


def keys(*samples, repeat=12):
    return [r.key for r in judge(list(samples) * repeat)]


@pytest.mark.parametrize("wanted, sample", [
    ("commit", Sample(commit=98, ram=96, free=0.3 * GB)),
    ("memory", Sample(ram=95, free=0.8 * GB)),
    ("memory", Sample(ram=90, free=1.6 * GB, paging=900)),
    ("vram", Sample(vram=98)),
    ("disk", Sample(disk=99)),
    ("heat", Sample(hot=True, temp=84)),
    ("cpu", Sample(cpu=95, core=100)),
    ("core", Sample(cpu=40, core=99, gpu=60)),
    ("gpu", Sample(gpu=99)),
    ("traffic", Sample(down=6 * MB)),
])
def test_every_shortage_is_named(wanted, sample):
    assert keys(sample)[0] == wanted


def test_healthy_computer_is_not_blamed():
    assert keys(Sample(cpu=55, core=80, gpu=70, temp=70, vram=70, ram=70, disk=10, ping=30, router=1)) == []
    assert judge([]) == []


def test_swapping_is_one_reason_not_two():
    """Память кончилась, диск занят подкачкой: винить диск отдельно нельзя."""
    assert keys(Sample(ram=96, free=0.4 * GB, paging=3000, disk=100)) == ["memory"]


def test_home_network_is_told_from_provider():
    fine, home, away = Sample(ping=30, router=1), Sample(ping=-1, router=-1, loss=25), Sample(ping=-1, router=1, loss=25)
    assert [r.key for r in judge([fine] * 9 + [home] * 3)] == ["router"]
    assert [r.key for r in judge([fine] * 9 + [away] * 3)] == ["loss"]
    # роутер вообще не отвечает на пинг, но интернет в порядке: никто не виноват
    assert judge([Sample(ping=30, router=-1)] * 12) == []
    # сервер игры или узел перед ним отвечает на пинг через раз, а линия чистая: потерь нет
    assert judge([fine, Sample(ping=-1, router=1)] * 6) == []


def test_box_catches_freezes_but_not_loading_or_alt_tab():
    box = Box()
    assert box.add(Sample(worst=900)) is None  # игры ещё нет
    box.begin("GTA V")
    good = Sample(fps=60, low=45, worst=20)
    assert box.add(Sample(fps=20, worst=2000)) is None  # загрузка
    for _ in range(blackbox.LOADING):
        assert box.add(good) is None
    event = box.add(Sample(fps=30, worst=700, ram=96, free=0.4 * GB))
    assert event and event.reasons[0].key == "memory" and not event.asked
    assert box.add(Sample(fps=30, worst=700)) is None  # то же самое подвисание
    for _ in range(blackbox.REST):
        box.add(good)
    box.add(Sample(playing=False, worst=5000))
    assert box.add(Sample(fps=60, worst=5000)) is None  # вернулся из другого окна
    for _ in range(200):
        box.add(good)
    done = box.end()
    assert done.freezes == 1 and done.reason == "memory" and 55 < done.fps <= 60 and 40 < done.low <= 45
    assert box.end() is None


def test_question_uses_last_seconds():
    box = Box()
    box.begin("CS2")
    for _ in range(100):
        box.add(Sample(fps=200, ram=97, free=0.2 * GB))
    for _ in range(20):
        box.add(Sample(fps=100, vram=99))
    event = box.ask()
    assert event.asked and [r.key for r in event.reasons] == ["vram"] and event.fps == 100
    assert box.session.events[0] is event and event.seen["vram"] == 99
    assert Box().ask() is None


def test_short_game_is_kept_only_with_events():
    box = Box()
    box.begin("CS2")
    box.add(Sample(fps=200))
    assert box.end() is None
    box.begin("CS2")
    box.add(Sample(fps=200))
    box.ask()
    assert len(box.end().events) == 1


def played(number, events=1):
    game = blackbox.Session(f"игра {number}", number, "game.exe", 600, 100.0, 80.0, 1, "memory")
    for at in range(events):
        game.note(blackbox.Event(at, False, 700.0, 60.0, [blackbox.Reason("memory", 95, {"share": 95, "free": 5e8})],
                                 {"memory": [("Chrome", 2e9)]}, {"ram": 95}))
    return game


def test_history_survives_restart():
    history = History()
    for number in range(History.KEEP + 5):
        history.add(played(number, 50))
    again = History()
    assert len(again.rows) == History.KEEP and again.rows[0].name == f"игра {History.KEEP + 4}"
    fresh = again.rows[0].events
    assert len(fresh) == blackbox.Session.KEEP and fresh[0].at == 49 and fresh[0].reasons[0].facts["share"] == 95
    assert fresh[0].blame["memory"][0][0] == "Chrome" and fresh[0].seen == {"ram": 95}
    assert again.rows[History.DETAILS - 1].events and not again.rows[History.DETAILS].events
    again._path.write_text("{не json", encoding="utf-8")
    assert History().rows == []


def test_history_reads_old_and_broken_rows():
    history = History()
    history._path.write_text(json.dumps([
        {"name": "GTA V", "started": 5.0, "seconds": 700, "fps": 70.0, "low": 40.0, "freezes": 2, "reason": "gpu"},
        "мусор", {"name": "без начала"}, {"name": "x", "started": 1.0, "events": [{"at": 1}]},
        {"name": "CS2", "started": 4.0, "из будущего": 1}]), encoding="utf-8")
    assert [(row.name, row.events) for row in History().rows] == [("GTA V", []), ("CS2", [])]


def test_running_game_is_one_row():
    """Идущую игру пишут по нескольку раз, а запоздалый снимок не затирает итог."""
    history = History()
    first, last = played(7), played(7, 3)
    first.seconds = 300
    history.add(first)
    history.add(last)
    history.add(first)
    assert [row.seconds for row in history.rows] == [600]


HEAD = "Application,ProcessID,SwapChainAddress,Runtime,msBetweenPresents"


def flow_at(moment):
    return fps.Flow(clock=lambda: moment[0])


def test_live_counter_reads_last_second():
    now = [0.0]
    flow = flow_at(now)
    flow.feed(HEAD)
    assert flow.read().fps < 0
    for _ in range(300):
        flow.feed("game.exe,1,0xA,DXGI,10.0")
    for _ in range(50):
        flow.feed("game.exe,1,0xA,DXGI,20.0")
    flow.feed("game.exe,1,0xB,DXGI,16.0")  # второе окно игры, кадров почти нет
    seen = flow.read()
    assert seen.fps == pytest.approx(50, abs=0.5) and seen.worst == 20.0
    assert flow.read().worst == 0.0  # самый долгий кадр считается заново
    now[0] = 5.0
    assert flow.read().fps < 0  # игра давно не рисует


def test_live_counter_low_and_memory():
    flow = flow_at([0.0])
    flow.feed(HEAD)
    for number in range(10_000):
        flow.feed(f"game.exe,1,0xA,DXGI,{100 if number % 100 == 0 else 5}")
    seen = flow.read()
    assert seen.low == pytest.approx(10, abs=0.5)
    assert sum(flow._chains["0xA"]) <= fps.Flow.KEEP + 100
    flow.feed("мусор")
    flow.feed("game.exe,1,0xA,DXGI,NaN-что-то")


def test_new_game_is_counted_at_once(monkeypatch):
    """Лаунчер передал игру другому процессу: ждать нечего. А упавший счётчик сразу не перезапускаем."""
    made = []

    class Live:
        def __init__(self, pid):
            self.pid, self.alive = pid, True
            made.append(pid)

        def read(self):
            return fps.Now(60.0)

        def stop(self):
            self.alive = False

    monkeypatch.setattr(fps, "Live", Live)
    monkeypatch.setattr(winapi, "WINDOWS", True)
    stats = Stats(None)
    assert stats._count_frames(5).fps == stats._count_frames(6).fps == 60
    assert made == [5, 6]
    stats._live.alive = False
    assert stats._count_frames(6).fps < 0 and made == [5, 6]
    stats.follow(7)
    assert stats._count_frames(7).fps == 60 and made == [5, 6, 7]
