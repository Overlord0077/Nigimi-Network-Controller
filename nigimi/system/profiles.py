"""Настройки графики внутри игр: что съедает кадры и как это облегчить.

У GTA V несколько готовых уровней и ещё один, собранный под этот компьютер: он может и поднять настройку.
В остальных играх профиль только облегчает то, что тяжело.

Меняется только файл настроек, тот самый, который пишет меню игры. Файлы и память самой игры
программа не трогает, а пока игра запущена, не открывает и настройки.
"""

from __future__ import annotations

import os
import re
import stat
import time
from dataclasses import dataclass, replace
from pathlib import Path

from ..core import log, paths
from . import games, winapi

LOG = log.get("profiles")
KEEP = 20  # столько прежних копий файлов настроек храним
CLOSE = 0.001  # игра пишет дробные числа с шестью знаками, ближе этого они одинаковы
AUTO = "auto"  # уровень, собранный под этот компьютер


class GameRunning(OSError):
    """Игра открыта: при выходе она всё равно запишет свои настройки поверх наших. who: какие программы открыты."""

    def __init__(self, name: str, who: tuple[str, ...] = ()) -> None:
        super().__init__(name)
        self.who = who


@dataclass(frozen=True)
class Iron:
    """Железо, под которое подбираем. Ноль значит, что не знаем."""

    vram: float = 0  # гигабайты
    hertz: int = 0
    card: float = 0  # место видеокарты и процессора от 0 до 100, см. pc/chart.py
    cpu: float = 0
    ram: float = 0
    pixels: int = 0


@dataclass(frozen=True)
class Setting:
    """Строка в файле игры и какой она должна стать. up: «не меньше», а не «не больше». exact: ровно столько.

    quiet: мелочь, которую меняем вместе с остальной группой, но из-за неё одной ничего не трогаем.
    """

    name: str
    light: str
    up: bool = False
    exact: bool = False
    quiet: bool = False

    def heavy(self, now: str | None) -> bool:
        if now is None or self.quiet:
            return False
        number, goal = value(now), value(self.light)
        return number < goal if self.up else number > goal + CLOSE

    def off(self, now: str | None) -> bool:
        """Надо ли менять."""
        return now is not None and abs(value(now) - value(self.light)) > CLOSE if self.exact else self.heavy(now)


@dataclass(frozen=True)
class Steps:
    """Строка в файле и её значения на каждом уровне, от самого лёгкого."""

    name: str
    values: tuple[str, ...]
    up: bool = False
    quiet: bool = False


@dataclass(frozen=True)
class Row:
    """Одна настройка в меню игры. gain: 3 очень заметно, 2 заметно, 1 чуть-чуть, 0 не про кадры."""

    key: str
    icon: str
    settings: tuple[Setting | Steps, ...]
    gain: int
    words: str  # какими словами называть значения
    pick: bool = True  # отметить сразу
    file: int = 0
    needs: str = "card"  # от чего зависит на уровне «под этот компьютер»: card, mind (процессор и память) или both


@dataclass(frozen=True)
class Profile:
    key: str
    name: str
    exe: str  # чей значок показать
    running: re.Pattern
    pattern: str  # как в файле записано значение: {name} заменяется на имя
    rows: tuple[Row, ...]
    levels: tuple[str, ...] = ()  # готовые уровни от самого лёгкого, AUTO сверх них


def value(text: str) -> float:
    """Число из файла настроек: true это 1, false это 0."""
    low = text.strip().lower()
    if low in ("true", "false"):
        return float(low == "true")
    try:
        return float(low)
    except ValueError:
        return 0.0


def _down(*names: tuple[str, str]) -> tuple[Setting, ...]:
    return tuple(Setting(name, light) for name, light in names)


def _same(text: str, *names: str, quiet: bool = False) -> tuple[Steps, ...]:
    """То, что на всех уровнях одинаково: цена большая, а глазу почти не видно."""
    return tuple(Steps(name, (text,) * 4, quiet=quiet) for name in names)


