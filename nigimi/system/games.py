"""Поиск игр: библиотеки Steam, Epic, GOG и Riot, известные exe и полноэкранный режим."""

from __future__ import annotations

import ctypes
import json
import os
import re
from ctypes import wintypes as w
from dataclasses import dataclass
from pathlib import Path

from ..core import log
from . import registry, winapi

LOG = log.get("games")

# то, что лежит в библиотеке Steam, но игрой не является
STEAM_TOOLS = {"228980", "431960", "250820", "1070560", "1391110", "1493710", "1628350", "629520", "365670", "1826330"}
STEAM_TOOL_WORDS = ("steamworks", "proton", "steam linux runtime", "wallpaper engine", "steamvr", "soundpad",
                    "dedicated server", "sdk", "blender", "obs studio")

KNOWN = {
    "cs2.exe": "Counter-Strike 2", "csgo.exe": "CS:GO", "dota2.exe": "Dota 2", "rustclient.exe": "Rust",
    "valorant-win64-shipping.exe": "VALORANT", "league of legends.exe": "League of Legends",
    "fortniteclient-win64-shipping.exe": "Fortnite", "r5apex.exe": "Apex Legends", "r5apex_dx12.exe": "Apex Legends",
    "gta5.exe": "GTA V", "gta5_enhanced.exe": "GTA V Enhanced", "rdr2.exe": "Red Dead Redemption 2",
    "tslgame.exe": "PUBG", "robloxplayerbeta.exe": "Roblox", "minecraft.windows.exe": "Minecraft",
    "overwatch.exe": "Overwatch 2", "destiny2.exe": "Destiny 2", "escapefromtarkov.exe": "Escape from Tarkov",
    "worldoftanks.exe": "Мир танков", "tanki.exe": "Мир танков", "worldofwarships64.exe": "World of Warships",
    "aces.exe": "War Thunder", "genshinimpact.exe": "Genshin Impact", "starrail.exe": "Honkai: Star Rail",
    "zenlesszonezero.exe": "Zenless Zone Zero", "wow.exe": "World of Warcraft", "diablo iv.exe": "Diablo IV",
    "warframe.x64.exe": "Warframe", "rocketleague.exe": "Rocket League", "deadlock.exe": "Deadlock",
    "marvel-win64-shipping.exe": "Marvel Rivals", "eldenring.exe": "Elden Ring", "cod.exe": "Call of Duty",
    "bf2042.exe": "Battlefield 2042", "bf6.exe": "Battlefield 6", "standoff2.exe": "Standoff 2",
    "fivem_gtaprocess.exe": "FiveM", "gta_sa.exe": "GTA: San Andreas", "samp.exe": "SA-MP",
}
# вспомогательные программы внутри папок игр: ими игра не начинается
HELPERS = re.compile(r"(crash|report|launcher|setup|unins|redist|easyanticheat|eac|battleye|beservice|helper|"
                     r"overlay|updater|install|bugsplat|cef|webview|subprocess|vconsole|dxsetup|prereq)", re.I)


@dataclass(frozen=True)
class Game:
    name: str
    folder: str  # папка игры в нижнем регистре, пустая у добавленных по одному exe
    source: str  # steam, epic, gog, riot, custom, known
    exe: str = ""  # полный путь в нижнем регистре, если известен
    size: int = 0  # сколько занимает, по словам магазина. 0: неизвестно
    number: str = ""  # номер в Steam
    art: str = ""  # картинка из кэша Steam: за значком не надо лезть в папку игры


def _vdf(text: str) -> list[tuple[str, str]]:
    return re.findall(r'"([^"\n]+)"\s+"((?:[^"\\]|\\.)*)"', text)


