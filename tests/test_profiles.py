"""Профили игр: правим только нужные строки, возвращаем ровно то, что было, и не лезем в запущенную игру."""

import os
import stat

import pytest

from nigimi.core.journal import Journal
from nigimi.system import profiles
from nigimi.system.profiles import AUTO, CS2, GTA, Iron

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
# самый лёгкий файл, какой правят руками: часть чисел ниже, чем даёт меню игры
LOWEST = {"Tessellation": "0", "LodScale": "0.000000", "PedLodBias": "0.000000", "VehicleLodBias": "0.000000",
          "ShadowQuality": "0", "ReflectionQuality": "0", "ReflectionMSAA": "0", "SSAO": "0", "AnisotropicFiltering": "0",
          "MSAA": "0", "MSAAFragments": "0", "MSAAQuality": "0", "SamplingMode": "0", "TextureQuality": "0",
          "ParticleQuality": "-3", "WaterQuality": "-3", "GrassQuality": "0", "ShaderQuality": "0", "Shadow_SoftShadows": "3",
          "UltraShadows_Enabled": "false", "Shadow_ParticleShadows": "false", "Shadow_Distance": "1.000000",
          "Shadow_LongShadows": "false", "Shadow_SplitZStart": "0.000000", "Shadow_SplitZEnd": "0.000000",
          "Shadow_aircraftExpWeight": "0.000000", "Shadow_DisableScreenSizeCheck": "false", "Reflection_MipBlur": "false",
          "FXAA_Enabled": "true", "TXAA_Enabled": "false", "Lighting_FogVolumes": "false", "Shader_SSA": "false",
          "DX_Version": "1", "CityDensity": "0.000000", "PedVarietyMultiplier": "-50.000000",
          "VehicleVarietyMultiplier": "-50.000000", "PostFX": "0", "DoF": "false", "HdStreamingInFlight": "false",
          "MaxLodScale": "0.000000", "MotionBlurStrength": "0.000000"}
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
    monkeypatch.setattr(profiles, "holders", lambda _profile: ())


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


@pytest.fixture
def lowest(tmp_path, quiet):
    path = tmp_path / "lowest.xml"
    lines = "".join(f'    <{name} value="{number}" />\r\n' for name, number in LOWEST.items())
    path.write_bytes(f'<Settings>\r\n  <graphics>\r\n{lines}  </graphics>\r\n  <video>\r\n    <ScreenWidth value="1920" />\r\n'
                     '    <ScreenHeight value="1080" />\r\n    <RefreshRate value="60" />\r\n  </video>\r\n</Settings>\r\n'.encode())
    return path


def changing(profile, places, iron=Iron(), level=AUTO):
    return {state.row.key for state in profiles.look(profile, places, iron, level) if state.change}


def test_only_the_named_lines_change(gta):
    before = gta.read_bytes()
    assert changing(GTA, [gta], level="low") == {"msaa", "mirror", "fxaa", "shadows", "grass", "reflections", "effects", "far",
                                                 "textures", "depth"}
    journal = Journal()
    assert profiles.apply(GTA, [gta], {"msaa", "mirror", "grass"}, journal, level="low") == 3
    old, new = before.split(b"\r\n"), gta.read_bytes().split(b"\r\n")
    assert [line.strip() for was, line in zip(old, new, strict=True) if was != line] == [
        b'<ReflectionMSAA value="0" />', b'<MSAA value="0" />', b'<GrassQuality value="0" />']
    profiles.undo(journal.active("profile", str(gta)))
    assert gta.read_bytes() == before


@pytest.mark.parametrize("level", GTA.levels)
def test_every_level_can_be_set_and_taken_back(gta, lowest, level):
    """С любого файла на любой уровень и обратно до байта. Монитор, DirectX и прочее не про графику остаются своими."""
    for path in (gta, lowest):
        before, journal = path.read_bytes(), Journal()
        iron = Iron(vram=8)
        profiles.apply(GTA, [path], {row.key for row in GTA.rows}, journal, iron, level)
        assert not changing(GTA, [path], iron, level) and profiles.level_now(GTA, [path], iron) == level
        mine = {"SamplingMode", "Shadow_DisableScreenSizeCheck", "DX_Version", "ScreenWidth", "ScreenHeight", "RefreshRate"}
        old, new = before.decode().splitlines(), path.read_bytes().decode().splitlines()
        assert all(was == now for was, now in zip(old, new, strict=True) if any(f"<{name} " in was for name in mine))
        if entry := journal.active("profile", str(path)):
            profiles.undo(entry)
        assert path.read_bytes() == before


