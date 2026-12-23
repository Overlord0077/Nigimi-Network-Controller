from __future__ import annotations

import threading
import time
from collections.abc import Callable

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ...core import log
from ...core.config import Config
from ...core.i18n import explain, tr
from ...sound import cable, com, devices, wiring
from ...sound.devices import PLAY, RECORD
from ...sound.voice import Voice
from ...system import winapi
from .base import Jobs
from .system import undo_entry

LOG = log.get("mic")
STURDY = 10.0  # помощник прожил дольше: сбой случайный, поднимаем снова
HUSH = 0.4  # такая часть голоса остаётся, пока играет звук


class Mic(QObject):
    """Виртуальный микрофон саундпада: какие есть устройства, подключён ли он и слышно ли нас."""

    changed = Signal()
    tuned = Signal()
    switched = Signal(bool)
    heard = Signal()
    toast = Signal(str, str)

    def __init__(self, config: Config, jobs: Jobs, journal, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config, self._jobs, self._journal = config, jobs, journal
        self._cable: cable.Cable | None = None
        self._mics: list[dict] = []
        self._phones: list[dict] = []
        self._spare = ""  # куда играть, если основные наушники Windows и есть наш микрофон
        self._known = False  # устройства уже прочитаны
        self._deaf = False  # Windows не отвечает про звук
        self._linked = False
        self._busy = ""  # setup, link или remove
        self._note = ""
        self._voice: Voice | None = None
        self._voice_since = 0.0
        self._playing = False
        self._watcher: devices.Watcher | None = None
        self._seen = False
        self._level = 0.0
        self._guard = QTimer(self)
        self._guard.setInterval(15_000)
        self._guard.timeout.connect(self._peek)
        self._loud = config["sound_voice"]
        self._save = QTimer(self)  # ползунок двигают мелкими шагами, записываем, когда его отпустили
        self._save.setSingleShot(True)
        self._save.setInterval(500)
        self._save.timeout.connect(self._keep)

    def _work(self, job, done=None, fail=None) -> None:
        self._jobs.run(com.inside(job), done, fail)

    @property
    def on(self) -> bool:
        return self._config["sound_on"]

    @property
    def entry(self) -> str | None:
        """Сюда играть, чтобы услышали другие. None, пока саундпад выключен."""
        return self._cable.entry if self.on and self._cable else None

    @property
    def ears(self) -> str:
        """Сюда играть, чтобы услышал сам человек. Пусто: основные наушники Windows."""
        chosen = self._config["sound_phones"]
        return chosen if chosen and chosen in {one["key"] for one in self._phones} else self._spare

    # --- что есть -------------------------------------------------------------------------------

    def start(self) -> None:
        """Был включён, подключает снова. Остался след от сбоя, возвращает обычный микрофон."""
        if winapi.WINDOWS and (self.on or self._journal.active(wiring.KIND, wiring.KEY)):
            self._survey()

    def _survey(self) -> None:
        """Перечитывает устройства и смотрит, всё ли подключено."""
        if self._busy:
            return
        mic, voice = self._config["sound_mic"], self._voice

        def look() -> dict:
            found = cable.find()
            mics = [one for one in devices.every(RECORD) if not cable.is_ours(one)]
            phones = [one for one in devices.every(PLAY) if not cable.is_ours(one)]
            idents = [one.ident for one in mics]
            usual = next((ident for role in (2, 0) if (ident := devices.main(RECORD, role)) in idents), "")
            looped = phones and devices.main(PLAY) not in [one.ident for one in phones]
            return {"cable": found, "mics": mics, "phones": phones, "usual": usual or next(iter(idents), ""),
                    "spare": phones[0].ident if looped else "",
                    "linked": bool(found and mic in idents and wiring.connected(found, voice))}

        self._work(look, self._surveyed, self._no_answer)

    def _no_answer(self, error: Exception) -> None:
        """Служба звука выключена или сломалась: человек должен это увидеть, а не ждать."""
        LOG.warning("Звуковые устройства не прочитались: %s", error)
        if not self._busy:
            self._known = self._deaf = True
            self._note = tr("snd_no_audio")
            self.changed.emit()

    def _surveyed(self, found: dict) -> None:
        if self._busy:  # пока смотрели, нажали кнопку: у неё будет свой ответ
            return
        if self._deaf:
            self._deaf, self._note = False, ""
        before = {one["key"] for one in self._mics}
        self._cable, self._linked, self._spare, self._known = found["cable"], found["linked"], found["spare"], True
        self._mics = [{"key": one.ident, "text": one.name} for one in found["mics"]]
        self._phones = [{"key": "", "text": tr("snd_phones_main")},
                        *({"key": one.ident, "text": one.name} for one in found["phones"])]
        if not self._config["sound_mic"]:
            self._config["sound_mic"] = found["usual"]
        if self.on and self._cable is None:  # драйвер удалили мимо нас
            self._config["sound_ready"] = False
            self._turn(False)
            self.toast.emit("warn", tr("snd_lost"))
        elif self.on:
            self._guard.start()
            # микрофон только что подключили (Windows любит сразу сделать его основным) или голос оборвался
            here = {one["key"] for one in self._mics}
            broken = self._voice is not None and not self._voice.running()
            sturdy = time.monotonic() - self._voice_since > STURDY
            if broken and not sturdy:
                self._note = tr("snd_voice_silent")
                self._work(self._parting())
            elif not self._linked and self._config["sound_mic"] in (here if broken else here - before):
                self._link()
        elif self._journal.active(wiring.KIND, wiring.KEY):
            self._work(self._parting())
        self._watch()
        self.changed.emit()

    def _peek(self) -> None:
        """Всё ли на месте. Полный осмотр, только если что-то изменилось."""
        if self._busy or self._cable is None:
            return
        mic, wire, voice = self._config["sound_mic"], self._cable, self._voice
        self._work(lambda: devices.alive(mic) and wiring.connected(wire, voice),
                   lambda fine: None if fine and self._linked else self._survey(), lambda _error: self._survey())

    # --- включение ------------------------------------------------------------------------------

    def _turn(self, on: bool) -> None:
        self._config["sound_on"] = on
        self._guard.start() if on else self._guard.stop()
        self.switched.emit(on)

    def _begin(self, what: str) -> None:
        self._busy, self._note = what, ""
        self.changed.emit()

    def _end(self, linked: bool) -> None:
        self._busy, self._linked = "", linked
        self._watch()
        self.changed.emit()

    def _failed(self, error: Exception) -> None:
        self._busy, self._note = "", explain(error)
        self.toast.emit("bad", self._note)
        self.changed.emit()

    def _link(self, after=None) -> None:
        """Подключает выбранный микрофон."""
        mic, wire, old = self._config["sound_mic"], self._cable, self._voice
        self._voice = None

        def work() -> Voice:
            if old:
                old.close()
            return wiring.connect(self._journal, mic, wire)

        def done(voice: Voice) -> None:
            self._voice, self._voice_since = voice, time.monotonic()
            voice.ended = lambda: self._jobs.ui(self._survey)
            self._tune()
            if after:
                after()
            self._end(True)

        self._begin("link")
        self._work(work, done, self._failed)

    def _tune(self) -> None:
        """Рассказывает помощнику, что делать с голосом."""
        if self._voice:
            self._voice.order("clean", float(self._config["sound_clean"]))
            self._voice.order("volume", self._loud)
            self._voice.order("duck", HUSH if self._playing and self._config["sound_hush"] else 1.0)

    def hush(self, playing: bool) -> None:
        """Другим сейчас играет звук: голос делаем тише, чтобы его не перекрывать."""
        self._playing = playing
        self._tune()

    @Slot(bool)
    def setClean(self, on: bool) -> None:
        self._config["sound_clean"] = on
        self._tuned()

    @Slot(bool)
    def setHush(self, on: bool) -> None:
        self._config["sound_hush"] = on
        self._tuned()

    @Slot(float)
    def setVoice(self, value: float) -> None:
        self._loud = round(min(2.0, max(0.0, value)), 2)
        self._save.start()
        self._tuned()

    def _tuned(self) -> None:
        self._tune()
        self.tuned.emit()

    def _keep(self) -> None:
        self._config["sound_voice"] = self._loud

    @Slot()
    def setup(self) -> None:
        """Та самая одна кнопка: ставит виртуальный микрофон, пускает в него голос и делает основным."""
        if self._busy or not self._config["sound_mic"]:
            return

        def work() -> cable.Cable:
            found = cable.find()
            if found is None:
                found = cable.install()
                self._journal.open("cable", "vb", {})
            return found

        def finish(found: cable.Cable) -> None:
            self._cable = found
            self._link(ready)

        def ready() -> None:
            self._config["sound_ready"] = True
            self._turn(True)
            self.toast.emit("ok", tr("snd_ready"))

        self._begin("setup")
        self._work(work, finish, self._failed)

    @Slot(bool)
    def setOn(self, on: bool) -> None:
        if self._busy or on == self.on:
            return
        if on:
            self.setup()
            return
        self._turn(False)
        self._begin("link")
        self._work(self._parting(), lambda _result: self._end(False), self._failed)

    def _parting(self) -> Callable[[], None]:
        """Работа, после которой обычный микрофон снова основной, а помощник закрыт."""
        entry, voice, self._voice = self._journal.active(wiring.KIND, wiring.KEY), self._voice, None

        def work() -> None:
            try:
                if entry:
                    wiring.disconnect(entry)
                    self._journal.drop(entry["id"])  # человек сам этим управляет, в «Откате» запись не нужна
            finally:
                if voice:
                    voice.close()

        return work

    @Slot()
    def remove(self) -> None:
        """Убирает виртуальный микрофон из Windows совсем."""
        if self._busy:
            return
        self._turn(False)
        self._config["sound_ready"] = False

        part = self._parting()

        def work() -> None:
            part()
            cable.remove()
            if entry := self._journal.active("cable", "vb"):
                self._journal.close(entry["id"])

        def done(_result) -> None:
            self._cable = None
            self.toast.emit("ok", tr("snd_removed"))
            self._end(False)

        self._begin("remove")
        self._work(work, done, self._failed)

    def reverted(self) -> None:
        """На странице «Откат» вернули микрофон или убрали драйвер."""
        if self.on and not self._journal.active(wiring.KIND, wiring.KEY):
            self._turn(False)
            if self._voice:
                self._work(self._parting())
        if self._known:
            self._survey()

    @Slot(str)
    def setMic(self, ident: str) -> None:
        if ident and ident != self._config["sound_mic"] and not self._busy:
            self._config["sound_mic"] = ident
            if self.on and self._cable:
                self._link()
            self.changed.emit()

    @Slot(str)
    def setPhones(self, ident: str) -> None:
        self._config["sound_phones"] = ident
        self.changed.emit()

    # --- слышно ли нас ----------------------------------------------------------------------------

    @Slot(bool)
    def look(self, on: bool) -> None:
        """Пока страницу видно, следим за устройствами и за громкостью."""
        self._seen = on
        if on and winapi.WINDOWS:
            self._survey()
        self._watch()

    def _watch(self) -> None:
        want = self.entry if self._seen else None
        if self._watcher and self._watcher.ident != want:
            self._watcher.close()
            self._watcher = None
            self._hear(0.0)
        if want and self._watcher is None:
            self._watcher = devices.Watcher(want, lambda level: self._jobs.ui(lambda: self._hear(level)))

    def _hear(self, level: float) -> None:
        shown = max(level, self._level * 0.8) if self._watcher else 0.0  # вверх сразу, вниз плавно
        if abs(shown - self._level) > 0.004:
            self._level = shown
            self.heard.emit()

    # --- прочее -------------------------------------------------------------------------------------

    def relabel(self) -> None:
        if self._phones:
            self._phones[0] = {"key": "", "text": tr("snd_phones_main")}
            self.changed.emit()

    def close(self) -> None:
        """Выход из программы: микрофон в Windows снова обычный."""
        self._guard.stop()
        self._keep()
        if self._watcher:
            self._watcher.close()
        if self._voice or self._journal.active(wiring.KIND, wiring.KEY):
            worker = threading.Thread(target=com.inside(self._parting()), name="mic", daemon=True)
            worker.start()
            worker.join(8)

    def _state(self) -> str:
        if not self._known:
            return ""
        if not self._config["sound_ready"] or self._cable is None:
            return "new"
        return "on" if self.on else "off"

    def _lost(self) -> bool:
        return self._known and self._config["sound_mic"] not in {one["key"] for one in self._mics}

    def _wireless(self) -> bool:
        """Микрофон Bluetooth-наушников: пока он включён, сами наушники звучат как телефон."""
        name = next((one["text"] for one in self._mics if one["key"] == self._config["sound_mic"]), "").lower()
        return any(word in name for word in ("hands-free", "bluetooth", "airpods"))

    state = Property(str, _state, notify=changed)
    busy = Property(str, lambda self: self._busy, notify=changed)
    note = Property(str, lambda self: self._note, notify=changed)
    linked = Property(bool, lambda self: self._linked, notify=changed)
    lost = Property(bool, _lost, notify=changed)
    wireless = Property(bool, _wireless, notify=changed)
    mics = Property("QVariantList", lambda self: self._mics, notify=changed)
    phonesList = Property("QVariantList", lambda self: self._phones, notify=changed)
    mic = Property(str, lambda self: self._config["sound_mic"], notify=changed)
    phones = Property(str, lambda self: self._config["sound_phones"], notify=changed)
    clean = Property(bool, lambda self: self._config["sound_clean"], notify=tuned)
    quieter = Property(bool, lambda self: self._config["sound_hush"], notify=tuned)
    voice = Property(float, lambda self: self._loud, notify=tuned)
    level = Property(float, lambda self: self._level, notify=heard)
