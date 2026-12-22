from __future__ import annotations

from collections.abc import Callable
from dataclasses import astuple, dataclass

from PySide6.QtCore import Property, QObject, QPoint, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from ...core import log
from ...core.config import Config
from ...system import games, screen, winapi

LOG = log.get("overlay")
SPOTS = ("tl", "t", "tr", "br", "b", "bl")
ITEMS = ("fps", "low", "ping", "gpu", "vram", "cpu", "ram", "net", "clock")
HIDDEN = "off"
MARGIN = 8
GAME, DESK, FULL = "game", "desk", "full"  # впереди игра, обычное окно или чужая программа во весь экран
# сверху по центру у большинства игр пусто. Здесь те, у кого там счёт, компас или герои
FREE = {
    "cs2.exe": "tr", "csgo.exe": "tr", "valorant-win64-shipping.exe": "tr", "dota2.exe": "tr", "r5apex.exe": "tr",
    "r5apex_dx12.exe": "tr", "cod.exe": "tr", "bf2042.exe": "tr", "bf6.exe": "tr", "rocketleague.exe": "tr",
    "deadlock.exe": "tr", "league of legends.exe": "tl", "fortniteclient-win64-shipping.exe": "tl", "tslgame.exe": "tl",
    "rustclient.exe": "tl", "overwatch.exe": "tr", "marvel-win64-shipping.exe": "tl", "gta_sa.exe": "b", "samp.exe": "b",
}
BACK = 0.6  # такой фон ещё пропускает картинку, а цифры на нём читаются и на снегу
NEAR = 26  # с какого расстояния до стрелки мыши полоска уступает место


def next_spot(spot: str) -> str:
    """Горячая клавиша водит полоску по кругу: шесть мест, потом спрятать, потом сначала."""
    order = (*SPOTS, HIDDEN)
    return order[(order.index(spot) + 1) % len(order)] if spot in order else SPOTS[0]


def fitting(height: float) -> float:
    """Размер полоски под высоту экрана: одинаково заметна на 1080p и на 4K."""
    return round(min(1.8, max(0.8, height / 1080)), 2)


@dataclass(frozen=True)
class Look:
    """Как выглядит полоска прямо сейчас."""

    spot: str
    column: bool
    scale: float
    back: float


