"""Цвета тем. Каждая тема это свой мир: свой фон, карточки, линии и буквы, а не только цвет рамок.

Серые тона считаются в OKLCH, где светлота такая, какой её видит глаз. Ступени светлоты у всех тем
одни и те же, меняется только оттенок, поэтому текст одинаково хорошо читается в каждой.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import cache

DEFAULT = "arcane"


@dataclass(frozen=True)
class World:
    hue: float  # оттенок фона и карточек, градусы
    tint: float  # насколько они подкрашены: 0 серые, 0.05 уже цветные
    far: tuple[float, float]  # оттенок и насыщенность второго угла окна
    a: str  # главный цвет: кнопки, выбранное, процессор
    low: str  # в него главный переходит на кнопках
    b: str  # второй: рамки, видеокарта
    c: str  # искра, спорит с первыми двумя: память, отдача, отдельные огоньки
    d: str  # четвёртый, для мелочей
    signs: dict[str, str] = field(default_factory=dict)  # где обычный цвет предупреждения слился бы с темой
    data: str = ""  # цвет процессора и загрузки, если главный для графика слишком белый


WORLDS = {
    # ночная магия: индиго, бирюза и тёплый свет лампы
    "arcane": World(284, 0.046, (228, 0.040), "#45d9f5", "#4c9dff", "#9479ff", "#ffab85", "#ff8fc8"),
    # Назарик: обсидиан, старое золото, аметист и рубин
    "tomb": World(318, 0.026, (52, 0.024), "#f3c15f", "#d98c3f", "#a578ff", "#ff6b7c", "#e6d8b8", {"warn": "#ff9a4d"}),
    # цветы и молодые листья на вечернем сливовом небе
    "sakura": World(352, 0.040, (300, 0.046), "#ff9dc8", "#f277b4", "#9f97ff", "#b9e58f", "#ffdcc2"),
    # изумруд в золотой оправе
    "emerald": World(172, 0.036, (222, 0.040), "#2fe0a0", "#1fb8a6", "#4aa8ff", "#f5b56b", "#b5f2cf", {"warn": "#ffe063"}),
    # кровь, жар и сталь
    "crimson": World(18, 0.044, (52, 0.032), "#ff5d63", "#e8433f", "#ffac4d", "#7fb2ff", "#ffd9b8",
                     {"mute": "#ff5cc0", "warn": "#ffd95c"}),
    # северное сияние над льдом
    "frost": World(256, 0.036, (178, 0.040), "#96e8ff", "#5cbaf7", "#4f8fff", "#cfa0ff", "#8df2cd"),
    # солнце садится в лиловую дымку
    "sunset": World(330, 0.054, (30, 0.050), "#ffab57", "#ff7a5c", "#ff6699", "#a78eff", "#ffe08a", {"warn": "#ffe063"}),
    # болото, где светится то, что светиться не должно
    "toxic": World(128, 0.030, (300, 0.034), "#c8f23f", "#7fd438", "#b07aff", "#3fdcc8", "#f5e05a"),
    # свет на большой глубине и кораллы
    "abyss": World(222, 0.056, (264, 0.054), "#5a90ff", "#38b6f2", "#2fe6d3", "#ff9d8a", "#cfe8ff"),
    # перламутр: сам он белый, а переливается розовым, сиреневым и морской волной
    "pearl": World(312, 0.022, (205, 0.034), "#f9f1f5", "#bda4f7", "#a48cf7", "#3cc8bb", "#ffcfa8", data="#ffc3c8"),
}
SIGNS = {"ok": "#46e6a2", "fair": "#b9ea5c", "warn": "#ffc45c", "mute": "#ff5089", "limit": "#ab8cff"}


def oklch(light: float, chroma: float, hue: float) -> tuple[float, float, float]:
    """Цвет из светлоты, насыщенности и оттенка. Чего экран не покажет, приглушается."""
    turn = math.radians(hue)
    while True:
        x, y = chroma * math.cos(turn), chroma * math.sin(turn)
        long, middle, short = ((light + x * i + y * j) ** 3 for i, j in (
            (0.3963377774, 0.2158037573), (-0.1055613458, -0.0638541728), (-0.0894841775, -1.2914855480)))
        rgb = (4.0767416621 * long - 3.3077115913 * middle + 0.2309699292 * short,
               -1.2684380046 * long + 2.6097574011 * middle - 0.3413193965 * short,
               -0.0041960863 * long - 0.7034186147 * middle + 1.7076147010 * short)
        if chroma < 0.001 or all(-0.0005 <= part <= 1.0005 for part in rgb):
            return tuple(_curve(min(1.0, max(0.0, part))) for part in rgb)
        chroma *= 0.96


def _curve(part: float) -> float:
    return 12.92 * part if part <= 0.0031308 else 1.055 * part ** (1 / 2.4) - 0.055


def _code(rgb: tuple[float, float, float], alpha: float = 1.0) -> str:
    """Запись цвета, понятная и QML, и QColor: #ААККЗЗСС, без прозрачности короче."""
    body = "".join(f"{round(part * 255):02x}" for part in rgb)
    return f"#{body}" if alpha >= 1 else f"#{round(alpha * 255):02x}{body}"


def parts(code: str) -> tuple[float, float, float]:
    return tuple(int(code[-6:][at:at + 2], 16) / 255 for at in (0, 2, 4))


def light(code: str) -> float:
    """Яркость по правилам контраста текста, от 0 до 1."""
    return sum(share * (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4)
               for share, part in zip((0.2126, 0.7152, 0.0722), parts(code)))


def contrast(one: str, two: str) -> float:
    high, low = sorted((light(one), light(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@cache
def palette(name: str) -> dict[str, str]:
    """Все цвета темы. Незнакомое имя значит обычную тему."""
    world = WORLDS.get(name) or WORLDS[DEFAULT]

    def tone(level: float, share: float, alpha: float = 1.0) -> str:
        return _code(oklch(level, world.tint * share, world.hue), alpha)

    return {
        "bg": tone(0.165, 0.95), "far": _code(oklch(0.185, world.far[1], world.far[0])),
        "well": tone(0.125, 0.8, 0.58), "surface": tone(0.215, 1.0, 0.72), "surfaceHi": tone(0.262, 1.1, 0.76),
        "surfaceSolid": tone(0.215, 1.0), "panel": tone(0.195, 1.0, 0.97), "veil": tone(0.09, 0.6, 0.80),
        "line": tone(0.330, 1.15), "lineHi": tone(0.440, 1.25), "knob": tone(0.640, 1.0),
        "text": tone(0.965, 0.22), "dim": tone(0.765, 0.72), "faint": tone(0.600, 0.95), "onAccent": tone(0.150, 0.8),
        "a": world.a, "low": world.low, "b": world.b, "c": world.c, "d": world.d, "data": world.data or world.a, **SIGNS, **world.signs,
    }


def every() -> dict[str, dict[str, str]]:
    return {name: palette(name) for name in WORLDS}
