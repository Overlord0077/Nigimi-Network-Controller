"""Саундпад на настоящей Windows: микрофон подделывает второй кабель, а слушаем так же, как Discord и игры.

Нужны две вещи, которых на обычном компьютере нет, их ставит сборка: кабель Hi-Fi вместо микрофона
и разрешение записывать звук. Поэтому без NIGIMI_SOUND эти проверки пропускаются.
"""

import array
import ctypes
import math
import os
import random
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ears import Ears, clicks, envelope, pitch, steady, strength

from nigimi.core.journal import Journal
from nigimi.sound import cable, com, devices, library, mixer, wiring
from nigimi.sound.decode import BadSound, Decoder
from nigimi.sound.devices import PLAY, RECORD
from nigimi.sound.player import ME, THEM, Player, even_out
from nigimi.sound.shelf import Shelf
from nigimi.system import registry
from nigimi.ui.bridge.system import undo_entry

pytestmark = pytest.mark.skipif("NIGIMI_SOUND" not in os.environ, reason="нет поддельного микрофона")
SONG = Path(__file__).resolve().parents[1] / "tones" / "Песня #1 100% (тест).mp3"


@pytest.fixture(autouse=True)
def opened():
    with com.apartment():
        yield


def device(flow, words):
    return next(one for one in devices.every(flow) if words in one.name)


class Wide(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("form", mixer.FORMAT), ("valid", ctypes.c_uint16), ("mask", ctypes.c_uint32), ("sub", com.GUID)]


class Policy(devices._Policy):
    change = com.Method(6, ctypes.c_wchar_p, com.POINTER, com.POINTER)


