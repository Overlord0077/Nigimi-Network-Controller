"""Значок в трее: цвет показывает, чем занята программа."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QAction, QCursor, QIcon, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ..core.i18n import tr
from . import mark
from .icons import render

TONES = {"idle": "#1fe0ff", "game": "#35ffa4", "mute": "#ff2f8e", "limit": "#a56bff"}
STYLE = """
QMenu { background: #0d101a; border: 1px solid #2c3857; border-radius: 12px; padding: 7px; }
QMenu::item { color: #edf2ff; padding: 8px 26px 8px 12px; border-radius: 8px; font-family: Onest; font-size: 13px; }
QMenu::item:selected { background: rgba(31, 224, 255, 0.17); }
QMenu::item:disabled { color: #66708f; }
QMenu::icon { padding-left: 10px; }
QMenu::separator { height: 1px; background: #26304a; margin: 6px 10px; }
"""


def state_icon(state: str) -> QIcon:
    icon = QIcon()
    for side in (16, 20, 24, 32, 40, 48):
        icon.addPixmap(QPixmap.fromImage(mark.tiny(side, TONES[state], state != "idle")))
    return icon


class Tray(QObject):
    def __init__(self, app, game, net, on_open, on_tune, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._app, self._game, self._net = app, game, net
        self._icons = {state: state_icon(state) for state in TONES}
        self._tray = QSystemTrayIcon(self._icons["idle"], self)
        self._menu = QMenu()
        self._menu.setStyleSheet(STYLE)
        self._menu.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self._menu.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
        self._menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._actions: dict[str, QAction] = {}
        for key, icon, job in (("tray_open", "app-window", on_open), ("tray_game", "swords", game.toggle),
                               ("tray_mini", "picture-in-picture-2", app.toggleMini),
                               ("tray_look", "sliders-horizontal", on_tune),
                               ("tray_free", "shield-off", net.clearAll), ("", "", None),
                               ("tray_quit", "power", app.quit)):
            if not key:
                self._menu.addSeparator()
                continue
            action = self._menu.addAction(QIcon(QPixmap.fromImage(render(icon, "9aa5c4", 32, 2))), "")
            action.triggered.connect(lambda _checked=False, job=job: job())
            self._actions[key] = action
        self._tray.setContextMenu(self._menu)
        self._tray.activated.connect(
            lambda reason: on_open(True) if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                                                       QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        app.changed.connect(self.refresh)
        net.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        state = self._app.stateName
        self._tray.setIcon(self._icons[state])
        text = "Nigimi" if state == "idle" else f"Nigimi: {self._app.stateTitle}\n{self._app.stateDetail}"
        self._tray.setToolTip(text)
        for key, action in self._actions.items():
            action.setText(tr(key))
        self._actions["tray_game"].setText(tr("tray_game_off") if self._game.active else tr("tray_game"))
        self._actions["tray_free"].setEnabled(self._net.ruleCount > 0)

    def pop(self) -> None:
        """То же меню у стрелки мыши: его открывает правый щелчок по мини-панели."""
        self._menu.popup(QCursor.pos())
        self._menu.activateWindow()  # иначе щелчок мимо меню его не закроет

    def show(self, on: bool) -> None:
        self._tray.setVisible(on)

    def say(self, title: str, text: str) -> None:
        if self._tray.isVisible():
            self._tray.showMessage(title, text, self._icons[self._app.stateName], 5000)