def test_levels_go_up_and_down_and_back(lowest):
    before, journal, every = lowest.read_bytes(), Journal(), {row.key for row in GTA.rows}
    for level in ("high", "low", "medium", "ultralow", "high"):
        profiles.apply(GTA, [lowest], every, journal, Iron(vram=8), level)
        assert profiles.level_now(GTA, [lowest], Iron(vram=8)) == level
    assert profiles.get(GTA, profiles.load(lowest), "Shadow_SplitZStart") == "0.930000"  # иначе у вернувшихся теней другие края
    profiles.undo(journal.active("profile", str(lowest)))
    assert lowest.read_bytes() == before


def test_lowest_file_is_the_lowest_level(lowest):
    """Мягкость теней там не ноль, но самих теней нет, так что менять нечего."""
    assert profiles.level_now(GTA, [lowest]) == "ultralow"
    before = lowest.read_bytes()
    assert profiles.apply(GTA, [lowest], {row.key for row in GTA.rows}, Journal(), level="ultralow") == 0
    assert lowest.read_bytes() == before
    assert not any(state.heavy for state in profiles.look(GTA, [lowest]))  # проверке компьютера ругаться не на что


def test_higher_levels_are_never_lighter():
    for row in GTA.rows:
        for step in row.settings:
            numbers = [profiles.value(text) for text in step.values]
            assert numbers == sorted(numbers) and len(numbers) == len(GTA.levels), step.name


@pytest.mark.parametrize("iron,card,mind", [
    (Iron(12, 165, card=57.6, cpu=88, ram=31.9), 3, 3), (Iron(6, 60, card=16.8, cpu=49, ram=15.9), 2, 2),
    (Iron(12, 144, card=25, cpu=56, ram=15.9), 3, 2), (Iron(4, 60, card=7, cpu=27.5, ram=7.9), 1, 1),
    (Iron(2, 60, card=2.9, cpu=20, ram=7.9), 1, 1), (Iron(), 2, 2)])
def test_level_follows_the_hardware(iron, card, mind):
    found = profiles.reach(iron)
    assert (found["card"], found["mind"], found["both"]) == (card, mind, min(card, mind))


def test_big_screen_asks_more_of_the_card(gta):
    iron = Iron(12, 144, card=25, cpu=88, ram=32)
    assert profiles.reach(iron)["card"] == 3 and profiles.reach(Iron(12, 144, 25, 88, 32, 3840 * 2160))["card"] == 1
    text = profiles.load(gta).replace("  </graphics>", '  </graphics>\r\n  <ScreenWidth value="3840" />\r\n  <ScreenHeight value="2160" />')
    profiles.save(gta, text)
    assert profiles.sized(GTA, [gta], iron).pixels == 3840 * 2160


def test_weak_computer_gets_low_and_a_word_about_lower():
    """Сверхнизкий уровень сам не ставлю: он страшный на вид, его выбирают нарочно."""
    found = profiles.reach(Iron(1, 60, card=1, cpu=20, ram=4))
    assert found["card"] == found["mind"] == profiles.LOW and found["least"] == 0


@pytest.mark.parametrize("vram,level,textures", [(2, "high", "0"), (4, "high", "1"), (6, "high", "1"), (8, "high", "2"),
                                                 (12, "medium", "1"), (12, "ultralow", "0"), (12, AUTO, "2"), (0, AUTO, "1")])
def test_textures_depend_on_the_card(vram, level, textures):
    row = next(row for row in GTA.rows if row.key == "textures")
    assert profiles.targets(GTA, row, Iron(vram=vram), level)[0].light == textures


