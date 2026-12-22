import json

import pytest

from nigimi.system import games, winapi
from nigimi.system.games import Detector, Game


def acf(number, name, folder):
    return f'"AppState"\n{{\n\t"appid"\t\t"{number}"\n\t"name"\t\t"{name}"\n\t"installdir"\t\t"{folder}"\n}}\n'


def test_steam_library(tmp_path):
    main, second = tmp_path / "Steam", tmp_path / "Игры" / "SteamLibrary"
    for root in (main, second):
        (root / "steamapps").mkdir(parents=True)
    escaped = str(second).replace("\\", "\\\\")
    (main / "steamapps" / "libraryfolders.vdf").write_text(
        f'"libraryfolders"\n{{\n\t"0"\n\t{{\n\t\t"path"\t\t"{main}"\n\t}}\n\t"1"\n\t{{\n\t\t"path"\t\t"{escaped}"\n\t}}\n}}\n',
        encoding="utf-8")
    (main / "steamapps" / "appmanifest_730.acf").write_text(acf(730, "Counter-Strike 2", "CS2"), encoding="utf-8")
    (main / "steamapps" / "appmanifest_431960.acf").write_text(acf(431960, "Wallpaper Engine", "wp"), encoding="utf-8")
    (second / "steamapps" / "appmanifest_252490.acf").write_text(acf(252490, "Rust", "Rust"), encoding="utf-8")
    found = {g.name: g for g in games.steam(str(main))}
    assert set(found) == {"Counter-Strike 2", "Rust"}
    assert found["Rust"].folder == str(second / "steamapps" / "common" / "Rust").lower()


def test_epic_library(tmp_path):
    (tmp_path / "a.item").write_text(json.dumps({"DisplayName": "Fortnite", "InstallLocation": str(tmp_path),
                                                 "LaunchExecutable": "bin/game.exe", "AppCategories": ["games"]}))
    (tmp_path / "b.item").write_text(json.dumps({"DisplayName": "Unreal", "InstallLocation": str(tmp_path),
                                                 "AppCategories": ["engines"]}))
    (tmp_path / "broken.item").write_text("{")
    assert [g.name for g in games.epic(tmp_path)] == ["Fortnite"]


def test_detector_matches():
    detector = Detector()
    detector.configure([Game("Rust", r"d:\steam\steamapps\common\rust", "steam"),
                        Game("Моя игра", "", "custom", r"e:\игра\my.exe")], {r"C:\Games\cs2.exe"})
    assert detector.match(r"D:\Steam\steamapps\common\Rust\RustClient.exe") == "Rust"
    assert detector.match(r"D:\Steam\steamapps\common\Rust\EasyAntiCheat_EOS_Setup.exe") is None
    assert detector.match(r"D:\Steam\steamapps\common\Rust Tools\tool.exe") is None
    assert detector.match(r"E:\Игра\my.exe") == "Моя игра"
    assert detector.match(r"C:\Games\cs2.exe") is None
    assert detector.match(r"C:\Other\cs2.exe") == "Counter-Strike 2"
    assert detector.match("") is None


# --- какая из программ сама игра ------------------------------------------------------------------------------------------

GTA = r"D:\Steam\steamapps\common\Grand Theft Auto V"
LIBRARY = [Game("Grand Theft Auto V", GTA.lower(), "steam"), Game("Моя игра", r"e:\игра", "gog")]


@pytest.fixture()
def pc(monkeypatch):
    """Выдуманный компьютер: программы, их окна, память и то, что сейчас впереди."""

    class Pc:
        def __init__(self) -> None:
            self.paths: dict[int, str] = {}
            self.parents: dict[int, int] = {}
            self.windows: set[int] = set()
            self.weight: dict[int, int] = {}
            self.front, self.full, self.state = 0, False, 0
            self.detector = Detector()
            self.detector.configure(LIBRARY, set())

        def run(self, pid, path, parent=0, window=True, weight=10):
            self.paths[pid], self.parents[pid], self.weight[pid] = path, parent, weight
            if window:
                self.windows.add(pid)

        def processes(self):
            return {pid: (path.lower().rsplit("\\", 1)[-1], self.parents[pid]) for pid, path in self.paths.items()}

        def find(self):
            found = self.detector.find()
            return found and (found[0], found[2])

    pc = Pc()
    monkeypatch.setattr(winapi, "WINDOWS", True)
    monkeypatch.setattr(winapi, "processes", pc.processes)
    monkeypatch.setattr(winapi, "process_path", lambda pid: pc.paths.get(pid, ""))
    monkeypatch.setattr(games.screen, "windowed", lambda: pc.windows)
    monkeypatch.setattr(games.screen, "front", lambda: (pc.front * 10, pc.front))
    monkeypatch.setattr(games.screen, "covers", lambda window: pc.full)
    monkeypatch.setattr(games, "fullscreen_pid", lambda: pc.state)
    monkeypatch.setattr(games, "_weight", lambda pid: pc.weight.get(pid, 0))
    return pc