OFF, ON = "false", "true"
# Самый лёгкий уровень ниже меню игры: теней нет, у воды, частиц и прохожих числа меньше нуля. В таком виде файл
# живёт и играет, но если открыть в игре настройки графики и сохранить, она вернёт эти строки в свои пределы.
GTA = Profile(
    "gta5", "GTA V, GTA 5 RP", "gta5.exe", re.compile(r"^(gta5|playgtav|ragemp|ecef_process|fivem|altv)", re.I),
    r'(<{name}\s+value=")([^"]*)(")',
    (
        Row("msaa", "scan-search", (*_same("0", "MSAA"), *_same(OFF, "TXAA_Enabled"), *_same("0", "MSAAFragments", "MSAAQuality", quiet=True)),
            3, "times"),
        Row("mirror", "layers", _same("0", "ReflectionMSAA"), 2, "times"),
        Row("fxaa", "sparkles", (Steps("FXAA_Enabled", (ON,) * 4, up=True),), 0, "switch"),
        Row("shadows", "moon-star", (
            Steps("ShadowQuality", ("0", "1", "1", "2")), Steps("Shadow_SoftShadows", ("0", "0", "1", "2")),
            Steps("Shadow_ParticleShadows", (OFF, OFF, OFF, ON)), *_same(OFF, "Shadow_LongShadows", "UltraShadows_Enabled"),
            *_same("1.000000", "Shadow_Distance"),
            Steps("Shadow_SplitZStart", ("0.000000", *("0.930000",) * 3), quiet=True),
            Steps("Shadow_SplitZEnd", ("0.000000", *("0.890000",) * 3), quiet=True),
            Steps("Shadow_aircraftExpWeight", ("0.000000", *("0.990000",) * 3), quiet=True)), 2, "shadow", needs="both"),
        Row("grass", "leaf", (Steps("GrassQuality", ("0", "0", "1", "2")),), 2, "level"),
        Row("reflections", "monitor", (Steps("ReflectionQuality", ("0", "0", "1", "2")),
                                       Steps("Reflection_MipBlur", (OFF, OFF, ON, ON), quiet=True)), 2, "level"),
        Row("effects", "zap", (Steps("PostFX", ("0", "0", "1", "2")), *_same(OFF, "DoF"), *_same("0.000000", "MotionBlurStrength"),
                               Steps("Lighting_FogVolumes", (OFF, OFF, ON, ON))), 2, "level"),
        Row("far", "eye", (Steps("LodScale", ("0.000000", "0.300000", "0.600000", "1.000000")), *_same("0.000000", "MaxLodScale"),
                           Steps("PedLodBias", ("0.000000", "0.000000", "0.200000", "0.200000"), quiet=True),
                           *_same("0.000000", "VehicleLodBias", quiet=True)), 2, "share", needs="mind"),
        Row("stream", "hard-drive", _same(OFF, "HdStreamingInFlight"), 1, "switch"),
        Row("textures", "image", (Steps("TextureQuality", ("0", "1", "1", "2")), Steps("AnisotropicFiltering", ("0", "4", "8", "16"))),
            1, "level"),
        Row("shaders", "sparkles", (Steps("ShaderQuality", ("0", "0", "1", "2")), Steps("Shader_SSA", (OFF, OFF, ON, ON), quiet=True)), 1, "level"),
        Row("particles", "flame", (Steps("ParticleQuality", ("-3", "0", "1", "2")),), 1, "level"),
        Row("water", "globe", (Steps("WaterQuality", ("-3", "0", "1", "2")),), 1, "level"),
        Row("depth", "layers", (Steps("Tessellation", ("0", "0", "1", "2")), Steps("SSAO", ("0", "0", "1", "2"))), 1, "shadow"),
        Row("crowd", "network", (Steps("CityDensity", ("0.000000", "0.000000", "0.500000", "1.000000")),
                                 Steps("PedVarietyMultiplier", ("-50.000000", "0.000000", "0.500000", "1.000000")),
                                 Steps("VehicleVarietyMultiplier", ("-50.000000", "0.000000", "0.500000", "1.000000"))),
            1, "share", needs="mind"),
    ),
    ("ultralow", "low", "medium", "high"))

