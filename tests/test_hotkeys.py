"""Запись горячих клавиш из окна настроек."""

import pytest

from nigimi.system.hotkeys import ANY, KEYS, MODS, from_event, parse

CTRL, ALT, SHIFT, WIN, PAD = 0x04000000, 0x08000000, 0x02000000, 0x10000000, 0x20000000


@pytest.mark.parametrize("key, scan, held, text", [
    (0x4E, 0x31, CTRL | ALT, "Ctrl+Alt+N"),
    (0x0422, 0x31, CTRL | ALT, "Ctrl+Alt+N"),  # русская раскладка: на месте N буква «Т»
    (0x31, 0x02, CTRL, "Ctrl+1"),
    (0x31, 0x4F, CTRL | PAD, "Ctrl+Num1"),
    (0x01000038, 0x43, 0, "F9"),
    (0x01000006, 0x152, SHIFT | WIN, "Shift+Win+Insert"),
    (0x7C, 0x2B, SHIFT, "Shift+\\"),       # с Shift эта клавиша печатает «|»
    (0x2F, 0x2B, SHIFT, "Shift+\\"),       # а на русской раскладке «/»
    (0x0416, 0x27, CTRL, "Ctrl+;"),        # «Ж»
    (0x21, 0x02, SHIFT, "Shift+1"),        # «!»
    (0x3C, 0x56, SHIFT, "Shift+<\\"),
    (0x01000004, 0x1C, CTRL, "Ctrl+Enter"),
    (0x01000002, 0x0F, SHIFT, "Shift+Tab"),
    (0x01000013, 0x148, ALT, "Alt+Up"),
    (0x01000007, 0x153, CTRL, "Ctrl+Delete"),
    (0x2B, 0x4E, SHIFT | PAD, "Shift+NumPlus"),
    (0x01000009, 0x137, 0, "PrintScreen"),
    (0x01000030 + 12, 0x64, 0, "F13"),
])
def test_event_becomes_text(key, scan, held, text):
    assert from_event(key, scan, held) == text
    assert parse(text)


@pytest.mark.parametrize("key, scan, held", [
    (0x4E, 0x31, 0),            # просто буква перехватила бы её во всех программах
    (0x01000021, 0x1D, CTRL),   # пока нажат только Ctrl
    (0x7C, 0x2B, 0),
    (0x01000004, 0x1C, 0),
    (0x01000013, 0x148, 0),
])
def test_unfit_event_is_ignored(key, scan, held):
    assert from_event(key, scan, held) == ""


def test_single_keys():
    """Хватит и одной клавиши, если ею не пишут. В открытом меню звуков годится любая."""
    assert from_event(0x35, 0x4C, PAD) == "Num5" and from_event(0x01000010, 0x147, 0) == "Home"
    assert parse("1", ANY) == (0, 0x31) and parse("Esc", ANY) == (0, 0x1B)


def test_every_key_goes_with_every_modifier():
    """Сочетание хранится текстом через «+»: у каждой клавиши своё имя, и оно читается обратно."""
    assert len(set(KEYS.values())) == len(KEYS) and not any("+" in name for name in KEYS)
    for mod, bit in MODS.items():
        for name, code in KEYS.items():
            assert parse(f"{mod}+{name}") == (bit, code)
    assert parse("Shift+Key183") == (0x4, 183)  # безымянные кнопки игровых клавиатур


@pytest.mark.parametrize("text", ["", "N", "Ctrl+", "Ctrl+Ы", "Hyper+N"])
def test_bad_text(text):
    with pytest.raises(ValueError):
        parse(text)
