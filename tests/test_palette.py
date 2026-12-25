"""Темы: одинаково читаются, не похожи друг на друга, и всё, что просит окно, в них есть."""

import re

import pytest

from nigimi.core import i18n
from nigimi.core.paths import package_dir
from nigimi.ui import palette

THEME = (package_dir() / "ui" / "qml" / "components" / "Theme.qml").read_text(encoding="utf-8")
CARDS = ("surfaceSolid", "bg", "far")


def lab(code):
    """Цвет в OKLab: расстояние между двумя примерно такое, каким его видит глаз."""
    r, g, b = (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in palette.parts(code))
    long, middle, short = ((x * r + y * g + z * b) ** (1 / 3) for x, y, z in (
        (0.4122214708, 0.5363325363, 0.0514459929), (0.2119034982, 0.6806995451, 0.1073969566),
        (0.0883024619, 0.2817188376, 0.6299787005)))
    return (0.2104542553 * long + 0.7936177850 * middle - 0.0040720468 * short,
            1.9779984951 * long - 2.4285922050 * middle + 0.4505937099 * short,
            0.0259040371 * long + 0.7827717662 * middle - 0.8086757660 * short)


def apart(one, two):
    return sum((x - y) ** 2 for x, y in zip(lab(one), lab(two))) ** 0.5


@pytest.fixture(params=palette.WORLDS)
def colors(request):
    return palette.palette(request.param)


def test_every_theme_is_complete_and_named():
    names = re.search(r"readonly property var names: \[(.*?)\]", THEME)[1]
    assert re.findall(r'"(\w+)"', names) == list(palette.WORLDS)
    wanted = set(re.findall(r"\bp\.(\w+)", THEME))
    assert wanted
    for one in palette.every().values():
        assert wanted <= set(one)
        assert all(re.fullmatch(r"#([0-9a-f]{2})?[0-9a-f]{6}", code) for code in one.values())
    for name in palette.WORLDS:
        assert all(f"theme_{name}" in i18n.table(lang) for lang in i18n.LANGUAGES)


def test_unknown_theme_is_the_usual_one():
    assert palette.palette("из старых настроек") == palette.palette(palette.DEFAULT)


def test_words_are_readable(colors):
    for card in CARDS:
        assert palette.contrast(colors["text"], colors[card]) > 12
        assert palette.contrast(colors["dim"], colors[card]) > 7
        assert palette.contrast(colors["faint"], colors[card]) > 4.3
        for tone in ("a", "b", "c", "d", "data", "ok", "fair", "warn", "mute", "limit"):
            assert palette.contrast(colors[tone], colors[card]) > 4.5, (tone, card)
    for button in ("a", "low", "b", "c", "ok", "warn", "mute", "limit"):
        assert palette.contrast(colors["onAccent"], colors[button]) > 4.5, button


def test_processor_card_and_memory_differ(colors):
    data, card, memory = colors["data"], colors["b"], colors["c"]
    assert min(apart(data, card), apart(card, memory), apart(data, memory)) > 0.15
    # память и отдача не должны выглядеть как предупреждение, а «нельзя» как «внимание»
    assert apart(memory, colors["warn"]) > 0.06 and apart(colors["mute"], colors["warn"]) > 0.15


def test_themes_are_not_alike():
    """Раньше у всех был один фон. Теперь любые две отличаются и цветом, и фоном."""
    names = list(palette.WORLDS)
    for at, one in enumerate(names):
        for two in names[at + 1:]:
            first, second = palette.palette(one), palette.palette(two)
            gap = max(apart(first[key], second[key]) for key in ("a", "b", "c"))
            assert gap > 0.12, (one, two)
            assert max(apart(first[key], second[key]) for key in ("bg", "far", "surfaceSolid")) > 0.02, (one, two)