@pytest.fixture(scope="module")
def mic():
    """Куда говорить и откуда это слышно. Вход и выход этого кабеля из коробки работают на разной частоте."""

    def form(bits, kind):
        plain = mixer.FORMAT(0xFFFE, 2, 48000, 48000 * 2 * bits // 8, 2 * bits // 8, bits, 22)
        return Wide(plain, bits, 3, com.GUID.of(f"{{0000000{kind}-0000-0010-8000-00aa00389b71}}"))

    with com.apartment():
        mouth, ear = device(PLAY, "Hi-Fi"), device(RECORD, "Hi-Fi")
        with com.make("{870af99c-171d-4f9e-af0d-e63df40c2bc9}", Policy, "частота") as policy:
            for one in (mouth, ear):
                policy.change(one.ident, ctypes.byref(form(16, 1)), ctypes.byref(form(32, 3)))
        for one in (mouth, ear):
            devices.choose(one.ident)
        time.sleep(1)
        yield mouth.ident, ear.ident


@pytest.fixture(scope="module")
def wire(mic, report):
    """Ставит виртуальный микрофон так же, как это делает кнопка «Настроить»."""
    with com.apartment():
        assert cable.find() is None
        began = time.monotonic()
        found = cable.install()
        report(f"виртуальный микрофон встал за {time.monotonic() - began:.1f} с")
        assert devices.mains(PLAY) == [mic[0]] * 3, "установка забрала себе наушники"
        assert devices.mains(RECORD) == [mic[1]] * 3
        yield found


@pytest.fixture()
def linked(wire, mic, tmp_path):
    journal = Journal()
    voice = wiring.connect(journal, mic[1], wire)
    assert wiring.connected(wire, voice)
    yield voice
    if entry := journal.active(wiring.KIND, wiring.KEY):
        undo_entry(journal, entry)
    voice.close()


def tone(hertz, seconds, level=0.4, rate=48000):
    out = array.array("h")
    for n in range(int(rate * seconds)):
        value = int(32767 * level * math.sin(2 * math.pi * hertz * n / rate))
        out.extend((value, value))
    return out


class Mouth:
    """Человек говорит в микрофон: ровная нота."""

    def __init__(self, ident, hertz=440, level=0.4):
        self.output = mixer.Output(ident)
        self.voice = self.output.voice(48000, 2)
        data = tone(hertz, 1.0, level).tobytes()
        block = (ctypes.c_char * len(data)).from_buffer_copy(data)
        for _ in range(12):
            self.voice.add(block)
        self.voice.start()

    def close(self):
        self.voice.close()
        self.output.close()


def hear(ident, seconds, skip=0.6):
    ears = Ears(ident)
    try:
        ears.hear(skip)
        return ears.hear(seconds)
    finally:
        ears.close()


class Told:
    def __init__(self):
        self.all = []

    def __call__(self, state):
        self.all.append(state)

    def wait(self, test, seconds=6):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            if found := next((one for one in list(self.all) if test(one)), None):
                return found
            time.sleep(0.02)
        raise AssertionError(f"не дождалась: {self.all[-5:]}")


@pytest.fixture()
def player():
    told = Told()
    one = Player(told)
    one.told = told
    yield one
    one.close()


def test_new_microphone_becomes_main(linked, wire, mic):
    assert devices.mains(RECORD) == [wire.exit] * 3
    assert devices.mains(PLAY) == [mic[0]] * 3


def test_voice_goes_through_clean(linked, wire, mic, report):
    linked.order("clean", 0)  # чистая нота для очистки не голос, здесь проверяем саму дорогу
    near, far, box = Ears(mic[1]), Ears(wire.exit), {}

    def listen(name, ears):
        with com.apartment():
            box[name] = ears.hear(6.5)

    threads = [threading.Thread(target=listen, args=pair) for pair in (("near", near), ("far", far))]
    for thread in threads:
        thread.start()
    time.sleep(0.7)
    mouth = Mouth(mic[0])
    for thread in threads:
        thread.join()
    mouth.close()
    near.close()
    far.close()
    starts = [next(n for n, value in enumerate(envelope(box[name])) if value > 0.05) * 10 for name in ("near", "far")]
    # поддельный микрофон спотыкается, когда в него начинают играть. После такого обрыва помощник держит
    # запас побольше, поэтому ровным голос должен быть уже через две секунды
    voice = box["far"][starts[1] * 48 + 96000:][:48000 * 2]
    note, clean = pitch(voice, 380, 500)
    report(f"голос: опоздал на {starts[1] - starts[0]} мс, чистота {clean:.3f}, разрывов {len(clicks(voice, note))}")
    assert starts[1] - starts[0] < 250
    assert abs(note - 440) <= 2 and clean > 0.97
    assert len(clicks(voice, note)) <= 1


class Room(Mouth):
    """Всё, что микрофон слышит, кроме голоса: полсекунды шипит, полсекунды тихо."""

    def __init__(self, ident, samples):
        self.output = mixer.Output(ident)
        self.voice = self.output.voice(48000, 1)
        data = samples.tobytes()
        block = (ctypes.c_char * len(data)).from_buffer_copy(data)
        for _ in range(12):
            self.voice.add(block)
        self.voice.start()


def breath(seconds=1.0, level=0.15):
    chance = random.Random(7)
    size = int(48000 * seconds)
    return array.array("h", (int(32767 * level * chance.uniform(-1, 1) * (n < size // 2)) for n in range(size)))


def keys(seconds=1.0, level=0.5):
    chance = random.Random(8)
    out = array.array("h", bytes(int(48000 * seconds) * 2))
    for start in range(4000, len(out) - 2000, 9000):
        for n in range(400):
            out[start + n] = int(32767 * level * chance.uniform(-1, 1) * math.exp(-n / 60))
    return out


def loudness(samples):
    return math.sqrt(sum(v * v for v in samples) / max(1, len(samples))) / 32767


@pytest.mark.parametrize("noise", [breath, keys])
def test_noise_does_not_reach_others(linked, wire, mic, report, noise):
    room = Room(mic[0], noise())
    try:
        linked.order("clean", 0)
        dirty = loudness(hear(wire.exit, 1.5))
        linked.order("clean", 1)
        clean = loudness(hear(wire.exit, 1.5, skip=1.0))
    finally:
        room.close()
    report(f"{noise.__name__}: было {dirty:.4f}, стало {clean:.4f}")
    assert dirty > 0.004 and clean < dirty / 8


def test_voice_volume_and_hush(linked, wire, mic, report):
    linked.order("clean", 0)
    mouth = Mouth(mic[0], level=0.2)
    levels = []
    for volume, duck in ((1, 1), (1, 0.4), (2, 1), (0, 1)):
        linked.order("volume", volume)
        linked.order("duck", duck)
        levels.append(steady(hear(wire.exit, 0.4, skip=0.8), 440))
    mouth.close()
    report(f"громкость голоса обычная, под звук, вдвое, выключен: {[round(one, 3) for one in levels]}")
    usual = levels[0]
    assert usual > 0.1
    assert levels[1:] == [pytest.approx(usual * 0.4, rel=0.1), pytest.approx(usual * 2, rel=0.1), pytest.approx(0, abs=0.005)]


def test_forgotten_sound_is_harmless(mic):
    """Забытые объекты Python закрывает в любом порядке. Если двигатель закрылся первым, его голосов уже нет."""
    output = mixer.Output(mic[0])
    voice = output.voice(48000, 2)
    output._engine.close()
    voice.close()
    output.close()


def test_nobody_hears_himself(wire, mic):
    """Галочки «Прослушивать» несут голос в наушники. Пока включён саундпад, их нет, потом они как были."""
    devices.listen(wire.exit, True, mic[0])
    devices.listen(mic[1], True, wire.entry)  # след от 3.2.0-beta.1
    journal = Journal()
    voice = wiring.connect(journal, mic[1], wire)
    try:
        assert not devices.listening(wire.exit)[0] and not devices.listening(mic[1])[0]
    finally:
        undo_entry(journal, journal.active(wiring.KIND, wiring.KEY))
        voice.close()
    assert devices.listening(wire.exit) == (True, mic[0]) and not devices.listening(mic[1])[0]
    devices.listen(wire.exit, False)


def test_nothing_quietens_sounds(linked, wire, mic, player, tmp_path, report):
    """Во время звонка Windows глушит остальное, а другие программы убавляют громкость в микшере. Наших звуков это не касается."""
    song = tmp_path / "долгий.wav"
    save_wave(song, tone(620, 12, 0.3))
    found = com.POINTER()
    with devices.Open(wire.entry).side(devices._Sessions) as sessions:
        sessions.session(None, 0, ctypes.byref(found))
    with com.Thing(found.value) as session, session.ask(devices._Share) as share:
        share.set_volume(0.1, None)
        share.set_mute(True, None)
    player.route(ME, mic[0])
    player.volume(ME, 0.0)
    player.route(THEM, wire.entry)
    player.play(str(song), 1.0)
    player.told.wait(lambda one: one.get("playing"))
    before = steady(hear(wire.exit, 0.4), 620)
    call = subprocess.Popen([sys.executable, str(Path(__file__).with_name("call.py")), wire.exit], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True)  # звуки самой звонящей программы Windows не трогает
    assert call.stdout.readline().strip() == "on"
    during = steady(hear(wire.exit, 0.4, skip=2.5), 620)
    call.communicate("", timeout=10)
    report(f"звук до звонка {before:.3f}, во время {during:.3f}")
    assert before == pytest.approx(0.3, rel=0.1) and during == pytest.approx(before, rel=0.1)


def test_sound_goes_where_it_should(linked, wire, mic, player, tmp_path, report):
    long, song = tmp_path / "долгий.wav", 620
    save_wave(long, tone(song, 9, 0.3))
    player.route(THEM, wire.entry)
    player.route(ME, mic[0])
    player.volume(ME, 0.0)
    for turn in ("первый", "второй"):
        began = time.monotonic()
        player.told.all.clear()
        player.play(str(long))
        player.told.wait(lambda one: one.get("playing"))
        report(f"от нажатия до звука, {turn} раз: {1000 * (time.monotonic() - began):.0f} мс")
    # слышат только другие, потом только сам человек
    assert strength(hear(wire.exit, 0.4, skip=0.3), song) > 0.05
    assert strength(hear(mic[1], 0.4, skip=0.1), song) < 0.01
    linked.order("volume", 0)  # иначе звук из «наушников» вернётся в кабель через поддельный микрофон
    player.volume(ME, 1.0)
    player.volume(THEM, 0.0)
    time.sleep(0.5)
    assert strength(hear(mic[1], 0.4, skip=0.1), song) > 0.05
    assert strength(hear(wire.exit, 0.4, skip=0.1), song) < 0.01


def test_player_pause_seek_stop(player, mic):
    song = str(SONG)
    player.route(ME, mic[0])
    player.play(song, 1.0)
    first = player.told.wait(lambda one: one.get("playing") and one["at"] > 0.4)
    assert 1.5 < first["length"] < 3
    player.pause(True)
    held = player.told.wait(lambda one: one.get("paused"))
    time.sleep(0.6)
    player.told.all.clear()
    player.seek(0.2)
    again = player.told.wait(lambda one: one.get("paused"))
    assert again["at"] == pytest.approx(0.2, abs=0.05) and held["at"] > 0.3
    player.pause(False)
    done = player.told.wait(lambda one: one.get("playing") is False)
    assert done["error"] is None and done["path"] == song
    player.told.all.clear()
    player.play(song, 1.0)
    player.told.wait(lambda one: one.get("playing"))
    player.stop()
    player.told.wait(lambda one: one.get("playing") is False, 1)


def test_new_sound_replaces_old(player, mic, tmp_path):
    other = tmp_path / "другой.wav"
    save_wave(other, tone(700, 1.5, 0.3))
    player.route(ME, mic[0])
    player.play(str(SONG), 1.0)
    player.told.wait(lambda one: one.get("playing"))
    player.play(str(other), 1.0)
    player.told.wait(lambda one: one.get("playing") and one["path"] == str(other))
    assert strength(hear(mic[1], 0.4, skip=0.3), 700) > 0.1


def save_wave(path, samples, rate=48000, channels=2):
    with wave.open(str(path), "wb") as file:
        file.setnchannels(channels)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(samples.tobytes())


def test_broken_file_does_not_stop_player(player, mic, tmp_path):
    bad = tmp_path / "битый.mp3"
    bad.write_bytes("это не звук".encode() * 100)
    player.route(ME, mic[0])
    player.play(str(bad))
    assert isinstance(player.told.wait(lambda one: one.get("error"))["error"], BadSound)
    player.play(str(SONG), 1.0)
    player.told.wait(lambda one: one.get("playing"))


def test_quiet_and_loud_become_even(tmp_path):
    quiet, loud = tmp_path / "тихо.wav", tmp_path / "громко.wav"
    save_wave(quiet, tone(300, 2, 0.08))
    save_wave(loud, tone(300, 2, 0.9))
    with Decoder(str(quiet)) as one, Decoder(str(loud)) as two:
        first, second = even_out(one), even_out(two)
    assert first * 0.08 == pytest.approx(second * 0.9, rel=0.1)


def test_scout_finds_and_measures(tmp_path):
    folder = tmp_path / "Мои звуки"
    folder.mkdir()
    save_wave(folder / "гудок.wav", tone(300, 1.0))
    (folder / "сломан.mp3").write_bytes("нет".encode() * 200)
    shelf = Shelf()
    shelf.add_folder(str(folder))

    def measure(path):
        with Decoder(path) as decoder:
            return decoder.length

    # остальные диски сейчас трогать нельзя, как во время игры: свою папку она всё равно смотрит, а обход ещё не закончен
    assert not library.Scout(shelf, measure).run([], lambda: False, lambda: False, lambda _place: None)
    mine = [one for one in Shelf().all() if one.path.startswith(str(folder))]
    assert [library.title(one.path) for one in mine] == ["гудок"]
    assert mine[0].length == pytest.approx(1.0, abs=0.05)


def test_search_waits_for_disk_but_not_for_processor():
    ntdll, thread = ctypes.WinDLL("ntdll"), ctypes.c_void_p(-2)

    def turn():
        disk = ctypes.c_ulong(9)
        assert ntdll.NtQueryInformationThread(thread, library.DISK_TURN, ctypes.byref(disk), 4, None) == 0
        return disk.value, ctypes.windll.kernel32.GetThreadPriority(thread)

    usual = turn()
    with library._in_background():
        assert turn() == (0, usual[1])
    assert turn() == usual


def wait(test, seconds=6.0):
    until = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < until, "не дождалась"
        time.sleep(0.05)


def test_crash_gives_mic_back(wire, mic):
    # программа подключила микрофон и упала: помощник сам возвращает обычный, и человека снова слышно
    code = f"""if 1:
        import os
        from nigimi.core.journal import Journal
        from nigimi.sound import cable, com, devices, wiring
        with com.apartment():
            wiring.connect(Journal(), {mic[1]!r}, cable.find())
            print(devices.main(devices.RECORD), flush=True)
        os._exit(1)"""
    done = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[2], check=False,
                          stdout=subprocess.PIPE, text=True)
    assert done.stdout.strip() == wire.exit
    wait(lambda: devices.mains(RECORD) == [mic[1]] * 3)
    # следующий запуск видит незакрытую запись и закрывает её
    entry = Journal().active(wiring.KIND, wiring.KEY)
    undo_entry(Journal(), entry)
    assert devices.mains(RECORD) == [mic[1]] * 3
    assert Journal().active(wiring.KIND, wiring.KEY) is None


def test_power_cut_gives_mic_back_at_next_login(wire, mic):
    """Свет пропал: основным остался виртуальный микрофон, а Нигими ещё не запустили."""
    journal = Journal()
    voice = wiring.connect(journal, mic[1], wire)
    command = registry.read("HKCU", wiring.ONCE, wiring.NAME)[0]
    assert len(command) <= 260
    subprocess.run(command, check=True, timeout=10)
    assert devices.mains(RECORD) == [wire.exit] * 3  # Нигими уже работает, мешать ей нельзя
    voice.close()
    subprocess.run(command, check=True, timeout=10)
    assert devices.mains(RECORD) == [mic[1]] * 3
    undo_entry(journal, journal.active(wiring.KIND, wiring.KEY))
    assert registry.read("HKCU", wiring.ONCE, wiring.NAME) is None


def test_own_choice_is_respected(wire, mic):
    journal = Journal()
    voice = wiring.connect(journal, mic[1], wire)
    devices.choose(mic[1], (2,))  # человек сам вернул микрофон для связи
    undo_entry(journal, journal.active(wiring.KIND, wiring.KEY))
    voice.close()
    assert devices.mains(RECORD) == [mic[1]] * 3


def test_disabled_microphone_wakes_up(wire):
    devices.enable(wire.exit, False)
    until = time.monotonic() + 5
    while cable.find() and time.monotonic() < until:
        time.sleep(0.1)
    assert cable.find() is None
    assert cable.install().exit == wire.exit


def test_microphone_is_removed(wire, mic, report):
    began = time.monotonic()
    cable.remove()
    report(f"виртуальный микрофон удалился за {time.monotonic() - began:.1f} с")
    assert cable.find() is None
    assert devices.mains(PLAY) == [mic[0]] * 3


# --- вся программа целиком: кнопки те же, что нажимает человек --------------------------------------------


class Desk:
    """Запущенная программа и ожидание того, что должно случиться."""

    def __init__(self, shots):
        from nigimi import app

        self.app, self.shots = app.Program(["--selftest"]), shots
        self.app.config["welcome_done"] = True
        self.told = []
        self.app.app.toast.connect(lambda kind, text: self.told.append((kind, text)))
        self.app.start()
        self.app.show()

    def rest(self, seconds):
        from PySide6.QtCore import QEventLoop, QTimer

        loop = QEventLoop()
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()

    def wait(self, test, seconds=15.0):
        began = time.monotonic()
        while time.monotonic() - began < seconds:
            if test():
                return time.monotonic() - began
            self.rest(0.02)
        mic, sounds = self.app.mic, self.app.sounds
        raise AssertionError(f"не дождалась. {mic.state=} {mic.busy=} {mic.note=} {mic.linked=} {sounds.current=} {self.told}")

    def shot(self, window, name):
        self.rest(0.6)
        if self.shots:
            Path(self.shots).mkdir(exist_ok=True)
            window.grabWindow().save(f"{self.shots}/{name}.png")


@pytest.fixture()
def desk():
    one = Desk(os.environ.get("NIGIMI_SHOTS", ""))
    yield one
    one.app.finish()


def pressed(code):
    from nigimi.system import winapi

    return bool(winapi.user32.GetAsyncKeyState(code) & 0x8000)


def field_of(window, combo):
    """Поле клавиши, где стоит это сочетание."""

    def inside(item):
        yield item
        for child in item.childItems():
            yield from inside(child)

    return next(one for one in inside(window.contentItem())
                if one.property("recording") is False and one.property("value") == combo and one.isVisible())


def click(window, field, left):
    """Щёлкает по полю, отступив столько от правого края. 14: крестик."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    spot = field.mapToScene(field.boundingRect().topRight()).toPoint() + QPoint(-left, int(field.height() / 2))
    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)


def test_whole_program(desk, mic, tmp_path, report):
    from PySide6.QtGui import QGuiApplication

    from nigimi.system import hotkeys, tools

    program, page, sounds = desk.app, desk.app.mic, desk.app.sounds
    folder = tmp_path / "Мои звуки"
    folder.mkdir()
    for n, (name, note) in enumerate((("Барабан", 500), ("Гудок", 620), ("Звонок", 740))):
        save_wave(folder / f"{name}.wav", tone(note, 4, 0.3))
        os.utime(folder / f"{name}.wav", (1_700_000_000 - n * 1000,) * 2)

    # первое открытие: звуки ищутся сами, а микрофон ждёт одну кнопку
    program.app.open("sounds", "list")
    desk.wait(lambda: page.state == "new" and page.mic == mic[1])
    report(f"первый поиск по всему компьютеру: {desk.wait(lambda: not sounds.scanning, 240):.0f} с")
    sounds._shelf.add_folder(str(folder))
    sounds.scan(True)
    report(f"повторный поиск: {desk.wait(lambda: not sounds.scanning, 240):.0f} с, звуков {sounds.known}")
    mine = {library.title(one.path): one.key for one in sounds._shelf.all() if one.path.startswith(str(folder))}
    assert sorted(mine) == ["Барабан", "Гудок", "Звонок"]
    needed = [one for one in sounds._shelf.all() if sounds._shelf.needed(one)]
    report(f"нужных {len(needed)}, лишних {sounds.known - len(needed)}: {[row['path'] for row in sounds.groups if not row['wanted']][:12]}")
    sounds.openFolder(sounds._shelf.get(mine["Гудок"]).group)
    assert len(sounds.rows.rows()) == 3 and sounds.folder == "Мои звуки"
    desk.shot(program.window, "sounds-new")
    page.setup()
    took = desk.wait(lambda: page.state == "on" and page.linked and not page.busy, 90)
    report(f"кнопка «Настроить»: {took:.1f} с")
    wire = cable.find()
    assert devices.mains(RECORD) == [wire.exit] * 3 and devices.mains(PLAY) == [mic[0]] * 3
    mouth = Mouth(mic[0])
    desk.wait(lambda: page.level > 0.1)
    mouth.close()
    sounds.star(mine["Гудок"])
    sounds.setKey(mine["Барабан"], "F9")
    desk.shot(program.window, "sounds-list")

    # крестик у клавиши: настоящий щелчок мышью
    click(program.window, field_of(program.window, "F9"), 14)
    desk.wait(lambda: mine["Барабан"] not in sounds._shelf.keys, 3)
    sounds.setKey(mine["Барабан"], "F9")

    # по очереди, потом один и тот же
    sounds.setSort("name")
    sounds.setRepeat("list")
    sounds.play(mine["Барабан"])
    desk.wait(lambda: sounds.current == mine["Гудок"] and sounds.at > 0.2, 9)
    assert strength(hear(wire.exit, 0.4, skip=0.1), 620) > 0.05
    sounds.setRepeat("one")
    desk.wait(lambda: sounds.at > 3, 6)
    report(f"повтор начался через {desk.wait(lambda: 0 < sounds.at < 1, 4):.2f} с")
    assert sounds.current == mine["Гудок"] and strength(hear(wire.exit, 0.4, skip=0.1), 620) > 0.05
    sounds.setRepeat("list")
    sounds.next()
    desk.wait(lambda: sounds.current == mine["Звонок"] and sounds.at > 0.2, 3)
    sounds.stop()
    desk.wait(lambda: not sounds.current, 3)
    desk.shot(program.window, "sounds-order")
    program.app.open("sounds", "setup")
    desk.shot(program.window, "sounds-setup")

    # дальше как в игре: окна Нигими не видно, всё делают клавиши
    program.config["sound_talk"] = "F8"
    sounds.setMe(0.0)
    program.hide()
    report(f"окно уже спрятано, а Qt считает его главным: {QGuiApplication.focusWindow() is not None}")
    assert sounds._radio == "F8"  # клавиша может прийти раньше, чем Qt узнает, что окно ушло
    desk.wait(lambda: program.app._key_errors == {})
    tools.press(0x78)
    desk.wait(lambda: sounds.current == mine["Барабан"] and sounds.at > 0.2)
    assert pressed(0x77), "рация не зажата"
    assert strength(hear(wire.exit, 0.4, skip=0.1), 500) > 0.05
    tools.press(0x11, 0x12, 0x58)  # Ctrl+Alt+X
    desk.wait(lambda: not sounds.current)
    desk.wait(lambda: not pressed(0x77), 2)
    tools.press(0x11, 0x12, 0x53)  # Ctrl+Alt+S
    desk.wait(lambda: sounds.menuOpen and program.menu.isVisible())
    assert [row["name"] for row in sounds.menuRows] == ["Гудок"]
    desk.shot(program.menu, "sounds-menu")
    tools.press(0x31)
    desk.wait(lambda: sounds.current == mine["Гудок"] and not sounds.menuOpen and not program.menu.isVisible())
    assert strength(hear(wire.exit, 0.4, skip=0.3), 620) > 0.05
    desk.wait(lambda: not sounds.current, 8)
    other = hotkeys.Hotkeys(lambda _name: None)
    assert other.set({"one": "1"}, {"one": hotkeys.ANY}) == {}, "цифры остались заняты"
    other.close()

    # выключили, включили, вышли
    page.setOn(False)
    desk.wait(lambda: page.state == "off" and not page.busy)
    assert devices.mains(RECORD) == [mic[1]] * 3 and not devices.listening(mic[1])[0]
    page.setOn(True)
    report(f"включить снова: {desk.wait(lambda: page.state == 'on' and page.linked and not page.busy):.1f} с")
    program.close()
    assert devices.mains(RECORD) == [mic[1]] * 3
    assert program.config["sound_on"] and cable.find() == wire


def test_next_start_connects_by_itself(mic, tmp_path, report):
    """Настройки остались от прошлого запуска: саундпад включается сам, а «убрать» убирает всё."""
    from nigimi.core.config import Config

    config = Config()
    config["sound_ready"], config["sound_on"], config["sound_mic"] = True, True, mic[1]
    assert cable.find()
    desk = Desk("")
    try:
        page = desk.app.mic
        report(f"подключился при запуске за {desk.wait(lambda: page.state == 'on' and page.linked and not page.busy):.1f} с")
        assert devices.mains(RECORD) == [cable.find().exit] * 3
        page.remove()
        desk.wait(lambda: page.state == "new" and not page.busy, 30)
        assert cable.find() is None and devices.mains(RECORD) == [mic[1]] * 3
    finally:
        desk.app.finish()
