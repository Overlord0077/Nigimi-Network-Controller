"""Твики без Windows: починка после чужих сборок трогает только сломанное и возвращается."""

import pytest

from nigimi.core.journal import Journal
from nigimi.system import checkup, registry, tweaks

SERVICES = r"SYSTEM\CurrentControlSet\Services"


@pytest.fixture
def reg(monkeypatch):
    """Выдуманный реестр: (раздел, путь, имя) -> (значение, тип)."""
    found: dict = {}

    def restore(hive, path, name, before):
        if before is None:
            found.pop((hive, path, name), None)
        else:
            found[hive, path, name] = tuple(before)

    monkeypatch.setattr(registry, "read", lambda *spot: found.get(spot))
    monkeypatch.setattr(registry, "write", lambda hive, path, name, value, kind: restore(hive, path, name, (value, kind)))
    monkeypatch.setattr(registry, "restore", restore)
    monkeypatch.setattr(registry, "subkeys", lambda _hive, _path: ["{1}"])
    monkeypatch.setattr(tweaks.services, "title", lambda name: f"служба {name}")
    monkeypatch.setattr(tweaks, "build", lambda: 26200)
    monkeypatch.setattr(tweaks.nvidia, "available", lambda: False)
    monkeypatch.setattr(tweaks, "hags_caps", lambda: (False, False))
    return found


def spot(value):
    return value.hive, value.path, value.name


def test_clean_windows_needs_no_repair(reg):
    assert all(one.state() == tweaks.ON for one in tweaks.TWEAKS if one.group == tweaks.REPAIR)
    assert checkup.traces(checkup.Context()) == []


def test_only_broken_services_are_returned(reg):
    box, tweak = tweaks.TweakBox(Journal()), tweaks.BY_KEY["fix_services"]
    reg.update({("HKLM", rf"{SERVICES}\SysMain", "Start"): (4, 4), ("HKLM", rf"{SERVICES}\stisvc", "Start"): (2, 4),
                ("HKLM", rf"{SERVICES}\WbioSrvc", "Start"): (4, 4)})
    before = dict(reg)
    assert tweak.state() == tweaks.OFF and tweak.details() == "служба SysMain, служба WbioSrvc"
    assert box.set("fix_services", True) == tweaks.ON and tweak.details() == ""
    assert [reg["HKLM", rf"{SERVICES}\{name}", "Start"][0] for name in ("SysMain", "stisvc", "WbioSrvc")] == [2, 2, 3]
    assert len(reg) == 3  # служб, которых на компьютере нет, не появилось
    assert box.set("fix_services", False) == tweaks.OFF and reg == before


def test_processor_protection_is_broken_only_as_a_pair(reg):
    override, mask = tweaks.BY_KEY["fix_cpu"].values
    reg[spot(mask)] = (3, 4)  # так Microsoft, наоборот, включает защиту на серверах
    assert tweaks.BY_KEY["fix_cpu"].state() == tweaks.ON
    reg[spot(override)] = (3, 4)
    assert tweaks.BY_KEY["fix_cpu"].state() == tweaks.OFF
    tweaks.BY_KEY["fix_cpu"].enable()
    assert not reg


def test_fullscreen_optimizations_come_back(reg):
    """Сборка «для FPS» пишет не все строки, а у чистой Windows часть из них уже есть и равна нулю."""
    mode, honor, old, compatible = tweaks.BY_KEY["fix_fullscreen"].values
    box, tweak = tweaks.TweakBox(Journal()), tweaks.BY_KEY["fix_fullscreen"]
    reg.update({spot(mode): (0, 4), spot(honor): (0, 4)})
    assert tweak.state() == tweaks.ON
    reg.update({spot(mode): (2, 4), spot(old): (2, 4), spot(compatible): (1, 4)})
    before = dict(reg)
    assert tweak.state() == tweaks.OFF
    assert box.set("fix_fullscreen", True) == tweaks.ON
    assert reg == {spot(mode): (0, 4), spot(honor): (0, 4), spot(compatible): (0, 4)}
    assert box.set("fix_fullscreen", False) == tweaks.OFF and reg == before


def test_timer_is_read_and_returned_through_the_loader(reg, monkeypatch):
    root = tweaks.Clock.ROOT + r"\{1}\Elements"
    codes = {name: code for code, name in tweaks.Clock.NAMES.items()}

    def edit(what, _boot, name, *_yes):
        registry.restore("HKLM", rf"{root}\{codes[name]}", "Element", (b"\x01", 3) if what == "/set" else None)

    monkeypatch.setattr(tweaks.Clock, "_edit", staticmethod(edit))
    reg["HKLM", rf"{root}\260000a4", "Element"] = (b"\x01", 3)
    reg["HKLM", rf"{root}\260000a5", "Element"] = (b"\x00", 3)  # записано, но выключено
    box, tweak = tweaks.TweakBox(Journal()), tweaks.BY_KEY["fix_timer"]
    assert tweak.state() == tweaks.OFF and tweak.snapshot() == [["{1}", "useplatformtick"]]
    assert box.set("fix_timer", True) == tweaks.ON
    assert box.set("fix_timer", False) == tweaks.OFF and tweak.snapshot() == [["{1}", "useplatformtick"]]


def test_check_tells_about_traces_and_not_as_advice(reg):
    reg[spot(tweaks.BY_KEY["fix_care"].values[0])] = (1, 4)
    reg[spot(tweaks.BY_KEY["fix_close"].values[0])] = ("1", 1)
    [found] = checkup.traces(checkup.Context())
    assert found.level == checkup.WARN and found.facts == {"n": 2, "tweaks": ["fix_care", "fix_close"]}
    assert found.action == "page:tweaks:repair"
    [advice] = checkup.windows_settings(checkup.Context())
    assert advice.key != "tweaks" or advice.facts["n"] == sum(
        one.recommended and one.group != tweaks.REPAIR and one.state() != tweaks.ON for one in tweaks.fitting())


def test_old_record_returns_new_values_to_usual(reg):
    """Shift без сюрпризов: прошлая версия меняла два значения, эта меняет три."""
    tweak = tweaks.BY_KEY["sticky"]
    tweak = type(tweak)(tweak.key, tweak.group, tweak.icon, tweak.values)  # без похода в саму Windows
    tweak.enable()
    tweak.restore([("510", 1), None])
    assert [reg.get(spot(value)) for value in tweak.values] == [("510", 1), None, ("126", 1)]


@pytest.mark.parametrize(("works", "found"), [(True, []), (None, []), (False, ["guard"])])
def test_antivirus_is_mentioned_only_when_it_is_off(monkeypatch, works, found):
    monkeypatch.setattr(checkup.hardware, "guarded", lambda: works)
    assert [one.key for one in checkup.guard(checkup.Context())] == found
