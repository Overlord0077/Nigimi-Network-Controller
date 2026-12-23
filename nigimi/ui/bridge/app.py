from __future__ import annotations

import os
import subprocess
import threading
import time

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog

from ... import REPO, __version__
from ...core import log, paths
from ...core.i18n import explain, tr
from ...system import autostart, hotkeys, update, winapi
from .base import Jobs

LOG = log.get("app")
PAGES = ("dashboard", "game", "sounds", "profiles", "check", "network", "tweaks", "files", "tools", "rollback", "settings")


def _tab(page: str, notify: Signal) -> Property:
    """Открытая вкладка страницы. Помнится, пока программа работает."""
    def write(self, key: str) -> None:
        if self._tabs[page] != key:
            self._tabs[page] = key
            self.pageChanged.emit()

    return Property(str, lambda self: self._tabs[page], write, notify=notify)


class App(QObject):
    """Общее состояние окна: страница, чем занята программа, сообщения, обновления."""

    changed = Signal()
    pageChanged = Signal()
    toast = Signal(str, str)
    hideWanted = Signal()
    showWanted = Signal()
    quitWanted = Signal()
    miniWanted = Signal()
    keysPaused = Signal(bool)

    def __init__(self, jobs: Jobs, game, net, settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._game, self._net, self._settings = game, net, settings
        self._autostart_busy = False
        self._key_errors: dict[str, str] = {}
        self._page = "dashboard"
        self._tabs = {"settings": "main", "game": "mode", "network": "programs", "tools": "tools", "files": "clean", "check": "check",
                      "sounds": "list"}
        self._update = update.Release()
        self._step, self._part = "", 0  # что сейчас с обновлением: "", "load", "install"
        self._state = ("idle", "", "")
        for source in (game, net):
            source.changed.connect(lambda: self.refresh())
        game.changed.connect(lambda: self.changed.emit() if self._step else None)  # обновление ждёт конца игры
        self.refresh()
        self._daily = QTimer(self)
        self._daily.setInterval(12 * 3600 * 1000)
        self._daily.timeout.connect(self.checkUpdate)

    def refresh(self, force: bool = False) -> None:
        rules, muted = self._net.ruleCount, self._net.muteCount
        if self._game.active:
            state = ("game", tr("state_game"), self._game.gameName or tr("core_manual"))
        elif muted:
            state = ("mute", tr("state_mute"), tr("state_programs", n=rules))
        elif rules:
            state = ("limit", tr("state_limit"), tr("state_programs", n=rules))
        else:
            state = ("idle", tr("state_idle"), tr("state_idle_text"))
        if force or state != self._state:
            self._state = state
            self.changed.emit()

    def _set_page(self, page: str) -> None:
        if page in PAGES and page != self._page:
            self._page = page
            self.pageChanged.emit()

    @Slot(str, str)
    def open(self, page: str, tab: str = "") -> None:
        """Открывает страницу сразу на нужной вкладке."""
        if tab and page in self._tabs:
            self._tabs[page] = tab
        self._page = page if page in PAGES else self._page
        self.pageChanged.emit()

    @Slot(str)
    def copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self.toast.emit("ok", tr("copied"))

    @Slot()
    def hide(self) -> None:
        self.hideWanted.emit()

    @Slot()
    def show(self) -> None:
        self.showWanted.emit()

    @Slot()
    def quit(self) -> None:
        self.quitWanted.emit()

    @Slot()
    def toggleMini(self) -> None:
        self.miniWanted.emit()

    def auto_update(self, on: bool) -> None:
        if on:
            self._daily.start()
            QTimer.singleShot(8000, self.checkUpdate)
        else:
            self._daily.stop()

    @Slot()
    @Slot(bool)
    def checkUpdate(self, loud: bool = False) -> None:
        def finish(found: update.Release) -> None:
            if self._step:
                return
            self._update = found
            self.changed.emit()
            if loud:
                self.toast.emit("info" if found.version else "ok",
                                tr("update_chip", v=found.version) if found.version else tr("update_none"))

        def fail(_error: Exception) -> None:
            if loud:
                self.toast.emit("warn", tr("update_fail"))

        self._jobs.run(update.newest, finish, fail)

    @Slot()
    def getUpdate(self) -> None:
        """Одна кнопка: скачать, проверить, поставить. Не с чем сверить файл, значит только показываем страницу."""
        if self._step:
            return
        if not paths.FROZEN or not self._update.ready:
            self.openUrl(self._update.page or f"https://github.com/{REPO}/releases")
            return
        self._step, self._part = "load", 0
        self.changed.emit()
        # отдельный поток, а не общая очередь: её при выходе ждут до конца
        threading.Thread(target=self._get, args=(self._update,), name="update", daemon=True).start()

    def _get(self, release: update.Release) -> None:
        def playing() -> bool:
            return self._game.current is not None

        def show(step: str, part: int = 0) -> None:
            def apply() -> None:
                self._step, self._part = step, part
                self.changed.emit()

            self._jobs.ui(apply)

        try:
            setup = update.fetch(release, lambda part: show("load", part), playing)
            show("install")
            while playing():  # окно установщика вылезло бы поверх игры
                time.sleep(1)
            code = update.install(setup)
            # обычно установщик закрывает нас раньше, чем закончит сам
            raise OSError(tr("update_code", code=code))
        except Exception as exc:  # noqa: BLE001
            LOG.exception("Обновление не удалось")
            show("")
            self._jobs.ui(lambda exc=exc: self.toast.emit("bad", tr("update_error", error=explain(exc))))

    def _update_text(self) -> str:
        if not self._step:
            return tr("update_go", v=self._update.version) if self._update.version else ""
        if self._game.current:
            return tr("update_wait")
        return tr("update_load", n=self._part) if self._step == "load" else tr("update_install")

    def greet(self) -> None:
        """Первый запуск после обновления одной кнопкой."""
        self.toast.emit("ok", tr("update_done", v=__version__))

    def tidy(self) -> None:
        if not self._step:
            self._jobs.run(update.tidy)

    @Slot(str)
    def openUrl(self, url: str) -> None:
        """Открывает ссылку через проводник: так браузер не получит права администратора."""
        if url.startswith("https://") and winapi.WINDOWS:
            subprocess.Popen([winapi.explorer_exe(), url])

    @Slot()
    def openLogs(self) -> None:
        if winapi.WINDOWS:
            subprocess.Popen([winapi.explorer_exe(), str(paths.user_dir() / "logs")])

    @Slot(str, result=str)
    def pickProgram(self, kind: str) -> str:
        """Окно «Обзор». Возвращает путь к выбранной программе."""
        dialog = QFileDialog()
        dialog.setWindowTitle(tr("pick_title"))
        dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
        dialog.setNameFilter(f"{tr('pick_filter')} (*.exe)")
        dialog.setDirectory(os.environ.get("ProgramFiles", ""))
        dialog.winId()  # создаёт окно, чтобы привязать его к нашему
        dialog.windowHandle().setTransientParent(QGuiApplication.focusWindow())
        if not dialog.exec() or not dialog.selectedUrls():
            return ""
        url = dialog.selectedUrls()[0]
        if kind == "game":
            self._game.addGame(url)
        elif kind == "background":
            self._game.addBackground(url)
        else:
            return self._net.addFile(url)
        return url.toLocalFile()

    @Slot(bool)
    def setAutostart(self, on: bool) -> None:
        self._autostart_busy = True
        self.changed.emit()

        def finish(_result) -> None:
            self._autostart_busy = False
            self._settings.change("autostart", on)
            self.changed.emit()

        def fail(error: Exception) -> None:
            self._autostart_busy = False
            self.changed.emit()
            self.toast.emit("bad", tr("autostart_fail", error=explain(error)))

        self._jobs.run(autostart.enable if on else autostart.disable, finish, fail)

    @Slot(bool)
    def recordKeys(self, on: bool) -> None:
        self.keysPaused.emit(on)

    @Slot(int, int, int, bool, result=str)
    def keyName(self, key: int, scan: int, modifiers: int, alone: bool) -> str:
        """alone: годится и одна клавиша без Ctrl и Alt, если она не нужна для письма."""
        return hotkeys.from_event(key, scan, modifiers, hotkeys.HANDY if alone else hotkeys.ALONE)

    def set_key_errors(self, errors: dict[str, str]) -> None:
        self._key_errors = errors
        self.changed.emit()

    page = Property(str, lambda self: self._page, _set_page, notify=pageChanged)
    settingsTab = _tab("settings", pageChanged)
    gameTab = _tab("game", pageChanged)
    networkTab = _tab("network", pageChanged)
    toolsTab = _tab("tools", pageChanged)
    filesTab = _tab("files", pageChanged)
    checkTab = _tab("check", pageChanged)
    soundsTab = _tab("sounds", pageChanged)
    version = Property(str, lambda self: __version__, constant=True)
    shortVersion = Property(str, lambda self: ".".join(__version__.split(".")[:2]), constant=True)
    repo = Property(str, lambda self: f"https://github.com/{REPO}", constant=True)
    admin = Property(bool, lambda self: winapi.is_admin(), constant=True)
    stateName = Property(str, lambda self: self._state[0], notify=changed)
    stateTitle = Property(str, lambda self: self._state[1], notify=changed)
    stateDetail = Property(str, lambda self: self._state[2], notify=changed)
    autostartBusy = Property(bool, lambda self: self._autostart_busy, notify=changed)
    keyErrors = Property("QVariantMap", lambda self: self._key_errors, notify=changed)
    updateVersion = Property(str, lambda self: self._update.version, notify=changed)
    updateText = Property(str, _update_text, notify=changed)
    updating = Property(bool, lambda self: self._step != "", notify=changed)