def test_launcher_with_a_bigger_number_is_not_the_game(pc):
    """Так было у живого человека: лаунчер запустился позже, и программа следила за ним, а не за GTA."""
    pc.run(100, GTA + r"\GTA5.exe", weight=4000)
    pc.run(900, GTA + r"\PlayGTAV.exe", window=False)
    pc.run(901, GTA + r"\GTA5_BE.exe")
    pc.front = 901
    assert pc.find() == (100, "GTA V") and pc.detector.sure


def test_helper_without_a_window_is_not_a_game(pc):
    pc.run(900, GTA + r"\PlayGTAV.exe", window=False)
    assert pc.find() is None and not pc.detector.sure


def test_the_one_in_front_wins_then_the_heaviest(pc):
    pc.run(10, r"E:\Игра\start.exe", weight=90)
    pc.run(20, r"E:\Игра\bin\main.exe", weight=3000)
    assert pc.find() == (20, "Моя игра")
    pc.front = 10
    assert pc.find() == (10, "Моя игра")


def test_unknown_game_is_a_guess(pc):
    """Незнакомую программу во весь экран считаем игрой, но режим ради неё сам не включится."""
    pc.run(30, r"D:\Games\Foo\Foo-Win64-Shipping.exe")
    pc.front = 30
    assert pc.find() is None
    pc.full = True
    assert pc.find() == (30, "Foo") and not pc.detector.sure
    pc.front, pc.full = 0, False  # свернули
    assert pc.find() == (30, "Foo")
    del pc.paths[30]
    assert pc.find() is None


@pytest.mark.parametrize("path", [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Windows\explorer.exe",
                                  r"C:\Windows\SystemApps\Lock\LockApp.exe", r"C:\Apps\SnippingTool.exe"])
def test_full_screen_does_not_mean_game(pc, path):
    pc.run(40, path)
    pc.front, pc.full = 40, True
    assert pc.find() is None


def test_exclusive_full_screen_is_a_game(pc):
    pc.run(50, r"D:\Old\quake.exe")
    pc.front, pc.full, pc.state = 50, True, 50
    assert pc.find() == (50, "quake") and pc.detector.sure


# --- папки, которые нельзя трогать ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("path,folder", [
    (r"D:\RP\cef\ui.exe", r"d:\rp"), (r"C:\Program Files\Rockstar Games\Launcher\Launcher.exe",
                                     r"c:\program files\rockstar games\launcher"),
    (r"C:\Users\Me\AppData\Local\FiveM\FiveM.app\data\FiveM.exe", r"c:\users\me\appdata\local\fivem"),
    (r"D:\Steam\steamapps\common\Rust\RustClient.exe", r"d:\steam\steamapps\common\rust"),
    (r"C:\Windows\System32\svchost.exe", ""), (r"D:\game.exe", ""), ("", "")])
def test_home_of_a_program(path, folder):
    assert games.home(path) == folder


def test_rooms_of_the_running_game(pc):
    """Закрыты папки самой игры, того, кто её поднял, её помощников и клиента сервера, даже если он запущен отдельно."""
    pc.run(5, r"D:\Games\RAGEMP\ragemp_v.exe")
    pc.run(6, r"C:\Program Files (x86)\Steam\steam.exe")
    pc.run(7, r"D:\GTA5RP\cef\game_ui.exe", parent=9)
    pc.run(8, r"D:\CS\bin\cs2.exe", parent=6)
    pc.run(9, GTA + r"\GTA5.exe", parent=5)
    pc.run(12, r"C:\Program Files\Editor\editor.exe")
    assert games.rooms((9, pc.paths[9], "GTA V"), LIBRARY) == [GTA.lower(), r"d:\games\ragemp", r"d:\gta5rp"]
    del pc.paths[5], pc.paths[7]
    assert games.rooms((8, pc.paths[8], "CS2"), LIBRARY) == [r"d:\cs"]
    assert games.rooms(None, LIBRARY) == []