def steam_root() -> str:
    for hive, path, name in (("HKCU", r"Software\Valve\Steam", "SteamPath"),
                             ("HKLM", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        value = registry.read(hive, path, name)
        if value and value[0]:
            return os.path.normpath(value[0])
    return ""


def steam_art(root: str, number: str) -> str:
    """Значок игры, который Steam уже скачал для своей библиотеки."""
    cache = Path(root, "appcache", "librarycache")
    old = cache / f"{number}_icon.jpg"
    if old.is_file():
        return str(old)
    try:  # в новых версиях у каждой игры своя папка, а значок назван длинным хешем
        return next((str(p) for p in (cache / number).glob("*.jpg") if re.fullmatch(r"[0-9a-f]{40}", p.stem)), "")
    except OSError:
        return ""


def steam(root: str) -> list[Game]:
    if not root:
        return []
    folders = {root}
    try:
        text = Path(root, "steamapps", "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        folders |= {os.path.normpath(value.replace("\\\\", "\\")) for key, value in _vdf(text) if key == "path"}
    except OSError:
        pass
    found = {}
    for folder in folders:
        apps = Path(folder, "steamapps")
        for manifest in apps.glob("appmanifest_*.acf"):
            try:
                info = dict(reversed(_vdf(manifest.read_text(encoding="utf-8", errors="replace"))))
            except OSError:
                continue
            name, place, number = info.get("name", ""), info.get("installdir", ""), info.get("appid", "")
            if not name or not place or number in STEAM_TOOLS or any(t in name.lower() for t in STEAM_TOOL_WORDS):
                continue
            full = str(apps / "common" / place)
            size = info.get("SizeOnDisk", "")
            found[full.lower()] = Game(name, full.lower(), "steam", size=int(size) if size.isdigit() else 0,
                                       number=number, art=steam_art(root, number))
    return list(found.values())


def epic(folder: Path) -> list[Game]:
    out = []
    for item in folder.glob("*.item"):
        try:
            info = json.loads(item.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
        name, place, exe = info.get("DisplayName"), info.get("InstallLocation"), info.get("LaunchExecutable", "")
        if not name or not place or "games" not in [c.lower() for c in info.get("AppCategories", ["games"])]:
            continue
        place = os.path.normpath(place)
        size = info.get("InstallSize", 0)
        out.append(Game(name, place.lower(), "epic", os.path.normpath(os.path.join(place, exe)).lower() if exe else "",
                        size=size if isinstance(size, int) else 0))
    return out


def gog() -> list[Game]:
    out = []
    base = r"SOFTWARE\WOW6432Node\GOG.com\Games"
    for number in registry.subkeys("HKLM", base):
        name, place = (registry.read("HKLM", f"{base}\\{number}", n) for n in ("gameName", "path"))
        if name and place and place[0]:
            out.append(Game(name[0], os.path.normpath(place[0]).lower(), "gog"))
    return out


def library() -> list[Game]:
    """Все найденные игры. Чтение нескольких папок, занимает доли секунды."""
    found: list[Game] = []
    data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    for title, job in (("Steam", lambda: steam(steam_root())),
                       ("Epic", lambda: epic(Path(data, "Epic", "EpicGamesLauncher", "Data", "Manifests"))),
                       ("GOG", gog)):
        try:
            found += job()
        except OSError:
            LOG.exception("Библиотека %s не прочиталась", title)
    return sorted(found, key=lambda g: g.name.lower())


# эти запускают игры, но живут отдельно от них
LAUNCHERS = {"steam.exe", "explorer.exe", "epicgameslauncher.exe", "galaxyclient.exe", "riotclientservices.exe",
             "battle.net.exe", "eadesktop.exe", "svchost.exe", "cmd.exe", "nigimi.exe"}


def rooms(found: tuple[int, str, str] | None, games: list[Game]) -> list[str]:
    """Папки запущенной игры: её собственная и та, откуда её подняли, если это загрузчик вроде RAGE MP."""
    if not found:
        return []
    low = found[1].lower()
    out = [next((g.folder for g in games if g.folder and low.startswith(g.folder + "\\")), "") or low.rpartition("\\")[0]]
    parent = winapi.processes().get(found[0], ("", 0))[1]
    folder, _, name = winapi.process_path(parent).lower().rpartition("\\") if parent else ("", "", "")
    if folder and name not in LAUNCHERS:
        out.append(folder)
    return out


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_int32), ("top", ctypes.c_int32), ("right", ctypes.c_int32), ("bottom", ctypes.c_int32)]


def fullscreen_pid() -> int:
    """PID программы, которая заняла весь экран через Direct3D. 0, если такой нет."""
    state = ctypes.c_int()
    if winapi.shell32.SHQueryUserNotificationState(ctypes.byref(state)) or state.value != 3:
        return 0
    winapi.user32.GetForegroundWindow.restype = w.HWND
    window = winapi.user32.GetForegroundWindow()
    pid = w.DWORD()
    winapi.user32.GetWindowThreadProcessId(w.HWND(window), ctypes.byref(pid))
    return pid.value


# полноэкранные, но не игры
NOT_GAMES = {"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "browser.exe", "brave.exe", "vlc.exe",
             "mpc-hc64.exe", "mpc-be64.exe", "potplayermini64.exe", "obs64.exe", "explorer.exe", "wallpaper32.exe",
             "wallpaper64.exe", "powerpnt.exe", "applicationframehost.exe", "discord.exe", "nigimi.exe", "kodi.exe"}


class Detector:
    """Следит, запущена ли игра. Снимок процессов стоит пару миллисекунд, поэтому можно часто."""

    def __init__(self) -> None:
        self.games: list[Game] = []
        self.ignored: set[str] = set()
        self._paths: dict[tuple[int, str], str] = {}

    def configure(self, games: list[Game], ignored: set[str]) -> None:
        self.games = games
        self.ignored = {p.lower() for p in ignored}

    def match(self, path: str) -> str | None:
        """Название игры по пути к exe."""
        low = path.lower()
        name = low.rsplit("\\", 1)[-1]
        if not low or low in self.ignored:
            return None
        for game in self.games:
            if game.source == "custom" and game.exe == low:
                return game.name
        if name in KNOWN:
            return KNOWN[name]
        if HELPERS.search(name):
            return None
        for game in self.games:
            if game.folder and low.startswith(game.folder + "\\"):
                return game.name
        return None

    def find(self, processes: dict[int, tuple[str, int]] | None = None) -> tuple[int, str, str] | None:
        """(PID, путь, название) запущенной игры."""
        processes = winapi.processes() if processes is None else processes
        known = {}
        best = None
        for pid, (name, _parent) in processes.items():
            key = (pid, name)
            path = self._paths.get(key)
            if path is None:
                path = winapi.process_path(pid)
            known[key] = path
            title = self.match(path)
            if title and (best is None or pid > best[0]):
                best = (pid, path, title)
        self._paths = known
        if best:
            return best
        pid = fullscreen_pid() if winapi.WINDOWS else 0
        if pid:
            path = winapi.process_path(pid)
            name = path.lower().rsplit("\\", 1)[-1]
            if path and name not in NOT_GAMES and path.lower() not in self.ignored:
                return pid, path, os.path.splitext(os.path.basename(path.replace("\\", "/")))[0]
        return None
