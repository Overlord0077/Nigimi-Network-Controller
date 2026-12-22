"""Полоска поверх игры на настоящей Windows: подставная GTA, рядом её лаунчер и программа целиком."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def played(tmp_path_factory):
    folder = Path(os.environ.get("NIGIMI_SHOTS") or tmp_path_factory.mktemp("play")).resolve()
    done = subprocess.run([sys.executable, str(HERE / "play.py"), str(folder)], capture_output=True, text=True, timeout=240)
    assert (folder / "result.json").exists(), done.stdout + done.stderr
    return json.loads((folder / "result.json").read_text(encoding="utf-8"))


def test_the_game_is_followed_not_its_launcher(played, report):
    report(f"подставная игра: {json.dumps(played, ensure_ascii=False)}")
    pids, seen = played["pids"], played["in_game"]
    assert pids["launcher"] > pids["game"]  # раньше выбирался тот, у кого номер больше
    assert seen["game"][:2] == [pids["game"], "GTA5.exe"]
    assert seen["fps"] > 5 and seen["active"]


def test_strip_replaces_the_panel(played):
    """Тонкая полоска по центру сверху, а большой панели над игрой нет."""
    seen, (width, _height, ratio) = played["in_game"], played["screen"]
    assert seen["mode"] == "strip" and list(seen["seen"]) == ["strip"]
    left, top, right, bottom = seen["seen"]["strip"]
    assert top == 8 and bottom - top < 50 * ratio and abs(left + right - width * ratio) <= 2
    assert played["back"]["seen"] == seen["seen"]


def test_strip_steps_aside(played):
    assert played["mouse_near"]["shy"] and not played["in_game"]["shy"] and not played["back"]["shy"]


def test_strip_is_set_up_live(played):
    """Пока открыты настройки, полоска лежит на экране и сразу переезжает."""
    before, after = played["setting_up"], played["moved"]
    assert before["editing"] and list(before["seen"]) == ["strip"] and before["seen"]["strip"][1] == 8
    left, top, _right, bottom = after["seen"]["strip"]
    assert left == 8 and top > played["screen"][1] * played["screen"][2] / 2 and bottom > top
    assert not played["elsewhere"]["editing"] and "strip" not in played["elsewhere"]["seen"]


def test_launcher_alone_is_not_a_game(played):
    """Игру закрыли, лаунчер остался: режим выключился, на рабочий стол вернулась панель."""
    seen = played["closed"]
    assert seen["game"] is None and not seen["active"] and list(seen["seen"]) == ["panel"]