CS2 = Profile(
    "cs2", "Counter-Strike 2", "cs2.exe", re.compile(r"^cs2\.exe$", re.I), r'("{name}"[ \t]+")([^"]*)(")',
    (
        Row("msaa", "scan-search", (Setting("setting.msaa_samples", "0"),
                                    Setting("setting.r_csgo_cmaa_enable", "1", True)), 3, "times"),
        Row("shadows", "moon-star", _down(("setting.videocfg_shadow_quality", "2")), 2, "low"),
        Row("depth", "layers", _down(("setting.videocfg_ao_detail", "0")), 1, "corners"),
        Row("shaders", "sparkles", _down(("setting.shaderquality", "0")), 1, "two"),
        Row("particles", "flame", _down(("setting.videocfg_particle_detail", "0")), 1, "low"),
        Row("reflex", "timer", (Setting("setting.r_low_latency", "1", True),), 0, "switch"),
        Row("cap", "thermometer", (Setting("fps_max", "0"),), 0, "cap", pick=False, file=1),
    ))
PROFILES = (GTA, CS2)
BY_KEY = {profile.key: profile for profile in PROFILES}


def files(profile: Profile) -> list[Path]:
    """Файлы настроек на этом компьютере. Первый главный, без него профиля нет."""
    if profile is GTA:
        documents = winapi.known_folder(winapi.DOCUMENTS)
        roaming = os.environ.get("APPDATA", "")
        places = [Path(documents, "Rockstar Games", "GTA V", "settings.xml")] if documents else []
        places += [Path(roaming, "CitizenFX", "gta5_settings.xml")] if roaming else []
        return [place for place in places if place.is_file()]
    root = games.steam_root()
    if not root:
        return []
    # у каждого аккаунта Steam свой файл, нужен тот, с которым играли последним
    found = sorted(Path(root, "userdata").glob("*/730/local/cfg/cs2_video.txt"), key=lambda p: p.stat().st_mtime)
    return [found[-1], *(p for p in [found[-1].with_name("cs2_machine_convars.vcfg")] if p.is_file())] if found else []


def holders(profile: Profile) -> tuple[str, ...]:
    """Какие программы этой игры сейчас открыты: сама игра, её лаунчер или то, что от них осталось."""
    return tuple(sorted({name for name, _parent in winapi.processes().values() if profile.running.match(name)}))


def running(profile: Profile) -> bool:
    return bool(holders(profile))


# --- текст файла ------------------------------------------------------------------------------------

def _find(profile: Profile, name: str) -> re.Pattern:
    return re.compile(profile.pattern.replace("{name}", re.escape(name)))


def get(profile: Profile, text: str, name: str) -> str | None:
    found = _find(profile, name).search(text)
    return found.group(2) if found else None


def put(profile: Profile, text: str, values: dict[str, str]) -> str:
    """Меняет только названные строки, остальное в файле остаётся как было, вместе с отступами."""
    for name, new in values.items():
        text = _find(profile, name).sub(lambda m, new=new: m.group(1) + new + m.group(3), text, count=1)
    return text


def load(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="surrogateescape")


def save(path: Path, text: str) -> None:
    """Пишет рядом и подменяет. Если файл закрывали от записи, он таким и останется."""
    mode = path.stat().st_mode
    locked = not mode & stat.S_IWRITE
    if locked:
        path.chmod(mode | stat.S_IWRITE)
    temp = path.with_name(path.name + ".nigimi")
    try:
        temp.write_bytes(text.encode("utf-8", errors="surrogateescape"))
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
        if locked:
            path.chmod(mode)


