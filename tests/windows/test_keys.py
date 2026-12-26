"""Горячие клавиши на настоящей Windows: нажатия идут через саму систему, как с клавиатуры."""

import ctypes
import subprocess
import sys
import time
from ctypes import wintypes as w
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_sound import Desk, click, field_of

from nigimi.sound import keys as radio
from nigimi.system import hotkeys, tools, winapi

ENGLISH, RUSSIAN, GERMAN = "00000409", "00000419", "00000407"
SCANS = {"Ctrl": 0x1D, "Alt": 0x38, "Shift": 0x2A, "Win": 0x15B}


def strike(*scans):
    """Нажимает клавиши по их местам, как настоящая клавиатура: букву выбирает раскладка."""
    for scan, up in [(one, 0) for one in scans] + [(one, radio.UP) for one in reversed(scans)]:
        event = radio.INPUT(1)
        event.body.key = radio._KEY(0, scan & 0xFF, radio.SCAN | up | (radio.EXTENDED if scan & 0x100 else 0), 0, None)
        assert winapi.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) == 1
        time.sleep(0.01)


def test_every_key_fires(report):
    """Каждая клавиша с Shift. Цифры справа с Ctrl: с Shift Windows сама превращает их в стрелки."""
    fired = []
    keys = hotkeys.Hotkeys(fired.append)
    wanted = {name: ("Ctrl+" if name[:-1] == "Num" and name[-1] in "0123456789." or name in ("Clear", "F12") else "Shift+") + name
              for name in hotkeys.KEYS}
    errors = keys.set(wanted)
    silent = []
    for name, code in hotkeys.KEYS.items():
        fired.clear()
        mod = wanted[name].split("+")[0]
        if spot := radio.SPOTS.get(name, 0x153 if name == "Delete" else 0):
            strike(SCANS[mod], spot)
        else:
            tools.press(0x11 if mod == "Ctrl" else 0x10, code)
        until = time.monotonic() + 1
        while not fired and time.monotonic() < until:
            time.sleep(0.005)
        if fired != [name]:
            silent.append((name, list(fired)))
    if winapi.user32.GetKeyState(0x14) & 1:
        tools.press(0x14)
    keys.close()
    report(f"сочетаний {len(wanted)}, Windows не отдала: {errors}, не сработали: {silent}")
    assert not silent and not errors


@pytest.fixture()
def deaf():
    """Окно впереди, при котором Windows чужих сочетаний не разбирает."""
    child = subprocess.Popen([sys.executable, str(HERE / "fake_deaf.py")], stdout=subprocess.PIPE, text=True)
    window = int(child.stdout.readline())
    for _ in range(20):
        tools.press(0x12)  # после этого Windows разрешает вывести окно вперёд
        winapi.user32.SetForegroundWindow(w.HWND(window))
        time.sleep(0.2)
        if winapi.user32.GetForegroundWindow() == window:
            break
    yield window
    child.kill()
    child.wait()


def windows_hears(mods, code, *scans):
    """Доходит ли сочетание обычным путём, через RegisterHotKey."""
    user32, message = winapi.user32, w.MSG()
    assert user32.RegisterHotKey(None, 1, mods | 0x4000, code)
    strike(*scans)
    time.sleep(0.2)
    heard = user32.PeekMessageW(ctypes.byref(message), None, hotkeys.WM_HOTKEY, hotkeys.WM_HOTKEY, 1)
    user32.UnregisterHotKey(None, 1)
    return bool(heard)


