"""Настройки графики внутри игр: что съедает кадры и как это облегчить.

Меняется только файл настроек, тот самый, который пишет меню игры. Файлы и память самой игры
программа не трогает, а пока игра запущена, не открывает и настройки.
"""

from __future__ import annotations

import os
import re
import stat
import time
from dataclasses import dataclass
from pathlib import Path

from ..core import log, paths
from . import games, winapi

LOG = log.get("profiles")
KEEP = 20  # столько прежних копий файлов настроек храним


class GameRunning(OSError):
    """Игра открыта: при выходе она всё равно запишет свои настройки поверх наших."""


@dataclass(frozen=True)
class Setting:
    """Строка в файле игры. light: лёгкое значение, up: лёгкое значит «не меньше», а не «не больше»."""

    name: str
    light: str
    up: bool = False

    def heavy(self, now: str | None) -> bool:
        if now is None:
            return False
        number, goal = value(now), value(self.light)
        return number < goal if self.up else number > goal


@dataclass(frozen=True)
class Row:
    """Одна настройка в меню игры. gain: 3 очень заметно, 2 заметно, 1 чуть-чуть, 0 не про кадры."""

    key: str
    icon: str
    settings: tuple[Setting, ...]
    gain: int
    words: str  # какими словами называть значения
    pick: bool = True  # отметить сразу
    file: int = 0


@dataclass(frozen=True)
class Profile:
    key: str
    name: str
    exe: str  # чей значок показать
    running: re.Pattern
    pattern: str  # как в файле записано значение: {name} заменяется на имя
    rows: tuple[Row, ...]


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


GTA = Profile(
    "gta5", "GTA V, GTA 5 RP", "gta5.exe", re.compile(r"^(gta5|playgtav|ragemp|ecef_process|fivem|altv)", re.I),
    r'(<{name}\s+value=")([^"]*)(")',
    (
        Row("msaa", "scan-search", _down(("MSAA", "0"), ("MSAAFragments", "0"), ("MSAAQuality", "0")), 3, "times"),
        Row("mirror", "layers", _down(("ReflectionMSAA", "0")), 2, "times"),
        Row("fxaa", "sparkles", (Setting("FXAA_Enabled", "true", True),), 0, "switch"),
        Row("shadows", "moon-star", _down(("ShadowQuality", "1"), ("Shadow_SoftShadows", "0"),
                                         ("Shadow_LongShadows", "false"), ("UltraShadows_Enabled", "false"),
                                         ("Shadow_ParticleShadows", "false"), ("Shadow_Distance", "1.000000")),
            2, "shadow"),
        Row("grass", "leaf", _down(("GrassQuality", "0")), 2, "level"),
        Row("reflections", "monitor", _down(("ReflectionQuality", "1")), 2, "level"),
        Row("effects", "zap", _down(("PostFX", "1"), ("DoF", "false"), ("MotionBlurStrength", "0.000000")), 2, "level"),
        Row("far", "eye", _down(("MaxLodScale", "0.000000"), ("LodScale", "0.500000")), 2, "share"),
        Row("stream", "hard-drive", _down(("HdStreamingInFlight", "false")), 1, "switch"),
        Row("textures", "image", _down(("TextureQuality", "1")), 1, "level", pick=False),
        Row("water", "globe", _down(("WaterQuality", "1")), 1, "level", pick=False),
        Row("crowd", "network", _down(("CityDensity", "0.500000"), ("PedVarietyMultiplier", "0.500000"),
                                      ("VehicleVarietyMultiplier", "0.500000")), 1, "share", pick=False),
        Row("depth", "layers", _down(("Tessellation", "0"), ("SSAO", "1")), 1, "level", pick=False),
    ))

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


def running(profile: Profile) -> bool:
    return any(profile.running.match(name) for name, _parent in winapi.processes().values())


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


# --- что тяжело и как облегчить -------------------------------------------------------------------------

@dataclass
class State:
    """Одна настройка сейчас: тяжёлая она или уже лёгкая. name: какая строка файла это решила."""

    row: Row
    name: str
    now: str
    goal: str
    heavy: bool


def targets(profile: Profile, row: Row, vram: float = 0, hertz: int = 0) -> tuple[Setting, ...]:
    """Лёгкие значения с поправкой на железо."""
    if row.words == "cap":
        # выше трёх обновлений экрана разницы уже не видно, а видеокарта греется
        return (Setting(row.settings[0].name, str(min(400, max(180, 3 * (hertz or 60))))),)
    if profile is GTA and row.key == "textures":
        return (Setting("TextureQuality", "2" if vram >= 7 else "1" if vram >= 3 or not vram else "0"),)
    return row.settings


def look(profile: Profile, places: list[Path], vram: float = 0, hertz: int = 0) -> list[State]:
    texts = [load(path) for path in places]
    out = []
    for row in profile.rows:
        if profile is GTA:
            text = texts[0]
        elif row.file < len(texts):
            text = texts[row.file]
        else:
            continue
        wanted = targets(profile, row, vram, hertz)
        now = {s.name: get(profile, text, s.name) for s in wanted}
        first = now[wanted[0].name]
        if first is None:
            continue
        heavy = any(s.heavy(now[s.name]) for s in wanted)
        if row.words == "cap":
            heavy = value(first) == 0 or value(first) > value(wanted[0].light)
        elif row.key == "shadows" and value(first) == 0:
            heavy = False  # теней нет вовсе, их мягкость ничего не стоит
        # называем ту строку, из-за которой настройка тяжёлая: главная из них могла быть и лёгкой
        shown = next((s for s in wanted if heavy and s.heavy(now[s.name])), wanted[0])
        out.append(State(row, shown.name, now[shown.name], shown.light if heavy else now[shown.name], heavy))
    return out


def apply(profile: Profile, places: list[Path], picked: set[str], journal, vram: float = 0, hertz: int = 0) -> int:
    """Облегчает отмеченное. Возвращает, сколько настроек изменилось."""
    if running(profile):
        raise GameRunning(profile.name)
    heavy = {state.row.key for state in look(profile, places, vram, hertz) if state.heavy}
    done = set()
    for number, path in enumerate(places):
        text = load(path)
        was, new = {}, {}
        for row in profile.rows:
            if row.key not in picked or row.key not in heavy or (profile is not GTA and row.file != number):
                continue
            for setting in targets(profile, row, vram, hertz):
                now = get(profile, text, setting.name)
                if now is not None and (setting.heavy(now) or (row.words == "cap" and value(now) == 0)):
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
    if running(profile):
        raise GameRunning(profile.name)
    if not path.is_file():
        return  # игру удалили вместе с настройками
    text = load(path)
    back = {name: old for name, old in entry["before"].items()
            if (now := get(profile, text, name)) is not None and value(now) == value(entry["after"].get(name, now))}
    if back:
        save(path, put(profile, text, back))
