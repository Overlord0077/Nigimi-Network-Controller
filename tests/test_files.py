"""Карта диска, запреты на удаление, занятый кэш и автозагрузка."""

import os
import struct
import threading
import time

import pytest

from nigimi.core.journal import Journal
from nigimi.system import cleanup, files, registry, startup, winapi
from nigimi.system.files import MB, Folder, Map, guard

GAMES = ["d:\\steam\\steamapps\\common\\gta v", ""]
HOME = "C:\\Users\\Me"


@pytest.mark.parametrize("path,why", [
    ("C:\\", "system"), ("C:\\Windows\\Temp\\x", "system"), ("C:\\pagefile.sys", "system"), ("C:\\Program Files\\Some", "system"),
    ("C:\\Users\\Other\\Videos\\a.mp4", "system"), ("C:\\Users", "system"), ("C:\\Users\\Me", "home"),
    ("C:\\Users\\Me\\Documents", "home"), ("C:\\Users\\Me\\AppData\\Local\\X", "home"), ("C:\\Users\\Me\\ntuser.dat", "home"),
    ("D:\\steam", "game"), ("D:\\Steam\\steamapps\\common\\GTA V\\x64a.rpf", "game"),
    ("C:\\Users\\Me\\Videos\\a.mp4", ""), ("C:\\Users\\Me\\old project", ""), ("D:\\backup.zip", ""), ("D:\\steamold", "")])
def test_what_may_be_deleted(path, why):
    assert guard(path, GAMES, HOME) == why


def drawn() -> Map:
    chart = Map("D:\\")
    chart.tree = Folder("D:\\", 1000 * MB, 9, 100 * MB, [
        Folder("Videos", 700 * MB, 5, 0, [Folder("Old", 700 * MB, 5, 700 * MB)]), Folder("Docs", 200 * MB, 3, 200 * MB)])
    chart._big = [(400 * MB, "D:\\Videos\\Old\\a.mp4"), (300 * MB, "D:\\Videos\\Old\\b.mp4"), (150 * MB, "D:\\Docs\\c.zip")]
    return chart


def test_deleted_file_leaves_every_folder_above():
    chart = drawn()
    chart.forget("D:\\Videos\\Old\\A.mp4")
    assert [chart.find(p).size // MB for p in ("D:\\", "D:\\Videos", "d:\\videos\\old")] == [600, 300, 300]
    assert [path for _size, path in chart.big()] == ["D:\\Videos\\Old\\b.mp4", "D:\\Docs\\c.zip"]


def test_deleted_folder_takes_its_files_along():
    chart = drawn()
    chart.forget("D:\\Videos")
    assert chart.find("D:\\").size == 300 * MB and chart.find("D:\\Videos") is None
    assert [path for _size, path in chart.big()] == ["D:\\Docs\\c.zip"]
    chart.forget("D:\\Нет такой")
    assert chart.find("D:\\").size == 300 * MB


def test_sizes_add_up_and_links_are_not_followed(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "SMALL", 1000)
    monkeypatch.setattr(files, "BIG", 5000)
    for name, size in (("a/big.bin", 6000), ("a/b/c.bin", 3000), ("small/x.bin", 10), ("game/y.bin", 9000)):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"0" * size)
    (tmp_path / "loop").symlink_to(tmp_path, target_is_directory=True)
    chart = Map(str(tmp_path), [str(tmp_path / "game")])
    assert chart.build() and chart.skipped
    assert (chart.tree.size, chart.tree.files, chart.tree.rest) == (9010, 3, 10)
    assert [(f.name, f.size) for f in chart.tree.folders] == [("a", 9000)]
    assert [size for size, _path in chart.big()] == [6000]
    assert not Map(str(tmp_path)).build(stopped=lambda: True)