def test_game_does_not_swallow_keys(deaf, report):
    """Игра запретила Windows разбирать сочетания, а наши всё равно срабатывают, и ровно один раз."""
    winapi.user32.GetForegroundWindow.restype = ctypes.c_void_p
    assert winapi.user32.GetForegroundWindow() == deaf
    ctrl, alt, shift, film, f9 = SCANS["Ctrl"], SCANS["Alt"], SCANS["Shift"], 0x2F, 0x43
    usual = windows_hears(hotkeys.MODS["ctrl"] | hotkeys.MODS["alt"], 0x56, ctrl, alt, film)
    fired, playing = [], [True]
    keys = hotkeys.Hotkeys(fired.append, lambda: playing[0])
    errors = keys.set({"film": "Ctrl+Alt+V", "strip": "F9", "again": "F9"})

    def after(*scans):
        fired.clear()
        strike(*scans)
        time.sleep(0.2)
        return list(fired)

    seen = {"сочетание": after(ctrl, alt, film), "ещё раз": after(ctrl, alt, film), "одна клавиша": after(f9),
            "бежит с Shift": after(shift, f9), "крадётся с Ctrl": after(ctrl, f9)}
    playing[0] = False
    seen["Shift, но не в игре"] = after(shift, f9)
    keys.close()
    report(f"обычный способ здесь слышит: {usual}, наш: {seen}, ошибки: {errors}")
    assert not usual, "окно не мешает сочетаниям, проверка ничего не доказывает"
    assert seen == {"сочетание": ["film"], "ещё раз": ["film"], "одна клавиша": ["strip"], "бежит с Shift": ["strip"],
                    "крадётся с Ctrl": ["strip"], "Shift, но не в игре": []}
    assert errors == {"again": "twice"}


@pytest.fixture()
def desk():
    one = Desk("")
    yield one
    one.app.finish()


def test_any_combo_can_be_recorded(desk, report):
    """Щёлкнуть по полю, нажать сочетание, спрятать окно, нажать ещё раз: действие сработало."""
    user32, program = winapi.user32, desk.app
    user32.LoadKeyboardLayoutW.restype = user32.GetForegroundWindow.restype = ctypes.c_void_p
    done = []
    program._key = done.append
    program.app.open("settings", "keys")
    desk.rest(1.0)
    tools.press(0x12)  # после этого Windows разрешает вывести окно вперёд
    program.window.requestActivate()
    desk.wait(lambda: user32.GetForegroundWindow() == int(program.window.winId()), 5)
    program.settings.set("hotkey_strip", "Ctrl+Alt+M")
    desk.rest(0.2)
    field = field_of(program.window, "Ctrl+Alt+M")
    cases = [(ENGLISH, "Shift+\\", 0x2B), (RUSSIAN, "Shift+\\", 0x2B), (RUSSIAN, "Ctrl+;", 0x27), (RUSSIAN, "Alt+.", 0x34),
             (GERMAN, "Ctrl+Alt+Z", 0x15), (GERMAN, "Shift+/", 0x2B), (ENGLISH, "Shift+Enter", 0x1C), (ENGLISH, "Shift+Tab", 0x0F),
             (ENGLISH, "Ctrl+Up", 0x148), (ENGLISH, "Shift+Backspace", 0x0E), (ENGLISH, "Ctrl+Num/", 0x135),
             (ENGLISH, "Shift+<\\", 0x56), (ENGLISH, "Shift+`", 0x29), (ENGLISH, "Ctrl+Space", 0x39), (ENGLISH, "F13", 0x64),
             (ENGLISH, "ScrollLock", 0x46), (ENGLISH, "Ctrl+Alt+Shift+Delete", 0x153)]
    wrong = []
    for layout, combo, scan in cases:
        user32.LoadKeyboardLayoutW(layout, 1)
        program.settings.set("hotkey_strip", "")
        desk.rest(0.1)
        click(program.window, field, 60)
        assert field.property("recording"), (layout, combo, wrong)
        held = [SCANS[name] for name in combo.split("+")[:-1]]
        strike(*held, scan)
        desk.rest(0.3)
        got = program.config["hotkey_strip"]
        if field.property("recording"):
            strike(0x01)
            desk.rest(0.1)
        done.clear()
        strike(*held, scan)
        desk.rest(0.3)
        if got != combo or done != ["strip"]:
            wrong.append((layout, combo, got, list(done), dict(program.app._key_errors)))
    user32.LoadKeyboardLayoutW(ENGLISH, 1)
    report(f"записано и сработало сочетаний: {len(cases) - len(wrong)} из {len(cases)}, не вышло: {wrong}")
    assert not wrong

    # одна буква не подходит, и поле сразу говорит почему
    program.settings.set("hotkey_strip", "")
    desk.rest(0.1)
    click(program.window, field, 60)
    strike(0x2B)
    desk.rest(0.2)
    assert field.property("recording") and field.property("refused")
    strike(0x01)
