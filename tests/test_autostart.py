from nigimi.system import autostart


def test_every_old_version_leaves_autostart(monkeypatch):
    run = {
        "NigimiNetworkController": "x",
        "Nigimi Overlord": r'"C:\Program Files\Nigimi Network Controller\Nigimi.exe" --min',
        "script": r'"C:\Python313\pythonw.exe" "D:\Мои проекты\Nigimi.py"',
        "Steam": r'"C:\Program Files (x86)\Steam\steam.exe" -silent',
        "Notes": r"C:\Nigimi wallpapers\viewer.exe",
    }
    monkeypatch.setattr(autostart.registry, "values",
                        lambda hive, path: list(run.items()) if (hive, path) == ("HKCU", autostart.RUN) else [])
    monkeypatch.setattr(autostart.registry, "delete", lambda _hive, _path, name: run.pop(name))
    autostart.forget_old_version()
    assert set(run) == {"Steam", "Notes"}
