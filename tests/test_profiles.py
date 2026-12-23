"""Профили игр: правим только нужные строки, возвращаем ровно то, что было, и не лезем в запущенную игру."""

import os
import stat

import pytest

from nigimi.core.journal import Journal
from nigimi.system import profiles
from nigimi.system.profiles import CS2, GTA

XML = """<?xml version="1.0" encoding="UTF-8"?>
<Settings>
  <graphics>
    <Tessellation value="2" />
    <LodScale value="1.000000" />
    <ShadowQuality value="2" />
    <ReflectionQuality value="1" />
    <ReflectionMSAA value="4" />
    <SSAO value="2" />
    <MSAA value="4" />
    <MSAAFragments value="0" />
    <MSAAQuality value="0" />
    <TextureQuality value="2" />
    <PostFX value="0" />
    <GrassQuality value="3" />
    <Shadow_SoftShadows value="3" />
    <DoF value="true" />
    <FXAA_Enabled value="false" />
    <MaxLodScale value="0.000000" />
    <MotionBlurStrength value="0.000000" />
  </graphics>
  <VideoCardDescription>Моя видеокарта</VideoCardDescription>
</Settings>
"""
VIDEO = '''"video.cfg"
{
\t"Version"\t\t"15"
\t"setting.msaa_samples"\t\t"8"
\t"setting.r_csgo_cmaa_enable"\t\t"0"
\t"setting.videocfg_shadow_quality"\t\t"3"
\t"setting.videocfg_ao_detail"\t\t"2"
\t"setting.r_low_latency"\t\t"2"
}
'''
MACHINE = '"config"\n{\n\t"convars"\n\t{\n\t\t"fps_max"\t\t"0"\n\t\t"fps_max_ui"\t\t"120"\n\t}\n}\n'


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(profiles, "running", lambda _profile: False)


@pytest.fixture
def gta(tmp_path, quiet):
    path = tmp_path / "settings.xml"
    path.write_bytes(XML.replace("\n", "\r\n").encode("utf-8"))
    return path


@pytest.fixture
def cs2(tmp_path, quiet):
    places = [tmp_path / "cs2_video.txt", tmp_path / "cs2_machine_convars.vcfg"]
    places[0].write_text(VIDEO, encoding="utf-8", newline="")
    places[1].write_text(MACHINE, encoding="utf-8", newline="")
    return places


def heavy(profile, places, **iron):
    return {state.row.key for state in profiles.look(profile, places, **iron) if state.heavy}


def test_only_the_named_lines_change(gta):
    before = gta.read_bytes()
    assert heavy(GTA, [gta], vram=6) == {"msaa", "mirror", "fxaa", "shadows", "grass", "effects", "far", "textures", "depth"}
    journal = Journal()
    assert profiles.apply(GTA, [gta], {"msaa", "mirror", "grass"}, journal, 6) == 3
    old, new = before.split(b"\r\n"), gta.read_bytes().split(b"\r\n")
    assert [line.strip() for was, line in zip(old, new, strict=True) if was != line] == [
        b'<ReflectionMSAA value="0" />', b'<MSAA value="0" />', b'<GrassQuality value="0" />']
    profiles.undo(journal.active("profile", str(gta)))
    assert gta.read_bytes() == before


def test_light_settings_are_left_alone(gta):
    """Лёгкое значение не поднимаем: у кого трава и так выключена, тому её не включат."""
    profiles.apply(GTA, [gta], {row.key for row in GTA.rows}, Journal(), 6)
    text = profiles.load(gta)
    assert profiles.get(GTA, text, "PostFX") == "0" and profiles.get(GTA, text, "MaxLodScale") == "0.000000"
    assert heavy(GTA, [gta], vram=6) == set()


def test_values_below_the_menu_are_left_alone(gta):
    """Файл правили руками, и в нём минус там, где меню игры ставит ноль: это уже легче лёгкого."""
    text = profiles.load(gta).replace('<PostFX value="0"', '<PostFX value="-3"').replace('<LodScale value="1.000000"', '<LodScale value="-10.000000"')
    profiles.save(gta, text)
    assert {"effects", "far"} & heavy(GTA, [gta], vram=6) == {"effects"}  # DoF в файле всё ещё включён
    profiles.apply(GTA, [gta], {row.key for row in GTA.rows}, Journal(), 6)
    text = profiles.load(gta)
    assert profiles.get(GTA, text, "PostFX") == "-3" and profiles.get(GTA, text, "LodScale") == "-10.000000"


