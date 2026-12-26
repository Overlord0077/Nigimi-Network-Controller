from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from ...core import i18n
from ...core.config import Config


class Lang(QObject):
    """Таблица строк для QML."""

    changed = Signal()

    def __init__(self, config: Config, parent: QObject | None = None) -> None:
        super().__init__(parent)
        i18n.use(config["language"])

    def use(self, code: str) -> None:
        i18n.use(code)
        self.changed.emit()

    json = Property(str, lambda self: json.dumps(i18n.table(i18n.current()), ensure_ascii=False), notify=changed)
    rtl = Property(bool, lambda self: i18n.current() in i18n.RTL, notify=changed)
    code = Property(str, lambda self: i18n.current(), notify=changed)
    languages = Property("QVariantList", lambda self: [{"key": k, "text": v} for k, v in i18n.LANGUAGES.items()],
                         constant=True)


def _option(kind: Any, key: str, notify: Signal) -> Property:
    def write(self, value) -> None:
        self.change(key, value)

    return Property(kind, lambda self: self._config[key], write, notify=notify)


class Settings(QObject):
    """Настройки как свойства: QML читает и меняет их напрямую."""

    changed = Signal()
    updated = Signal(str)  # какая именно настройка изменилась

    def __init__(self, config: Config, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config

    def change(self, key: str, value: Any) -> None:
        if self._config[key] == value:
            return
        self._config[key] = value
        self.changed.emit()
        self.updated.emit(key)

    @Slot(str, "QVariant")
    def set(self, key: str, value: Any) -> None:
        self.change(key, value)

    theme = _option(str, "theme", changed)
    language = _option(str, "language", changed)
    animations = _option(bool, "animations", changed)
    backdrop = _option(str, "backdrop", changed)
    stealth = _option(bool, "stealth", changed)
    startHidden = _option(bool, "start_hidden", changed)
    autostart = _option(bool, "autostart", changed)
    checkUpdates = _option(bool, "check_updates", changed)
    hotkeyShow = _option(str, "hotkey_show", changed)
    hotkeyGame = _option(str, "hotkey_game", changed)
    hotkeyFree = _option(str, "hotkey_free", changed)
    hotkeyStrip = _option(str, "hotkey_strip", changed)
    hotkeyLag = _option(str, "hotkey_lag", changed)
    hotkeyFilm = _option(str, "hotkey_film", changed)
    hotkeyFilmKeep = _option(str, "hotkey_film_keep", changed)
    hotkeySoundMenu = _option(str, "hotkey_sound_menu", changed)
    hotkeySoundStop = _option(str, "hotkey_sound_stop", changed)
    hotkeySoundUp = _option(str, "hotkey_sound_up", changed)
    hotkeySoundDown = _option(str, "hotkey_sound_down", changed)
    keepRules = _option(bool, "keep_rules", changed)
    gameAuto = _option(bool, "game_auto", changed)
    miniVisible = _option(bool, "mini_visible", changed)
    miniWhen = _option(str, "mini_when", changed)
    stripItems = _option("QVariantList", "strip_items", changed)
    stripFps = _option(str, "strip_fps", changed)
    stripCam = _option(bool, "strip_cam", changed)
    box = _option(bool, "box", changed)
    welcomeDone = _option(bool, "welcome_done", changed)