def test_open_browser_keeps_its_cache():
    item = cleanup.Item("browsers", "globe", (), checked=False, busy=("chrome.exe",))
    assert cleanup.in_use(item, {"chrome.exe", "steam.exe"}) and not cleanup.in_use(item, {"steam.exe"})
    assert not cleanup.in_use(cleanup.Item("temp", "file", ()), {"chrome.exe"})


# --- автозагрузка -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("command,path", [
    ('"C:\\Program Files\\App\\app.exe" --hidden', "C:\\Program Files\\App\\app.exe"),
    ("C:\\Program Files\\App\\app.exe /tray", "C:\\Program Files\\App\\app.exe"),
    ("rundll32 x,y", "rundll32")])
def test_program_from_the_command(command, path):
    assert startup.program(command) == path


@pytest.fixture
def flags(monkeypatch):
    """Переключатели автозагрузки вместо реестра."""
    table = {}
    monkeypatch.setattr(registry, "read", lambda hive, path, name: table.get((hive, path, name)))
    monkeypatch.setattr(registry, "write", lambda hive, path, name, value, kind: table.update({(hive, path, name): (value, kind)}))
    monkeypatch.setattr(registry, "restore", lambda hive, path, name, before: table.pop((hive, path, name), None) if before is None
                        else table.update({(hive, path, name): tuple(before)}))
    return table


def test_startup_switch_and_back(flags):
    journal = Journal()
    box, key = startup.StartupBox(journal), "HKCU|Run|Discord"
    box.set(key, "Discord", False)
    (value, kind), = flags.values()
    assert kind == 3 and len(value) == 12 and struct.unpack("<I", value[:4]) == (3,) and not startup.switched_on(value)
    assert journal.active("startup", key)["before"] is None
    box.set(key, "Discord", True)
    assert not flags and journal.active("startup", key) is None


def test_program_switched_off_by_hand_returns_to_that(flags):
    """Человек выключил её ещё до нас: откат обязан вернуть «выключено», а не «включено»."""
    old = bytes([3, 0, 0, 0]) + bytes(8)
    flags["HKCU", f"{startup.APPROVED}\\Run", "Steam"] = (old, 3)
    journal = Journal()
    startup.StartupBox(journal).set("HKCU|Run|Steam", "Steam", True)
    assert startup.switched_on(next(iter(flags.values()))[0])
    startup.undo(journal.active("startup", "HKCU|Run|Steam"))
    assert bytes(next(iter(flags.values()))[0]) == old


def test_running_game_files_stay_closed():
    try:
        winapi.keep_closed(["D:\\Games\\GTA", "", "C:\\"])
        assert not winapi.may_open("d:\\games\\gta\\GTA5.exe")
        assert winapi.may_open("D:\\Games\\GTA2\\x.exe") and winapi.may_open("C:\\Windows\\explorer.exe")
    finally:
        winapi.keep_closed([])
    assert winapi.may_open("D:\\Games\\GTA\\GTA5.exe")


def test_slow_disk_is_asked_in_parallel(tmp_path, monkeypatch):
    """Диск отвечает медленно: подключаются ещё потоки, а размеры всё равно сходятся."""
    for a in range(12):
        for b in range(12):
            folder = tmp_path / f"a{a}" / f"b{b}"
            folder.mkdir(parents=True)
            (folder / "file").write_bytes(b"x" * (a + 1))
    real, crew = os.scandir, set()

    def slow(path):
        crew.add(threading.get_ident())
        time.sleep(0.01)
        return real(path)

    monkeypatch.setattr(files.os, "scandir", slow)
    chart = Map(str(tmp_path))
    assert chart.build()
    assert (chart.tree.size, chart.tree.files) == (12 * sum(range(1, 13)), 144) == (chart.seen, chart.files)
    assert len(crew) > 1


def test_broken_folder_does_not_hang(tmp_path, monkeypatch):
    (tmp_path / "a").mkdir()
    chart = Map(str(tmp_path))
    monkeypatch.setattr(chart, "_open", lambda _step, _big: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        chart.build()