def test_textures_depend_on_the_card(gta):
    assert "textures" in heavy(GTA, [gta], vram=6)
    assert "textures" not in heavy(GTA, [gta], vram=8)


def test_own_choice_after_us_is_not_undone(gta):
    journal = Journal()
    profiles.apply(GTA, [gta], {"msaa", "grass"}, journal, 6)
    profiles.save(gta, profiles.put(GTA, profiles.load(gta), {"GrassQuality": "1"}))  # человек сам поднял траву
    profiles.undo(journal.active("profile", str(gta)))
    text = profiles.load(gta)
    assert (profiles.get(GTA, text, "MSAA"), profiles.get(GTA, text, "GrassQuality")) == ("4", "1")


def test_second_time_keeps_the_very_first_values(gta):
    before, journal = gta.read_bytes(), Journal()
    profiles.apply(GTA, [gta], {"msaa"}, journal, 6)
    profiles.apply(GTA, [gta], {"grass", "shadows"}, journal, 6)
    assert len(journal.entries(only_active=True)) == 1
    profiles.undo(journal.active("profile", str(gta)))
    assert gta.read_bytes() == before


def test_running_game_is_not_touched(gta, monkeypatch):
    monkeypatch.setattr(profiles, "running", lambda _profile: True)
    journal, before = Journal(), gta.read_bytes()
    with pytest.raises(profiles.GameRunning):
        profiles.apply(GTA, [gta], {"msaa"}, journal, 6)
    with pytest.raises(profiles.GameRunning):
        profiles.undo({"game": "gta5", "key": str(gta), "before": {"MSAA": "8"}, "after": {"MSAA": "4"}})
    assert gta.read_bytes() == before and not journal.entries()


def test_read_only_file_stays_read_only(gta):
    """Многие ставят на файл «только чтение», чтобы игра не сбрасывала настройки."""
    os.chmod(gta, stat.S_IREAD)
    try:
        profiles.apply(GTA, [gta], {"msaa"}, Journal(), 6)
        assert profiles.get(GTA, profiles.load(gta), "MSAA") == "0"
        assert not os.stat(gta).st_mode & stat.S_IWRITE
    finally:
        os.chmod(gta, stat.S_IREAD | stat.S_IWRITE)


def test_cs2_swaps_msaa_for_cmaa(cs2):
    journal = Journal()
    assert heavy(CS2, cs2, hertz=60) == {"msaa", "shadows", "depth", "cap"}
    picked = {row.key for row in CS2.rows if row.pick}
    assert profiles.apply(CS2, cs2, picked, journal, hertz=60) == 3
    text = profiles.load(cs2[0])
    assert [profiles.get(CS2, text, name) for name in ("setting.msaa_samples", "setting.r_csgo_cmaa_enable",
                                                       "setting.videocfg_shadow_quality", "setting.r_low_latency")] == ["0", "1", "2", "2"]
    assert cs2[1].read_text(encoding="utf-8") == MACHINE  # потолок кадров без спроса не ставим


def test_cap_follows_the_monitor(cs2):
    journal = Journal()
    assert profiles.apply(CS2, cs2, {"cap"}, journal, hertz=144) == 1
    text = profiles.load(cs2[1])
    assert '"fps_max"\t\t"400"' in text and '"fps_max_ui"\t\t"120"' in text
    profiles.undo(journal.active("profile", str(cs2[1])))
    assert cs2[1].read_text(encoding="utf-8") == MACHINE


@pytest.mark.parametrize("name,profile", [("gta5.exe", GTA), ("ragemp_v.exe", GTA), ("fivem_b3258_gtaprocess.exe", GTA),
                                          ("cs2.exe", CS2)])
def test_running_game_is_recognised(monkeypatch, name, profile):
    monkeypatch.setattr(profiles.winapi, "processes", lambda: {7: (name, 1), 8: ("steam.exe", 1)})
    assert profiles.running(profile)
    monkeypatch.setattr(profiles.winapi, "processes", lambda: {8: ("steam.exe", 1), 9: ("cs2_helper.exe", 1)})
    assert not profiles.running(profile)