class Overlay(QObject):
    """Решает, что сейчас лежит поверх экрана: тонкая полоска в игре, мини-панель на рабочем столе или ничего."""

    changed = Signal()
    styled = Signal()  # полоска стала выглядеть иначе или игра сменилась
    shied = Signal()

    def __init__(self, config: Config, settings, game: Callable[[], tuple[int, str, str] | None],
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._settings = settings
        self._game = game
        self._paths: dict[int, str] = {}
        self._monitor: screen.Monitor | None = None
        self._rect = (0, 0, 0, 0)
        self._shown: tuple = ()
        self.where = DESK
        self.mode = ""
        self.editing = False  # открыты настройки полоски, и её видно на экране без игры
        self.shy = False  # стрелка мыши рядом, полоска почти прозрачная
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.look)
        self._feel = QTimer(self)
        self._feel.setInterval(100)
        self._feel.timeout.connect(self._dodge)

    def start(self) -> None:
        if winapi.WINDOWS:
            self._timer.start()
        self.look()

    def close(self) -> None:
        self._timer.stop()
        self._feel.stop()

    # --- где мы ----------------------------------------------------------------------------

    def _path(self, pid: int) -> str:
        if pid not in self._paths:
            if len(self._paths) > 200:
                self._paths.clear()
            self._paths[pid] = winapi.process_path(pid).lower()
        return self._paths[pid]

    def _look_around(self) -> str:
        """Впереди окно самой игры, обычное окно или чужая программа во весь экран."""
        if not winapi.WINDOWS:
            return DESK
        window, pid = screen.front()
        if not window:
            return self.where  # окна как раз сменяются: ничего не дёргаем
        game, path = self._game(), self._path(pid)
        if game and (pid == game[0] or path == game[1].lower()):
            where = GAME
        elif path.endswith("\\explorer.exe") or not screen.covers(window):  # пустой рабочий стол тоже во весь экран
            where = DESK
        elif games.looks_like_game(path):
            where = GAME  # игра, которую ещё не успели узнать
        else:
            where = GAME if game and self.where == GAME else FULL  # снимок экрана поверх игры её не закрывает
        if where == GAME or self.editing:
            self._monitor = screen.monitor_of(window) or self._monitor
        return where

    @property
    def playing(self) -> bool:
        """Окно игры впереди."""
        return self.where == GAME

    @property
    def exe(self) -> str:
        game = self._game()
        return game[1].lower().rsplit("\\", 1)[-1] if game else ""

    # --- как выглядит -----------------------------------------------------------------------

    def _tall(self) -> float:
        """Высота экрана с игрой в тех точках, в которых рисует Qt."""
        corner = QPoint(self._monitor.left, self._monitor.top) if self._monitor else None
        screens = QGuiApplication.screens() if QGuiApplication.instance() else []
        found = next((s for s in screens if s.geometry().topLeft() == corner), None) or next(iter(screens), None)
        return found.geometry().height() if found else 1080

    @property
    def style(self) -> Look:
        """Место для этой игры, если его выбрали клавишей. Остальное своё или, в режиме «Авто», подобранное."""
        config = self._config
        own = config["strip_spots"].get(self.exe)
        if config["strip_auto"]:
            style = Look(FREE.get(self.exe, "t"), False, fitting(self._tall()), BACK)
        else:
            style = Look(config["strip_spot"] if config["strip_spot"] in SPOTS else "t", config["strip_column"],
                         config["strip_scale"], config["strip_back"])
        return Look(own, *astuple(style)[1:]) if own in (*SPOTS, HIDDEN) else style

    def move_on(self) -> str:
        """Переставляет полоску в следующее место и запоминает его для этой игры."""
        spot = next_spot(self.style.spot)
        self._settings.change("strip_spots", {**self._config["strip_spots"], self.exe: spot})
        return spot

    @Slot(bool)
    def setAuto(self, on: bool) -> None:
        """«Авто» забывает перестановки клавишей. Свой вид за кнопкой «Вручную» при этом не теряется."""
        if on:
            self._settings.change("strip_spots", {})
        self._settings.change("strip_auto", on)

    @Slot(str, "QVariant")
    def tune(self, key: str, value) -> None:
        """Человек сам поменял место, форму, размер или фон: дальше полоску настраивает он, начиная с того, что видно."""
        if key not in ("spot", "column", "scale", "back"):
            return
        if self._config["strip_auto"]:
            now = self.style
            for name, seen in (("column", now.column), ("scale", now.scale), ("back", now.back),
                               ("spot", now.spot if now.spot in SPOTS else "t")):
                self._settings.change(f"strip_{name}", seen)
        if key == "spot":
            self._settings.change("strip_spots", {})
        self._settings.change(f"strip_{key}", value)
        self._settings.change("strip_auto", False)

    @Slot(str)
    def toggleItem(self, key: str) -> None:
        """Показывать цифру или нет. Порядок всегда один и тот же."""
        now = set(self._config["strip_items"]) ^ {key}
        self._settings.change("strip_items", [item for item in ITEMS if item in now])

    # --- что показать ---------------------------------------------------------------------------

    @Slot(bool)
    def edit(self, on: bool) -> None:
        """Пока открыты настройки полоски, она лежит на экране по-настоящему и меняется на глазах."""
        if self.editing != on:
            self.editing = on
            self.look()

    def look(self) -> None:
        was = self.mode, self.where, self.hertz
        self.where = self._look_around()
        inside = self._config["mini_game"]
        if not self._config["mini_visible"]:
            self.mode = ""
        elif self.playing or self.editing and inside == "strip":
            self.mode = "panel" if inside == "panel" else "strip" if inside == "strip" and self.style.spot != HIDDEN else ""
        else:
            self.mode = "panel" if self.where == DESK else ""
        shown = self.style, self.exe, self._config["strip_auto"], self.editing
        if shown != self._shown:
            self._shown = shown
            self.styled.emit()
        self._watch_mouse(self.mode == "strip" and self.playing)
        if self.mode or was != (self.mode, self.where, self.hertz):
            self.changed.emit()

    def place(self, window: int, spot: str = "", margin: int = MARGIN) -> bool:
        """Держит окно в нужном углу монитора с игрой, поверх неё. False, если монитор неизвестен."""
        if self._monitor is None:
            return False
        size = screen.size_of(window)
        x, y = screen.corner(spot or self.style.spot, self._monitor, size, margin)
        screen.pin(window, x, y)
        if not spot:
            self._rect = x, y, x + size[0], y + size[1]
        return True

    # --- мышь рядом ---------------------------------------------------------------------------

    def _watch_mouse(self, on: bool) -> None:
        if on and not self._feel.isActive() and winapi.WINDOWS:
            self._feel.start()
        elif not on:
            self._feel.stop()
            self._set_shy(False)

    def _dodge(self) -> None:
        """Стрелка подошла к полоске: человеку нужно то, что под ней. В самой игре стрелки обычно не видно."""
        at, (left, top, right, bottom) = screen.cursor(), self._rect
        self._set_shy(at is not None and left - NEAR <= at[0] <= right + NEAR and top - NEAR <= at[1] <= bottom + NEAR)

    def _set_shy(self, on: bool) -> None:
        if self.shy != on:
            self.shy = on
            self.shied.emit()

    hertz = Property(int, lambda self: self._monitor.hertz if self._monitor else 0, notify=changed)
    auto = Property(bool, lambda self: self._config["strip_auto"], notify=styled)
    spot = Property(str, lambda self: self.style.spot, notify=styled)
    column = Property(bool, lambda self: self.style.column, notify=styled)
    zoom = Property(float, lambda self: self.style.scale, notify=styled)
    back = Property(float, lambda self: self.style.back, notify=styled)
    sample = Property(bool, lambda self: self.editing, notify=styled)
    modest = Property(bool, lambda self: self.shy, notify=shied)
