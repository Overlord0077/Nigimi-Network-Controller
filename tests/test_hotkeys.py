"""Запись горячих клавиш из окна настроек."""

import pytest

from nigimi.system.hotkeys import ANY, KEYS, MODS, REPEAT, Chords, from_event, parse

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


CODES = {"Ctrl": 0x11, "RightCtrl": 0xA3, "Alt": 0x12, "Shift": 0x10, "Win": 0x5B, "S": 0x53, "F9": 0x78, "1": 0x31}


class Board:
    """Клавиатура: помнит время и рассказывает, что сработало."""

    def __init__(self, **wanted):
        self.chords, self.now = Chords(), 100.0
        self.chords.wanted = {parse(text, ANY): name for name, text in wanted.items()}

    def down(self, *names, held=0, loose=False):
        fired = []
        for name in names:
            self.now += 0.05
            if done := self.chords.key(CODES[name], False, self.now, held, loose):
                fired.append(done)
        return fired

    def up(self, *names):
        for name in names:
            self.now += 0.05
            assert not self.chords.key(CODES[name], True, self.now)


def test_chord_is_heard_in_the_keyboard_itself():
    board = Board(menu="Ctrl+Alt+S", film="F9")
    assert board.down("Ctrl", "Alt", "S") == ["menu"]
    assert board.down("S", "S") == []  # клавишу держат, она повторяется
    board.up("S")
    assert board.down("S") == ["menu"]
    board.up("S", "Alt", "Ctrl")
    assert board.down("S") == [] and board.down("F9") == ["film"]


def test_only_the_game_forgives_a_held_shift():
    board = Board(film="F9", other="Shift+F9", menu="Ctrl+Alt+S")
    assert board.down("Ctrl", "F9") == []  # в обычной программе у Ctrl+F9 свой смысл
    board.up("F9")
    assert board.down("F9", loose=True) == ["film"]
    board.up("F9")
    assert board.down("Shift", "F9", loose=True) == ["other"]  # из подходящих берём самое точное
    board.up("F9", "Ctrl", "Shift")
    assert board.down("Shift", "Ctrl", "S", loose=True) == []  # без Alt это не наше
    board.up("S")
    assert board.down("Alt", "S", loose=True) == ["menu"]


def test_lost_release_does_not_break_the_key():
    """Отпускание могло достаться экрану блокировки: через секунду клавиша снова работает, а Ctrl не залипает."""
    board = Board(film="F9", other="Ctrl+F9")
    assert board.down("Ctrl", "F9") == ["other"]
    board.now += REPEAT * 3
    assert board.down("F9") == ["film"]


def test_windows_knows_better_what_is_held():
    """Ctrl нажали, пока клавиатуру слышал только защищённый экран: верим самой Windows."""
    assert Board(other="Ctrl+F9").down("F9", held=MODS["ctrl"]) == ["other"]