def _backup(profile: Profile, path: Path) -> None:
    """Копия на самый крайний случай, обычный откат обходится без неё."""
    folder = paths.user_dir() / "profiles"
    folder.mkdir(exist_ok=True)
    (folder / f"{profile.key}-{time.strftime('%Y%m%d-%H%M%S')}-{path.name}").write_bytes(path.read_bytes())
    for old in sorted(folder.iterdir(), key=lambda p: p.stat().st_mtime)[:-KEEP]:
        old.unlink(missing_ok=True)


# --- какой уровень подходит этому компьютеру ---------------------------------------------------------

LOW = 1  # ниже сам не предлагаю: сверхнизкий уровень страшный на вид, его выбирают нарочно


def _step(number: float, *edges: float) -> int:
    """На какую ступень выше самой нижней хватает числа."""
    return sum(number >= edge for edge in edges)


def reach(iron: Iron) -> dict[str, int]:
    """До какого уровня дотягивает железо. Границы прикинуты по тестам самой GTA V с запасом на RP: там много
    людей рядом и чужие модели, поэтому процессор и память упираются раньше, чем в обычной игре."""
    wide = max(1.0, iron.pixels / (1920 * 1080)) ** 0.8  # больше точек на экране, слабее карта
    card = _step(iron.card / wide, 4.5, 10, 18) if iron.card else 2
    cpu = _step(iron.cpu, 28, 45, 62) if iron.cpu else 2
    # в Windows видно чуть меньше, чем куплено: 16 ГБ это 15.9
    ram = _step(iron.ram, 7, 15, 23) if iron.ram else 2
    mind = min(cpu, ram)
    return {"card": max(LOW, card), "mind": max(LOW, mind), "both": max(LOW, min(card, mind)), "least": min(card, mind),
            "cpu": max(LOW, cpu), "ram": max(LOW, ram)}


def _textures(vram: float) -> int:
    """Какие текстуры влезают в память видеокарты. На серверах RP её съедают ещё и чужие машины и одежда."""
    return 2 if vram >= 7 else 1 if vram >= 3 or not vram else 0


# --- что поменять ----------------------------------------------------------------------------------------

@dataclass
class State:
    """Одна настройка сейчас. change: станет другой, heavy: станет легче. name: какая строка файла это решила."""

    row: Row
    name: str
    now: str
    goal: str
    heavy: bool
    change: bool


def targets(profile: Profile, row: Row, iron: Iron = Iron(), level: str = AUTO) -> tuple[Setting, ...]:
    """Какими должны стать строки: на готовом уровне или с поправкой на железо."""
    if row.words == "cap":
        # выше трёх обновлений экрана разницы уже не видно, а видеокарта греется
        return (Setting(row.settings[0].name, str(min(400, max(180, 3 * (iron.hertz or 60))))),)
    if not profile.levels:
        return row.settings
    number = reach(iron)[row.needs] if level == AUTO else profile.levels.index(level)
    out = []
    for step in row.settings:
        goal = step.values[number]
        if step.name == "TextureQuality" and level != profile.levels[0]:
            # лишние кадры чёткие текстуры не съедают, пока влезают в память видеокарты
            room = _textures(iron.vram)
            goal = str(room if level == AUTO else min(room, int(goal)))
        out.append(Setting(step.name, goal, step.up, True, step.quiet))
    return tuple(out)


def look(profile: Profile, places: list[Path], iron: Iron = Iron(), level: str = AUTO) -> list[State]:
    texts, iron = [load(path) for path in places], sized(profile, places, iron)
    out = []
    for row in profile.rows:
        mine = texts if profile is GTA else texts[row.file:row.file + 1]
        wanted = targets(profile, row, iron, level)
        states = [_state(profile, row, wanted, text) for text in mine]
        states = [state for state in states if state]
        if states:
            # у GTA V и FiveM по своему файлу: показываем тот, где есть что менять
            out.append(next((state for state in states if state.change), states[0]))
    return out