def test_two_files_of_the_same_game(gta, lowest):
    """У GTA V и FiveM по своему файлу: меняем оба, а показываем тот, где есть что менять."""
    assert profiles.apply(GTA, [lowest, gta], {row.key for row in GTA.rows}, Journal(), level="ultralow") > 5
    assert profiles.level_now(GTA, [lowest, gta]) == "ultralow"
    assert profiles.get(GTA, profiles.load(gta), "ShadowQuality") == "0"


def test_own_choice_after_us_is_not_undone(gta):
    journal = Journal()
    profiles.apply(GTA, [gta], {"msaa", "grass"}, journal, level="low")
    profiles.save(gta, profiles.put(GTA, profiles.load(gta), {"GrassQuality": "1"}))  # человек сам поднял траву
    profiles.undo(journal.active("profile", str(gta)))
    text = profiles.load(gta)
    assert (profiles.get(GTA, text, "MSAA"), profiles.get(GTA, text, "GrassQuality")) == ("4", "1")


def test_second_time_keeps_the_very_first_values(gta):
    before, journal = gta.read_bytes(), Journal()
    profiles.apply(GTA, [gta], {"msaa"}, journal, level="low")
    profiles.apply(GTA, [gta], {"grass", "shadows"}, journal, level="low")
    assert len(journal.entries(only_active=True)) == 1
    profiles.undo(journal.active("profile", str(gta)))
    assert gta.read_bytes() == before


def test_running_game_is_not_touched(gta, monkeypatch):
    monkeypatch.setattr(profiles, "holders", lambda _profile: ("ragemp_v.exe",))
    journal, before = Journal(), gta.read_bytes()
    with pytest.raises(profiles.GameRunning) as caught:
        profiles.apply(GTA, [gta], {"msaa"}, journal, level="low")
    assert caught.value.who == ("ragemp_v.exe",)
    with pytest.raises(profiles.GameRunning):
        profiles.undo({"game": "gta5", "key": str(gta), "before": {"MSAA": "8"}, "after": {"MSAA": "4"}})
    assert gta.read_bytes() == before and not journal.entries()


def test_read_only_file_stays_read_only(gta):
    """Многие ставят на файл «только чтение», чтобы игра не сбрасывала настройки."""
    os.chmod(gta, stat.S_IREAD)
    try:
        profiles.apply(GTA, [gta], {"msaa"}, Journal())
        assert profiles.get(GTA, profiles.load(gta), "MSAA") == "0"
        assert not os.stat(gta).st_mode & stat.S_IWRITE
    finally:
        os.chmod(gta, stat.S_IREAD | stat.S_IWRITE)


def test_cs2_swaps_msaa_for_cmaa(cs2):
    journal = Journal()
    assert changing(CS2, cs2, Iron(hertz=60)) == {"msaa", "shadows", "depth", "cap"}
    picked = {row.key for row in CS2.rows if row.pick}
    assert profiles.apply(CS2, cs2, picked, journal, Iron(hertz=60)) == 3
    text = profiles.load(cs2[0])
    assert [profiles.get(CS2, text, name) for name in ("setting.msaa_samples", "setting.r_csgo_cmaa_enable",
                                                       "setting.videocfg_shadow_quality", "setting.r_low_latency")] == ["0", "1", "2", "2"]
    assert cs2[1].read_text(encoding="utf-8") == MACHINE  # потолок кадров без спроса не ставим


def test_cap_follows_the_monitor(cs2):
    journal = Journal()
    assert profiles.apply(CS2, cs2, {"cap"}, journal, Iron(hertz=144)) == 1
    text = profiles.load(cs2[1])
    assert '"fps_max"\t\t"400"' in text and '"fps_max_ui"\t\t"120"' in text
    profiles.undo(journal.active("profile", str(cs2[1])))
    assert cs2[1].read_text(encoding="utf-8") == MACHINE


@pytest.mark.parametrize("name,profile", [("gta5.exe", GTA), ("ragemp_v.exe", GTA), ("fivem_b3258_gtaprocess.exe", GTA),
                                          ("cs2.exe", CS2)])
def test_running_game_is_recognised(monkeypatch, name, profile):
    monkeypatch.setattr(profiles.winapi, "processes", lambda: {6: (name, 1), 7: (name, 1), 8: ("steam.exe", 1)})
    assert profiles.running(profile) and profiles.holders(profile) == (name,)
    monkeypatch.setattr(profiles.winapi, "processes", lambda: {8: ("steam.exe", 1), 9: ("cs2_helper.exe", 1)})
    assert not profiles.running(profile)


