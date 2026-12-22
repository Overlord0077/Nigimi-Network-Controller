import json

import pytest

from nigimi.core import paths
from nigimi.core.config import DEFAULTS, Config
from nigimi.core.journal import Journal


def test_config_survives_restart():
    config = Config()
    seen = []
    config.listen(lambda key, value: seen.append((key, value)))
    config["theme"] = "tomb"
    config["theme"] = "tomb"
    config["rules"] = [{"path": r"C:\Игра\a.exe", "mute": True}]
    assert seen[0] == ("theme", "tomb") and len(seen) == 2
    again = Config()
    assert again["theme"] == "tomb"
    assert again["rules"][0]["path"] == r"C:\Игра\a.exe"


def test_config_ignores_garbage():
    file = paths.user_dir() / "config.json"
    file.write_text(json.dumps({"theme": 5, "language": "de", "чужое": 1, "mini_opacity": 1}), encoding="utf-8")
    config = Config()
    assert config["theme"] == DEFAULTS["theme"]
    assert config["language"] == "de"
    with pytest.raises(ValueError):
        config["theme"] = 7
    with pytest.raises(ValueError):
        config["нет такой"] = 7
    file.write_text("{оборвано", encoding="utf-8")
    assert Config()["theme"] == DEFAULTS["theme"]
    assert (paths.user_dir() / "config.broken.json").exists()


def test_values_are_copies():
    config = Config()
    config["rules"].append("мусор")
    assert config["rules"] == []


def test_journal_keeps_first_state():
    journal = Journal()
    first = journal.open("tweak", "mouse", before=["1", 1])
    again = journal.open("tweak", "mouse", before=["0", 1])
    assert first == again
    assert Journal().active("tweak", "mouse")["before"] == ["1", 1]
    journal.close(first)
    assert Journal().active("tweak", "mouse") is None
    assert Journal().entries()[0]["state"] == "reverted"
    second = journal.open("tweak", "mouse", before=["1", 1])
    journal.amend(second, before=["2", 1])
    assert Journal().active("tweak", "mouse")["before"] == ["2", 1]
    journal.drop(second)
    assert len(Journal().entries()) == 1


def test_changes_in_the_same_millisecond_stay_apart(monkeypatch):
    """Номера записей совпадали, когда журнал полон: закрыв одну, программа теряла исходник другой."""
    monkeypatch.setattr("nigimi.core.journal.KEEP", 20)
    monkeypatch.setattr("nigimi.core.journal.time.time", lambda: 1000.0)
    journal = Journal()
    for i in range(30):
        journal.close(journal.open("tweak", f"k{i}", before=None))
    keep = [journal.open("dns", f"card{i}", before={"v4": [str(i)]}) for i in range(5)]
    assert len(set(keep)) == 5
    for i in range(30):
        journal.close(journal.open("tweak", f"z{i}", before=None))
    for i, ident in enumerate(keep):
        entry = Journal().active("dns", f"card{i}")
        assert entry["id"] == ident and entry["before"] == {"v4": [str(i)]}


def test_journal_is_trimmed(monkeypatch):
    monkeypatch.setattr("nigimi.core.journal.KEEP", 20)
    journal = Journal()
    for i in range(30):
        journal.close(journal.open("tweak", f"k{i}", before=None))
    keep = journal.open("dns", "main", before={})
    for i in range(10):
        journal.close(journal.open("tweak", f"z{i}", before=None))
    assert len(journal.entries()) <= 21
    assert journal.active("dns", "main")["id"] == keep


def test_journal_keeps_binary_values_and_copies():
    journal, before = Journal(), {"value": [b"\x01\xff", 3]}
    journal.open("tweak", "binary", before=before)
    before["value"][0] = b""  # чужая переменная журнал не портит
    assert Journal().active("tweak", "binary")["before"] == {"value": [b"\x01\xff", 3]}


def test_broken_journal_is_set_aside():
    journal = Journal()
    journal.open("tweak", "mouse", before=None)
    journal._path.write_text("{обрыв", encoding="utf-8")
    assert Journal().entries() == []
    assert journal._path.with_name("journal.broken.json").read_text(encoding="utf-8") == "{обрыв"