def sized(profile: Profile, places: list[Path], iron: Iron) -> Iron:
    """Сколько точек рисует сама игра: это записано в её же файле."""
    if not profile.levels or not places or iron.pixels:
        return iron
    text = load(places[0])
    return replace(iron, pixels=round(value(get(profile, text, "ScreenWidth") or "0") * value(get(profile, text, "ScreenHeight") or "0")))


def _state(profile: Profile, row: Row, wanted: tuple[Setting, ...], text: str) -> State | None:
    now = {s.name: get(profile, text, s.name) for s in wanted}
    first = now[wanted[0].name]
    if first is None:
        return None
    checked = tuple(s for s in wanted if not s.quiet)
    if row.key == "shadows" and value(first) <= 0:
        checked = wanted[:1]  # теней нет вовсе, их мягкость и длина ничего не стоят
    heavy = any(s.heavy(now[s.name]) for s in checked)
    change = any(s.off(now[s.name]) for s in checked)
    if row.words == "cap":
        heavy = change = value(first) == 0 or value(first) > value(wanted[0].light)
    # называем ту строку, из-за которой настройка другая: главная из них могла быть и в порядке
    shown = next((s for s in checked if change and s.off(now[s.name])), wanted[0])
    return State(row, shown.name, now[shown.name], shown.light if change else now[shown.name], heavy, change)


def level_now(profile: Profile, places: list[Path], iron: Iron = Iron()) -> str:
    """Какой уровень стоит сейчас. Пусто: свой, ни на один не похож."""
    return next((level for level in (*reversed(profile.levels), AUTO) if places and profile.levels
                 and not any(state.change for state in look(profile, places, iron, level))), "")


def apply(profile: Profile, places: list[Path], picked: set[str], journal, iron: Iron = Iron(), level: str = AUTO) -> int:
    """Меняет отмеченное. Возвращает, сколько настроек изменилось."""
    if who := holders(profile):
        raise GameRunning(profile.name, who)
    iron = sized(profile, places, iron)
    wrong = {state.row.key for state in look(profile, places, iron, level) if state.change}
    done = set()
    for number, path in enumerate(places):
        text = load(path)
        was, new = {}, {}
        for row in profile.rows:
            if row.key not in picked or row.key not in wrong or (profile is not GTA and row.file != number):
                continue
            for setting in targets(profile, row, iron, level):
                now = get(profile, text, setting.name)
                if now is not None and (setting.off(now) or (row.words == "cap" and value(now) == 0)):
                    was[setting.name], new[setting.name] = now, setting.light
                    done.add(row.key)
        if new:
            _write(profile, path, text, was, new, journal)
    return len(done)


def _write(profile: Profile, path: Path, text: str, was: dict, new: dict, journal) -> None:
    known = journal.active("profile", str(path))
    before = {**was, **(known["before"] if known else {})}
    after = {**(known.get("after", {}) if known else {}), **new}
    ident = journal.open("profile", str(path), before, game=profile.key, after=after)
    journal.amend(ident, before=before)
    try:
        _backup(profile, path)
        save(path, put(profile, text, new))
        fresh = load(path)
        if any(get(profile, fresh, name) != wanted for name, wanted in new.items()):
            raise OSError("файл настроек не записался")
    except Exception:
        if not known:
            journal.drop(ident)
        raise


def undo(entry: dict) -> None:
    """Возвращает прежние значения, но только там, где после нас ничего не меняли."""
    profile, path = BY_KEY[entry["game"]], Path(entry["key"])
    if who := holders(profile):
        raise GameRunning(profile.name, who)
    if not path.is_file():
        return  # игру удалили вместе с настройками
    text = load(path)
    back = {name: old for name, old in entry["before"].items()
            if (now := get(profile, text, name)) is not None and value(now) == value(entry["after"].get(name, now))}
    if back:
        save(path, put(profile, text, back))