# --- страница -------------------------------------------------------------------------------------------------

class Now:
    """Задания выполняются сразу, без потоков."""

    def run(self, job, done=None, fail=None):
        try:
            answer = job()
        except Exception as exc:  # noqa: BLE001
            return fail(exc)
        return done(answer) if done else None

    def ui(self, job):
        job()


@pytest.fixture
def page(gta, monkeypatch):
    from types import SimpleNamespace

    from nigimi.core import i18n
    from nigimi.ui.bridge.profiles import Profiles

    monkeypatch.setattr(i18n, "_current", "ru")
    monkeypatch.setattr(profiles, "files", lambda profile: [gta] if profile is GTA else [])
    stats = SimpleNamespace(gpuTotal=12.0, hertz=144, gpuName="NVIDIA GeForce RTX 3060", cpuName="AMD Ryzen 5 5600", ramTotal=15.9)
    page = Profiles(Now(), Journal(), stats)
    page.refresh()
    return page


def test_page_notices_that_the_game_is_closed(page, monkeypatch):
    """Игру и лаунчер закрыли, не уходя со страницы: настройки появляются сами."""
    opened = {"now": ("gta5.exe", "ragemp_v.exe")}
    monkeypatch.setattr(profiles, "holders", lambda profile: opened["now"] if profile is GTA else ())
    page.watch()
    assert page.card["running"] and page.card["who"] == "gta5.exe, ragemp_v.exe" and page.rows.rowCount() == 0
    opened["now"] = ("ragemp_v.exe",)
    page.watch()
    assert page.card["running"] and page.card["who"] == "ragemp_v.exe"
    said = []
    page.toast.connect(lambda tone, text: said.append((tone, text)))
    page._picked["gta5"] = {"msaa"}
    page.apply()
    assert said == [("warn", "Сначала закрой GTA V, GTA 5 RP. Ещё открыто: ragemp_v.exe")]
    opened["now"] = ()
    page.watch()
    assert not page.card["running"] and page.rows.rowCount() == 10 and page.pickedCount > 5


def test_page_sets_a_level_and_takes_it_back(page, gta):
    before = gta.read_bytes()
    assert page.level == AUTO and page.card["level"] == "" and [one["key"] for one in page.levels] == [
        AUTO, "high", "medium", "low", "ultralow"]
    assert "Видеокарта тянет: Высокое" in page.levelText and "Память: Среднее" in page.levelText
    page.setLevel("nonsense")
    assert page.level == AUTO
    page.setLevel("low")
    page.toggle("grass")
    page.apply()
    assert page.card["level"] == "" and page.pickedCount == 1  # траву оставили как была, её и предлагаем
    page.apply()
    assert page.card["level"] == "low" and page.pickedCount == 0 and page.card["ours"]
    page.undo()
    assert gta.read_bytes() == before and not page.card["ours"]


@pytest.mark.parametrize("kind,number,text", [("level", "-3", "Ниже меню"), ("share", "-50.000000", "Ниже меню"), ("share", "0.300000", "30%"),
                                              ("times", "16", "16x"), ("shadow", "0", "Выкл"), ("level", "2", "Очень высоко")])
def test_values_have_names(page, kind, number, text):
    from nigimi.ui.bridge.profiles import word

    assert word(kind, number) == text


def test_second_line_of_a_group_is_named(page, gta):
    """Сами тени те же, лишние только длинные: «Тени: вкл → выкл» обмануло бы."""
    profiles.save(gta, profiles.load(gta).replace('<ShadowQuality value="2" />', '<ShadowQuality value="1" />').replace(
        '<Shadow_SoftShadows value="3" />', '<Shadow_SoftShadows value="0" />\r\n    <Shadow_LongShadows value="true" />'))
    page.refresh()
    page.setLevel("low")
    row = page.rows.find("shadows")
    assert (row["title"], row["now"], row["goal"], row["change"], row["lighter"]) == ("Тени: длинные", "Вкл", "Выкл", True, True)
