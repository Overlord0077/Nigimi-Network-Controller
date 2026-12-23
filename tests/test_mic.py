"""Микрофон саундпада без Windows: одна кнопка, выключение, сбои и то, что человек меняет сам."""

import pytest
from PySide6.QtCore import QCoreApplication

from nigimi.core import i18n
from nigimi.core.config import Config
from nigimi.core.journal import Journal
from nigimi.sound import wiring
from nigimi.sound.cable import Cable
from nigimi.sound.devices import PLAY, RECORD
from nigimi.system import winapi
from nigimi.ui.bridge import mic as page


class Jobs:
    def run(self, job, done=None, fail=None):
        try:
            result = job()
        except OSError as error:
            if fail:
                fail(error)
            return
        if done:
            done(result)

    def ui(self, job):
        job()


class One:
    def __init__(self, ident):
        self.ident, self.name = ident, f"Устройство {ident}"


class World:
    """Поддельная Windows: какие есть устройства, что основное и куда идёт голос."""

    def __init__(self, monkeypatch):
        self.mics, self.phones, self.main, self.listens = ["usb", "webcam"], ["ears"], "usb", {}
        self.cable, self.broken, self.deaf = None, None, False
        for place, fakes in ((page.devices, dict(every=self.every, main=self.get_main, alive=lambda i: i in self.mics)),
                             (page.wiring, dict(connect=self.connect, connected=self.connected, disconnect=self.disconnect)),
                             (page.cable, dict(find=lambda: self.cable, install=self.install, remove=self.remove,
                                               is_ours=lambda one: one.ident.startswith("vb")))):
            for name, fake in fakes.items():
                monkeypatch.setattr(place, name, fake)
        monkeypatch.setattr(page.devices, "Watcher", lambda ident, _heard: type("W", (), {"ident": ident, "close": lambda _s: None})())
        monkeypatch.setattr(page.com, "inside", lambda job: job)
        monkeypatch.setattr(winapi, "WINDOWS", True)

    def every(self, flow):
        if self.deaf:
            raise OSError("служба звука молчит")
        ours = [] if self.cable is None else ["vb-in" if flow == PLAY else "vb-out"]
        return [One(ident) for ident in (self.phones if flow == PLAY else self.mics) + ours]

    def get_main(self, flow, _role=0):
        return self.main if flow == RECORD else self.phones[0]

    def install(self):
        if self.broken:
            raise OSError(self.broken)
        self.cable = Cable("vb-in", "vb-out")
        return self.cable

    def remove(self):
        self.cable = None

    def connect(self, journal, mic, wire):
        if not journal.active(wiring.KIND, wiring.KEY):
            journal.open(wiring.KIND, wiring.KEY, {"mic": mic, "record": [self.main]}, cable=wire.exit)
        self.main, self.listens = wire.exit, {mic: wire.entry}

    def connected(self, mic, wire):
        return self.listens.get(mic) == wire.entry and self.main == wire.exit

    def disconnect(self, entry):
        self.main, self.listens = entry["before"]["record"][0], {}


@pytest.fixture
def world(monkeypatch):
    app = QCoreApplication.instance() or QCoreApplication([])
    i18n.use("ru")
    yield World(monkeypatch)
    app.processEvents()


def start(journal=None):
    one = page.Mic(Config(), Jobs(), journal or Journal())
    one.told = []
    one.toast.connect(lambda kind, text: one.told.append((kind, text)))
    one.start()
    return one


def test_one_button_does_everything(world):
    mic = start()
    assert mic.state == ""  # пока страницу не открывали, ничего не трогаем
    mic.look(True)
    assert mic.state == "new" and mic.mic == "usb" and [one["key"] for one in mic.mics] == ["usb", "webcam"]
    mic.setup()
    assert mic.state == "on" and mic.linked and mic.entry == "vb-in" and mic.told[-1][0] == "ok"
    assert world.main == "vb-out" and world.listens == {"usb": "vb-in"}
    assert [one["key"] for one in mic.mics] == ["usb", "webcam"]  # свой виртуальный в списке не нужен
    assert {entry["kind"] for entry in Journal().entries(True)} == {"sound", "cable"}


def test_switch_off_and_exit_give_the_mic_back(world):
    mic = start()
    mic.look(True)
    mic.setup()
    mic.setOn(False)
    assert mic.state == "off" and world.main == "usb" and mic.entry is None and not mic.linked
    assert [entry["kind"] for entry in Journal().entries()] == ["cable"]  # в «Откате» мусора нет
    mic.setOn(True)
    assert mic.state == "on" and world.main == "vb-out"
    mic.close()
    assert world.main == "usb" and Config()["sound_on"]
    again = start()  # следующий запуск подключает сам
    assert again.state == "on" and again.linked and world.main == "vb-out"


def test_failed_setup_explains_and_changes_nothing(world):
    world.broken = "драйвер не встал"
    mic = start()
    mic.look(True)
    mic.setup()
    assert mic.state == "new" and mic.note == "драйвер не встал" and mic.told[-1][0] == "bad" and not mic.busy
    assert world.main == "usb" and not Journal().entries()
    world.broken = None
    mic.setup()
    assert mic.state == "on" and mic.note == ""


def test_crash_is_repaired_on_next_start(world):
    mic = start()
    mic.look(True)
    mic.setup()
    Config()["sound_on"] = False  # упала во время выключения: запись осталась, а микрофон ещё наш
    start()
    assert world.main == "usb" and not Journal().active(wiring.KIND, wiring.KEY)


def test_microphone_is_changed_and_unplugged(world):
    mic = start()
    mic.look(True)
    mic.setup()
    mic.setMic("webcam")
    assert world.listens == {"webcam": "vb-in"} and mic.linked
    world.mics.remove("webcam")
    world.listens = {}
    mic._peek()
    assert mic.lost and not mic.linked and mic.state == "on"
    world.mics.append("webcam")  # воткнули обратно
    mic._peek()
    assert mic.linked and not mic.lost


def test_other_default_is_not_fought(world):
    """Человек сам выбрал в Windows другой микрофон: показываем это, но не спорим."""
    mic = start()
    mic.look(True)
    mic.setup()
    world.main = "webcam"
    mic._peek()
    assert not mic.linked and world.main == "webcam"
    mic.setup()
    assert mic.linked and world.main == "vb-out"


def test_driver_removed_behind_our_back(world):
    mic = start()
    mic.look(True)
    mic.setup()
    world.cable, world.main = None, "usb"
    mic._survey()
    assert mic.state == "new" and mic.told[-1][0] == "warn" and not Config()["sound_on"]


def test_remove_cleans_up(world):
    mic = start()
    mic.look(True)
    mic.setup()
    mic.remove()
    assert mic.state == "new" and world.cable is None and world.main == "usb" and not Journal().entries(True)


def test_silent_sound_service_is_explained(world):
    world.deaf = True
    mic = start()
    mic.look(True)
    assert mic.state == "new" and "Перезапуск звука" in mic.note and mic.mics == []
    world.deaf = False
    mic.look(True)
    assert mic.note == "" and mic.mic == "usb"


def test_revert_on_undo_page_switches_off(world):
    journal = Journal()
    mic = start(journal)
    mic.look(True)
    mic.setup()
    entry = journal.active(wiring.KIND, wiring.KEY)
    world.disconnect(entry)
    journal.close(entry["id"])
    mic.reverted()
    assert mic.state == "off" and not Config()["sound_on"]
