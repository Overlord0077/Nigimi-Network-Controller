from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from PySide6.QtCore import Property, QObject, QPoint, QRectF, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from ...core import log
from ...core.config import Config
from ...system import games, screen, winapi

LOG = log.get("overlay")
SPOTS = ("tl", "t", "tr", "br", "b", "bl")
LOOKS = ("row", "column", "card")
ITEMS = ("fps", "low", "ping", "gpu", "vram", "cpu", "ram", "net", "clock")
WHEN = ("always", "game", "desk")
HIDDEN = "off"
MARGIN = 4  # вокруг панели ещё есть место под свечение, вместе выходит восемь точек
SNAP = 14  # отпустили почти на месте из шести: прилипает
GAME, DESK, FULL = "game", "desk", "full"  # впереди игра, обычное окно или чужая программа во весь экран
# сверху по центру у большинства игр пусто. Здесь те, у кого там счёт, компас или герои
FREE = {
    "cs2.exe": "tr", "csgo.exe": "tr", "valorant-win64-shipping.exe": "tr", "dota2.exe": "tr", "r5apex.exe": "tr",
    "r5apex_dx12.exe": "tr", "cod.exe": "tr", "bf2042.exe": "tr", "bf6.exe": "tr", "rocketleague.exe": "tr",
    "deadlock.exe": "tr", "league of legends.exe": "tl", "fortniteclient-win64-shipping.exe": "tl", "tslgame.exe": "tl",
    "rustclient.exe": "tl", "overwatch.exe": "tr", "marvel-win64-shipping.exe": "tl", "gta_sa.exe": "b", "samp.exe": "b",
}
BACK = 0.6  # такой фон ещё пропускает картинку, а цифры на нём читаются и на снегу
NEAR = 26  # с какого расстояния до стрелки мыши панель в игре становится прозрачной
KEYS = {"spot": "strip_spot", "look": "mini_look", "scale": "strip_scale", "back": "strip_back"}


def next_spot(spot: str) -> str:
    """Горячая клавиша водит панель по кругу: шесть мест, потом спрятать, потом сначала."""
    order = (*SPOTS, HIDDEN)
    return order[(order.index(spot) + 1) % len(order)] if spot in order else SPOTS[0]


def fitting(height: float) -> float:
    """Размер под высоту экрана: одинаково заметно на 1080p и на 4K."""
    return round(min(1.8, max(0.8, height / 1080)), 2)


@dataclass(frozen=True)
class Place:
    """Одно из шести мест и сдвиг от него, если панель перетащили мышью. В настройках лежит как «tl:120:-4»."""

    spot: str = "t"
    dx: int = 0
    dy: int = 0

    @classmethod
    def read(cls, text: str) -> Place | None:
        spot, *shift = str(text).split(":")
        if spot not in (*SPOTS, HIDDEN):
            return None
        try:
            return cls(spot, *map(int, shift))
        except (TypeError, ValueError):
            return cls(spot)

    def __str__(self) -> str:
        return f"{self.spot}:{self.dx}:{self.dy}" if self.dx or self.dy else self.spot


@dataclass(frozen=True)
class Look:
    """Как панель выглядит прямо сейчас."""

    place: Place
    kind: str
    scale: float
    back: float


