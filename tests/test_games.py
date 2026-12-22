import json

from nigimi.system import games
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
