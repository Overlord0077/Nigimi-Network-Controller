"""Мини-панель на настоящей Windows: рабочий стол, настройки, мышь и подставная GTA, рядом с которой живёт её лаунчер."""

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


def test_old_choice_is_on_the_desktop(played, report):
    """Человек выбрал строку слева сверху ещё в прошлой версии: она и лежит на столе, и в настройках та же самая."""
    report(f"мини-панель: {json.dumps(played, ensure_ascii=False)}")
    desk, ratio = played["desktop"], played["screen"][2]
    assert desk["where"] == "desk" and desk["kind"] == "row" and desk["place"] == "tl"
    left, top, right, bottom = desk["box"]
    assert (left, top) == (4, 4) and right - left > 8 * (bottom - top) and bottom - top < 50 * ratio
    assert played["setting_up"]["editing"] and played["setting_up"]["box"] == played["closed_settings"]["box"] == desk["box"]


def test_look_changes_on_the_screen(played):
    before, after = played["setting_up"]["box"], played["card"]["box"]
    assert played["card"]["kind"] == "card" and after[:2] == before[:2]
    assert after[3] - after[1] > 1.5 * (before[3] - before[1])


def test_mouse_moves_it_and_opens_the_menu(played):
    assert played["desktop"]["takes_mouse"]
    assert played["menu"] == {"opened": True, "whole": True, "closed": True}  # панель не лезет поверх своего меню
    before, after = played["closed_settings"]["box"], played["dragged"]["box"]
    assert abs(after[0] - before[0] - 420) <= 6 and abs(after[1] - before[1] - 260) <= 6
    assert played["dragged"]["place"].count(":") == 2


def test_the_game_is_followed_not_its_launcher(played):
    pids, seen = played["pids"], played["in_game"]
    assert pids["launcher"] > pids["game"]  # раньше выбирался тот, у кого номер больше
    assert seen["game"][:2] == [pids["game"], "GTA5.exe"] and seen["fps"] > 5 and seen["active"]


def test_same_panel_in_the_game(played):
    """В игре она там же и такая же, как её поставили, но мышь проходит насквозь."""
    desk, seen = played["dragged"], played["in_game"]
    assert seen["where"] == "game" and (seen["kind"], seen["place"]) == (desk["kind"], desk["place"])
    assert seen["box"] == desk["box"] and not seen["takes_mouse"]
    assert played["mouse_near"]["shy"] and not seen["shy"]


def test_auto_takes_the_free_place(played):
    seen, (width, _height, ratio) = played["auto"], played["screen"]
    left, top, right, _bottom = seen["box"]
    assert top == 4 and abs(left + right - width * ratio) <= 2


def test_launcher_alone_is_not_a_game(played):
    """Игру закрыли, лаунчер остался: режим выключился, а панель никуда не делась."""
    seen = played["closed_game"]
    assert seen["game"] is None and not seen["active"] and seen["box"] and seen["takes_mouse"]
