"""Файлы из проводника в окно Нигими. Проводник работает с обычными правами, а Нигими с правами администратора."""

import ctypes
import msvcrt
import os
import subprocess
import sys
import time
from ctypes import wintypes as w
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_sound import Desk, save_wave, tone

from nigimi.sound import keys
from nigimi.system import winapi

SOURCE = Path(__file__).resolve().parent / "drag_source.py"
MOVE, DOWN, UP, WHOLE = 0x0001, 0x0002, 0x0004, 0x8000


class STARTUP(ctypes.Structure):  # STARTUPINFOW
    _fields_ = [("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
                *[(name, w.DWORD) for name in ("x", "y", "width", "height", "columns", "rows", "fill", "flags")],
                ("show", w.WORD), ("reserved2", w.WORD), ("reserved3", ctypes.c_void_p),
                ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE)]


class PROCESS(ctypes.Structure):  # PROCESS_INFORMATION
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


class LABEL(ctypes.Structure):  # TOKEN_MANDATORY_LABEL
    _fields_ = [("sid", ctypes.c_void_p), ("attributes", w.DWORD)]


def start_as_usual(args):
    """Запускает программу с обычными правами: копия нашего пропуска, но с уровнем доверия, как у проводника."""
    api = winapi.advapi32
    own, copy, sid = w.HANDLE(), w.HANDLE(), ctypes.c_void_p()
    assert api.OpenProcessToken(w.HANDLE(winapi.kernel32.GetCurrentProcess()), 0x0002 | 0x0008, ctypes.byref(own))
    assert api.DuplicateTokenEx(own, 0x02000000, None, 2, 1, ctypes.byref(copy))
    assert api.ConvertStringSidToSidW("S-1-16-8192", ctypes.byref(sid))
    label = LABEL(sid.value, 0x20)
    assert api.SetTokenInformation(copy, 25, ctypes.byref(label), ctypes.sizeof(label)), ctypes.get_last_error()
    read, write = os.pipe()
    os.set_handle_inheritable(msvcrt.get_osfhandle(write), True)
    out = msvcrt.get_osfhandle(write)
    begin, made = STARTUP(ctypes.sizeof(STARTUP), flags=0x100, stdin=None, stdout=out, stderr=out), PROCESS()
    line = ctypes.create_unicode_buffer(subprocess.list2cmdline(args))
    assert api.CreateProcessAsUserW(copy, None, line, None, None, True, 0, None, None, ctypes.byref(begin),
                                    ctypes.byref(made)), ctypes.get_last_error()
    os.close(write)
    return made, os.fdopen(read, encoding="utf-8", errors="replace")


def mouse(x, y, flags=MOVE):
    """Настоящая мышь: место на экране и что сделать с кнопкой."""
    wide, high = winapi.user32.GetSystemMetrics(0), winapi.user32.GetSystemMetrics(1)
    event = keys.INPUT(0)
    event.body.mouse = keys._MOUSE(int(x * 65536 / wide) + 1, int(y * 65536 / high) + 1, 0, flags | MOVE | WHOLE, 0, None)
    assert winapi.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) == 1


@pytest.fixture()
def desk():
    one = Desk(os.environ.get("NIGIMI_SHOTS", ""))
    yield one
    one.app.finish()


def test_files_dropped_from_explorer_become_sounds(desk, tmp_path, report):
    samples = tone(440, 1.0)
    song, inside = tmp_path / "Гимн.wav", tmp_path / "Мои звуки" / "Марш.wav"
    inside.parent.mkdir()
    for path in (song, inside):
        save_wave(path, samples)
    window, sounds = desk.app.window, desk.app.sounds
    assert desk.app.app.page != "sounds"
    made, said = start_as_usual([sys.executable, "-X", "utf8", str(SOURCE), str(int(window.winId())), str(song), str(inside.parent)])
    try:
        first = said.readline().strip()
        assert first == "5", f"окна с обычными правами достают до нашего, проверка ничего не докажет: {first}"
        desk.rest(2.0)
        spot = window.position() * window.devicePixelRatio()
        x, y = spot.x() + 500, spot.y() + 300
        mouse(60, 60)
        desk.rest(0.2)
        mouse(60, 60, DOWN)
        for step in range(1, 21):
            mouse(60 + (x - 60) * step / 20, 60 + (y - 60) * step / 20)
            desk.rest(0.03)
        desk.rest(0.3)
        mouse(x, y, UP)
        took = desk.wait(lambda: sounds.rows.rowCount() >= 2)
        rows = {row["name"]: row["fresh"] for row in sounds.rows.rows()}
        assert rows == {"Гимн": True, "Марш": True} and desk.app.app.page == "sounds"
        assert sounds.folders == [str(inside.parent)]
        report(f"перетащенные файлы появились через {took:.2f} с, сказала {desk.told[-1]}")
        desk.shot(window, "drop")
    finally:
        mouse(5, 5, UP)
        winapi.kernel32.TerminateProcess(w.HANDLE(made.process), 0)
        said.close()


def test_other_files_do_not_open_the_soundboard(desk, tmp_path):
    (tmp_path / "фото.png").write_bytes(b"x")
    page = desk.app.app.page
    desk.app._dropped([str(tmp_path / "фото.png")])
    desk.rest(0.3)
    assert desk.app.app.page == page and desk.app.sounds.rows.rowCount() == 0


def test_music_is_found_while_a_game_runs(desk, tmp_path, monkeypatch, report):
    """То самое: игра запущена, а новая музыка всё равно попадает в список сама."""
    from nigimi.sound import library

    home = tmp_path / "Загрузки"
    home.mkdir()
    monkeypatch.setattr(library, "own_folders", lambda: [str(home)])
    monkeypatch.setattr(library, "soundpad", list)
    monkeypatch.setattr(type(desk.app.game), "current", property(lambda _self: (4, r"C:\Игра\game.exe", "Игра")))
    save_wave(home / "Первая.wav", tone(300, 1.0))
    desk.app.app.open("sounds", "list")
    sounds = desk.app.sounds
    desk.wait(lambda: sounds.rows.rowCount() == 1 and not sounds.scanning)
    began = time.monotonic()
    save_wave(home / "Скачанная.wav", tone(500, 1.0))
    desk.wait(lambda: sounds.rows.rowCount() == 2)
    report(f"скачанный файл появился сам через {time.monotonic() - began:.1f} с")
    assert next(row for row in sounds.rows.rows() if row["name"] == "Скачанная")["fresh"]