class Overlay(QObject):
    """Мини-панель поверх экрана. Она одна: на рабочем столе, в игре и в настройках у неё те же место, вид и цифры."""

    changed = Signal()
    styled = Signal()  # панель стала выглядеть иначе или игра сменилась
    shied = Signal()
    moved = Signal()

    def __init__(self, config: Config, settings, game: Callable[[], tuple[int, str, str] | None],
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._settings = settings
        self._game = game
        self._paths: dict[int, str] = {}
        self._monitor: screen.Monitor | None = None
        self._box = screen.Box(0, 0, 0, 0)
        self._styled: tuple = ()
        self.where = DESK
        self.shown = False
        self.editing = False  # открыты настройки панели: она на экране, даже если обычно видна только в игре
        self.held = False  # панель держат мышью
        self.shy = False  # стрелка мыши рядом, панель в игре почти прозрачная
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
        game = self._game()
        if not window:
            where = self.where  # окна как раз сменяются: ничего не дёргаем
        elif game and (pid == game[0] or self._path(pid) == game[1].lower()):
            where = GAME
        elif self._path(pid).endswith("\\explorer.exe") or not screen.covers(window):  # пустой стол тоже во весь экран
            where = DESK
        elif games.looks_like_game(self._path(pid)):
            where = GAME  # игра, которую ещё не успели узнать
        else:
            where = GAME if game and self.where == GAME else FULL  # снимок экрана поверх игры её не закрывает
        if where == GAME and window:
            self._monitor = screen.monitor_of(window) or self._monitor
        elif where == DESK and not (game and self._monitor):  # свернул игру: панель остаётся на её мониторе
            self._monitor = screen.monitor_called(self._config["strip_screen"]) or self._monitor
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
        """Высота экрана с панелью в тех точках, в которых рисует Qt."""
        corner = QPoint(self._monitor.left, self._monitor.top) if self._monitor else None
        screens = QGuiApplication.screens() if QGuiApplication.instance() else []
        found = next((s for s in screens if s.geometry().topLeft() == corner), None) or next(iter(screens), None)
        return found.geometry().height() if found else 1080

    @property
    def style(self) -> Look:
        """Как выбрал человек или, в режиме «Авто», как подобрала Nigimi. Клавишей место меняют для одной игры."""
        config, exe = self._config, self.exe
        if config["strip_auto"]:
            look = Look(Place(FREE.get(exe, "t")), LOOKS[0], fitting(self._tall()), BACK)
        else:
            kind = config["mini_look"] if config["mini_look"] in LOOKS else LOOKS[0]
            look = Look(Place.read(config["strip_spot"]) or Place(), kind, config["strip_scale"], config["strip_back"])
        own = Place.read(config["strip_spots"].get(exe, ""))
        if own is None or self.editing and own.spot == HIDDEN:
            return look
        return replace(look, place=own)

    def move_on(self) -> str:
        """Переставляет панель в следующее место: в игре только для неё, на рабочем столе насовсем."""
        spot = next_spot(self.style.place.spot)
        if self.playing and self.exe:
            self._settings.change("strip_spots", {**self._config["strip_spots"], self.exe: spot})
        elif spot == HIDDEN:
            self._settings.change("mini_visible", False)
            self.tune("spot", SPOTS[0])
        else:
            self.tune("spot", spot)
        return spot

    @Slot(bool)
    def setAuto(self, on: bool) -> None:
        """«Авто» забывает перестановки клавишей. Свой вид при этом не теряется: выключил, и он вернулся."""
        if on:
            self._settings.change("strip_spots", {})
        self._settings.change("strip_auto", on)

    @Slot(str, "QVariant")
    def tune(self, key: str, value) -> None:
        """Человек сам поменял место, вид, размер или фон: дальше панель настраивает он, начиная с того, что видно."""
        if key not in KEYS:
            return
        if self._config["strip_auto"]:
            now = self.style
            for name, seen in (("look", now.kind), ("scale", now.scale), ("back", now.back),
                               ("spot", str(now.place if now.place.spot != HIDDEN else Place()))):
                self._settings.change(KEYS[name], seen)
        if key == "spot":
            self._settings.change("strip_spots", {})
        self._settings.change(KEYS[key], value)
        self._settings.change("strip_auto", False)

    @Slot(str)
    def toggleItem(self, key: str) -> None:
        """Показывать цифру или нет. Порядок всегда один и тот же."""
        now = set(self._config["strip_items"]) ^ {key}
        self._settings.change("strip_items", [item for item in ITEMS if item in now])

    # --- что показать ---------------------------------------------------------------------------

    @Slot(bool)
    def edit(self, on: bool) -> None:
        """Пока открыты настройки панели, она лежит на экране и меняется на глазах."""
        if self.editing != on:
            self.editing = on
            self.look()

    def look(self) -> None:
        was = self.shown, self.where, self.hertz
        self.where = self._look_around()
        when = self._config["mini_when"]
        here = self.where == GAME and when != "desk" or self.where == DESK and (when != "game" or self.editing)
        self.shown = self._config["mini_visible"] and here and self.style.place.spot != HIDDEN
        styled = self.style, self.exe, self._config["strip_auto"]
        if styled != self._styled:
            self._styled = styled
            self.styled.emit()
        self._watch_mouse(self.shown and self.playing)
        if self.shown or was != (self.shown, self.where, self.hertz):
            self.changed.emit()

    def place(self, window: int, spot: str = "", margin: int = MARGIN) -> bool:
        """Держит окно на своём месте поверх остальных. False, если монитор неизвестен."""
        if self._monitor is None:
            return False
        area = self._monitor if self.playing else self._monitor.desk
        place, size = Place(spot) if spot else self.style.place, screen.size_of(window)
        x, y = screen.corner(place.spot, area, size, margin)
        x, y = screen.inside(x + place.dx, y + place.dy, size, area)
        screen.pin(window, x, y, lift=self.playing)
        if not spot:
            self._stand(screen.Box(x, y, x + size[0], y + size[1]))
        return True

    def _stand(self, box: screen.Box) -> None:
        if self._box != box:
            self._box = box
            self.moved.emit()

    def _mark(self) -> QRectF:
        """Где панель на экране и какую его часть занимает: от 0 до 1."""
        monitor, box = self._monitor, self._box
        if monitor is None:
            return QRectF()
        wide, tall = monitor.right - monitor.left, monitor.bottom - monitor.top
        return QRectF((box.left - monitor.left) / wide, (box.top - monitor.top) / tall, (box.right - box.left) / wide,
                      (box.bottom - box.top) / tall)

    # --- мышь ---------------------------------------------------------------------------------

    @Slot(bool)
    def hold(self, on: bool) -> None:
        """Пока панель держат мышью, сама она никуда не возвращается."""
        self.held = on

    def settle(self, window: int) -> None:
        """Панель отпустили: запоминает, у какого края она стоит и насколько от него отступила."""
        self.held = False
        monitor, box = screen.monitor_of(window), screen.area_of(window)
        if monitor is None:
            return
        self._monitor, area = monitor, monitor.desk
        spot = screen.nearest(box, area)
        x, y = screen.corner(spot, area, (box.right - box.left, box.bottom - box.top), MARGIN)
        dx, dy = box.left - x, box.top - y
        place = Place(spot) if max(abs(dx), abs(dy)) <= SNAP else Place(spot, dx, dy)
        self._settings.change("strip_screen", monitor.device)
        self.tune("spot", str(place))
        self.look()

    def _watch_mouse(self, on: bool) -> None:
        if on and not self._feel.isActive() and winapi.WINDOWS:
            self._feel.start()
        elif not on:
            self._feel.stop()
            self._set_shy(False)

    def _dodge(self) -> None:
        """Стрелка подошла к панели в игре: человеку нужно то, что под ней. Пока он управляет героем, стрелки не видно."""
        at, (left, top, right, bottom) = screen.cursor(), self._box
        self._set_shy(at is not None and left - NEAR <= at[0] <= right + NEAR and top - NEAR <= at[1] <= bottom + NEAR)

    def _set_shy(self, on: bool) -> None:
        if self.shy != on:
            self.shy = on
            self.shied.emit()

    hertz = Property(int, lambda self: self._monitor.hertz if self._monitor else 0, notify=changed)
    loose = Property(bool, lambda self: not self.playing, notify=changed)  # можно взять мышью
    auto = Property(bool, lambda self: self._config["strip_auto"], notify=styled)
    spot = Property(str, lambda self: "" if self.style.place.dx or self.style.place.dy else self.style.place.spot, notify=styled)
    kind = Property(str, lambda self: self.style.kind, notify=styled)
    zoom = Property(float, lambda self: self.style.scale, notify=styled)
    back = Property(float, lambda self: self.style.back, notify=styled)
    mark = Property(QRectF, _mark, notify=moved)
    modest = Property(bool, lambda self: self.shy, notify=shied)
