"""Запись горячих клавиш из окна настроек."""

import pytest

from nigimi.system.hotkeys import ANY, HANDY, from_event, parse

CTRL, ALT, SHIFT, WIN, PAD = 0x04000000, 0x08000000, 0x02000000, 0x10000000, 0x20000000


@pytest.mark.parametrize("key, scan, held, text", [
    (0x4E, 0x31, CTRL | ALT, "Ctrl+Alt+N"),
    (0x0422, 0x31, CTRL | ALT, "Ctrl+Alt+N"),  # русская раскладка: на месте N буква «Т»
    (0x31, 0x02, CTRL, "Ctrl+1"),
    (0x31, 0x4F, CTRL | PAD, "Ctrl+Num1"),
    (0x01000038, 0x43, 0, "F9"),
    (0x01000006, 0x152, SHIFT | WIN, "Shift+Win+Insert"),
])
def test_event_becomes_text(key, scan, held, text):
    assert from_event(key, scan, held) == text
    assert parse(text)


@pytest.mark.parametrize("key, scan, held", [
    (0x4E, 0x31, 0),            # просто буква перехватила бы её во всех программах
    (0x01000021, 0x1D, CTRL),   # пока нажат только Ctrl
    (0x01000004, 0x1C, CTRL),   # Enter не поддерживаем
])
def test_unfit_event_is_ignored(key, scan, held):
    assert from_event(key, scan, held) == ""


def test_sounds_may_have_a_single_key():
    """Звуку хватит и одной клавиши, если она не нужна для письма. В открытом меню годится любая."""
    assert from_event(0x35, 0x4C, PAD, HANDY) == "Num5" and from_event(0x35, 0x4C, PAD) == ""
    assert from_event(0x01000010, 0x147, 0, HANDY) == "Home"
    assert from_event(0x4E, 0x31, 0, HANDY) == from_event(0x31, 0x02, 0, HANDY) == ""
    assert parse("1", ANY) == (0, 0x31) and parse("Esc", ANY) == (0, 0x1B)


@pytest.mark.parametrize("text", ["", "N", "Ctrl+", "Ctrl+Ы", "Hyper+N"])
def test_bad_text(text):
    with pytest.raises(ValueError):
        parse(text)
