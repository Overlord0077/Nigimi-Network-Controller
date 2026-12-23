"""«Почему лагает»: подробности остаются после игры, прошлую игру можно открыть и скопировать отчёт."""

import pytest
from PySide6.QtCore import QCoreApplication, QObject, Signal

from nigimi.core import i18n
from nigimi.core.config import Config
from nigimi.system.blackbox import GB, REST, Box, Sample
from nigimi.ui.bridge.lag import Lag


class Jobs:
    """Фоновая работа сразу на месте."""

    def run(self, job, done=None, _fail=None):
        result = job()
        if done:
            done(result)


class Stats(QObject):
    changed = Signal()
    froze = Signal(object)
    cpuName, gpuName, ramTotal = "Процессор", "Видеокарта", 16.0

    def __init__(self):
        super().__init__()
        self.moment = 1_000.0
        self.box = Box(lambda: self.moment)

    def follow(self, _pid):
        pass

    def watch(self, _who, _on):
        pass


class Game(QObject):
    changed = Signal()
    current = None


class Desk:
    def __init__(self):
        i18n.use("ru")
        self.stats, self.game = Stats(), Game()
        self.lag = Lag(Config(), Jobs(), self.stats, self.game)
        self.lag._blame_memory = lambda: {"memory": [("Chrome", 2 * GB)]}

    def play(self, name="GTA V", exe=r"D:\Games\GTA5.exe", freezes=1):
        self.stats.moment += 10_000
        self.game.current = (77, exe, name)
        self.game.changed.emit()
        for _ in range(200):
            self.second(Sample(fps=60, low=40, worst=20))
        for _ in range(freezes):
            self.second(Sample(at=self.stats.moment, fps=30, worst=700, ram=96, free=0.4 * GB, vram=60))
            for _ in range(REST):
                self.second(Sample(fps=60, low=40, worst=20))

    def second(self, sample):
        self.stats.moment += 1
        event = self.stats.box.add(sample)
        if event:
            self.stats.froze.emit(event)

    def stop(self):
        self.game.current = None
        self.game.changed.emit()


@pytest.fixture
def desk():
    app = QCoreApplication.instance() or QCoreApplication([])
    yield Desk()
    app.processEvents()


def test_details_stay_after_the_game_and_a_restart(desk):
    desk.play()
    assert desk.lag.shown["now"] and desk.lag.events.count == 1 and desk.lag.sessions.count == 0
    desk.stop()
    for lag in (desk.lag, Desk().lag):
        assert lag.shown["name"] == "GTA V" and not lag.shown["now"]
        assert lag.events.count == 1 and "Chrome" in lag.events.get(0)["blame"]
        assert lag.sessions.get(0)["open"] and lag.sessions.get(0)["why"] == "не хватает памяти"


def test_past_game_opens_and_new_one_takes_over(desk):
    desk.play("GTA V")
    desk.stop()
    desk.play("CS2", r"D:\CS2\cs2.exe", 3)
    desk.stop()
    assert desk.lag.shown["name"] == "CS2" and desk.lag.events.count == 3
    old = desk.lag.sessions.get(1)
    desk.lag.pick(old["key"])
    assert desk.lag.shown["name"] == "GTA V" and [row["open"] for row in desk.lag.sessions.rows()] == [False, True]
    desk.play("Dota 2", r"D:\dota2.exe", 0)
    assert desk.lag.shown["name"] == "Dota 2" and desk.lag.shown["now"] and desk.lag.events.count == 0
    desk.lag.pick(old["key"])
    assert desk.lag.shown["name"] == "GTA V"
    desk.lag.pick("")
    assert desk.lag.shown["now"]


def test_running_game_is_saved_but_not_listed_twice(desk):
    desk.play()
    desk.lag._save_now()
    assert [row.name for row in desk.lag.history.rows] == ["GTA V"] and desk.lag.sessions.count == 0
    # свет выключили: после перезапуска подробности на месте
    assert Desk().lag.events.count == 1
    desk.stop()
    assert desk.lag.sessions.count == 1


def test_switching_off_keeps_what_was_found(desk):
    desk.play()
    desk.lag._config["box"] = False
    desk.lag.set_on()
    assert not desk.lag.playing and desk.lag.shown["name"] == "GTA V" and desk.lag.events.count == 1


def test_report_has_everything_to_find_the_reason(desk):
    assert desk.lag.report() == ""
    desk.play()
    desk.stop()
    text = desk.lag.report()
    for part in ("GTA V", "60 FPS", "Подвисаний: 1", "Процессор, Видеокарта, 16.0 ГБ".replace(".", ","),
                 "Не хватает памяти: занято 96%", "Кадр завис на 700 мс", "Chrome 2,0 ГБ", "Видеопамять 60%"):
        assert part in text, f"{part} нет в:\n{text}"
    assert "\\" not in text  # ни одной папки человека
    assert "Пинг" not in text and "Температура" not in text  # чего не измерили, того не показываем
