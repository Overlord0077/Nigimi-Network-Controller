from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ...core import log
from ...core.config import Config
from ...system import screen, winapi

LOG = log.get("overlay")
SPOTS = ("tl", "t", "tr", "br", "b", "bl")
ITEMS = ("fps", "low", "ping", "gpu", "vram", "cpu", "ram", "net", "clock")
HIDDEN = "off"
MARGIN = 8
# в CS2 слева сверху радар, а посередине счёт
USUAL = {"cs2.exe": "tr"}


def next_spot(spot: str) -> str:
    """Горячая клавиша водит полоску по кругу: шесть мест, потом спрятать, потом сначала."""
    order = (*SPOTS, HIDDEN)
    return order[(order.index(spot) + 1) % len(order)] if spot in order else SPOTS[0]


class Overlay(QObject):
    """Решает, что сейчас лежит поверх экрана: тонкая полоска в игре, мини-панель вне игры или ничего."""

    changed = Signal()

    def __init__(self, config: Config, settings, game: Callable[[], tuple[int, str, str] | None],
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._settings = settings
        self._game = game
        self._paths: dict[int, str] = {}
        self._monitor: screen.Monitor | None = None
        self.playing = False  # окно игры впереди
        self.mode = ""
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.look)

    def start(self) -> None:
        if winapi.WINDOWS:
            self._timer.start()
        self.look()

    def close(self) -> None:
        self._timer.stop()

    # --- где мы ----------------------------------------------------------------------------

    def _in_game(self) -> bool:
        """Впереди окно самой игры, а не рабочий стол и не браузер."""
        game = self._game()
        if game is None or not winapi.WINDOWS:
            return False
        window, pid = screen.front()
        if not window:
            return False
        if pid != game[0]:
            if pid not in self._paths:
                if len(self._paths) > 200:
                    self._paths.clear()
                self._paths[pid] = winapi.process_path(pid).lower()
            if self._paths[pid] != game[1].lower():
                return False
        self._monitor = screen.monitor_of(window) or self._monitor
        return True

    @property
    def exe(self) -> str:
        game = self._game()
        return game[1].lower().rsplit("\\", 1)[-1] if game else ""

    @property
    def spot(self) -> str:
        """Место полоски: выбранное для этой игры, выбранное в настройках или привычное."""
        own = self._config["strip_spots"].get(self.exe) or self._config["strip_spot"] or USUAL.get(self.exe)
        return own if own in (*SPOTS, HIDDEN) else "t"

    def move_on(self) -> str:
        """Переставляет полоску в следующее место и запоминает его для этой игры."""
        spot = next_spot(self.spot)
        self._settings.change("strip_spots", {**self._config["strip_spots"], self.exe: spot})
        return spot

    @Slot(str)
    def pick(self, spot: str) -> None:
        """Место, выбранное в настройках, действует во всех играх."""
        if spot in SPOTS:
            self._settings.change("strip_spots", {})
            self._settings.change("strip_spot", spot)

    @Slot(str)
    def toggleItem(self, key: str) -> None:
        """Показывать цифру или нет. Порядок всегда один и тот же."""
        now = set(self._config["strip_items"]) ^ {key}
        self._settings.change("strip_items", [item for item in ITEMS if item in now])

    # --- что показать ---------------------------------------------------------------------------

    def look(self) -> None:
        was = self.mode, self.playing, self.hertz
        self.playing = self._in_game()
        if not self._config["mini_visible"]:
            self.mode = ""
        elif self.playing:
            kind = self._config["mini_game"]
            self.mode = "panel" if kind == "panel" else "strip" if kind == "strip" and self.spot != HIDDEN else ""
        else:
            self.mode = "panel"
        if self.mode or was != (self.mode, self.playing, self.hertz):
            self.changed.emit()

    def place(self, window: int, spot: str = "", margin: int = MARGIN) -> bool:
        """Держит окно в нужном углу монитора с игрой, поверх неё. False, если монитор неизвестен."""
        if self._monitor is None:
            return False
        screen.pin(window, *screen.corner(spot or self.spot, self._monitor, screen.size_of(window), margin))
        return True

    hertz = Property(int, lambda self: self._monitor.hertz if self._monitor else 0, notify=changed)
