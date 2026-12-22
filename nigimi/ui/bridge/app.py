from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.request

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog

from ... import REPO, __version__
from ...core import log, paths
from ...core.i18n import explain, tr
from ...system import autostart, hotkeys, winapi
from .base import Jobs

LOG = log.get("app")
PAGES = ("dashboard", "game", "profiles", "check", "network", "tweaks", "files", "tools", "rollback", "settings")


def _tab(page: str, notify: Signal) -> Property:
    """Открытая вкладка страницы. Помнится, пока программа работает."""
    def write(self, key: str) -> None:
        if self._tabs[page] != key:
            self._tabs[page] = key
            self.pageChanged.emit()

    return Property(str, lambda self: self._tabs[page], write, notify=notify)


def version_key(text: str) -> tuple:
    """3.0.0 новее, чем 3.0.0-beta.2, а та новее 3.0.0-beta.1."""
    main, _, tail = text.lstrip("vV").partition("-")
    numbers = [int(n) for n in re.findall(r"\d+", main)][:3]
    return (*numbers, *[0] * (3 - len(numbers)), 0 if tail else 1, *[int(n) for n in re.findall(r"\d+", tail)])


def newest_release(current: str) -> tuple[str, str]:
    """(версия, адрес страницы) более новой сборки. Пустые строки, если новее нет."""
    request = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases?per_page=10",
                                     headers={"User-Agent": "Nigimi", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=12) as reply:
        releases = json.load(reply)
    testing = "-" in current  # тестовые версии предлагаем только тем, кто уже на тестовой
    best = ("", "")
    for item in releases:
        tag = str(item.get("tag_name", ""))
        if item.get("draft") or (item.get("prerelease") and not testing) or not re.match(r"v?\d+\.\d+", tag):
            continue
        if version_key(tag) > max(version_key(current), version_key(best[0] or "0")):
            best = (tag.lstrip("vV"), str(item.get("html_url", "")))
    return best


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
        self._tabs = {"settings": "main", "game": "mode", "network": "programs", "tools": "tools", "files": "clean", "check": "check"}
        self._update = ("", "")
        self._state = ("idle", "", "")
        for source in (game, net):
            source.changed.connect(lambda: self.refresh())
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
        def finish(found: tuple[str, str]) -> None:
            self._update = found
            self.changed.emit()
            if loud:
                self.toast.emit("info" if found[0] else "ok",
                                tr("update_chip", v=found[0]) if found[0] else tr("update_none"))

        def fail(_error: Exception) -> None:
            if loud:
                self.toast.emit("warn", tr("update_fail"))

        self._jobs.run(lambda: newest_release(__version__), finish, fail)

    @Slot()
    def openUpdate(self) -> None:
        self.openUrl(self._update[1] or f"https://github.com/{REPO}/releases")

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

    @Slot(int, int, int, result=str)
    def keyName(self, key: int, scan: int, modifiers: int) -> str:
        return hotkeys.from_event(key, scan, modifiers)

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
    version = Property(str, lambda self: __version__, constant=True)
    shortVersion = Property(str, lambda self: ".".join(__version__.split(".")[:2]), constant=True)
    repo = Property(str, lambda self: f"https://github.com/{REPO}", constant=True)
    admin = Property(bool, lambda self: winapi.is_admin(), constant=True)
    stateName = Property(str, lambda self: self._state[0], notify=changed)
    stateTitle = Property(str, lambda self: self._state[1], notify=changed)
    stateDetail = Property(str, lambda self: self._state[2], notify=changed)
    autostartBusy = Property(bool, lambda self: self._autostart_busy, notify=changed)
    keyErrors = Property("QVariantMap", lambda self: self._key_errors, notify=changed)
    updateVersion = Property(str, lambda self: self._update[0], notify=changed)
