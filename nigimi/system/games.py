"""Поиск игр: библиотеки Steam, Epic, GOG и Riot, известные exe и полноэкранный режим."""

from __future__ import annotations

import ctypes
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

import psutil

from ..core import log
from . import registry, screen, winapi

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
# клиенты серверов GTA: свои файлы они держат отдельно от игры и тоже за ними следят
CLIENTS = re.compile(r"ragemp|rage_?mp|gta.*rp|altv|fivem|majestic", re.I)
# в этих папках лежит много разного, поэтому своей считается следующая ступенька
SHARED = {"program files", "program files (x86)", "programdata", "appdata", "local", "locallow", "roaming", "programs",
          "desktop", "documents", "downloads", "games", "steam", "steamlibrary", "steamapps", "common", "epic games",
          "riot games", "rockstar games", "xboxgames", "игры"}


def home(path: str) -> str:
    """Папка, в которой программа живёт целиком: d:\\rp для d:\\rp\\cef\\ui.exe. Пустая, если это сама Windows."""
    parts = path.lower().split("\\")[:-1]
    if len(parts) < 2 or parts[1] == "windows":
        return ""
    step = 3 if parts[1] == "users" else 1
    while step < len(parts) - 1 and parts[step] in SHARED:
        step += 1
    return "\\".join(parts[:step + 1])


def rooms(found: tuple[int, str, str] | None, games: list[Game]) -> list[str]:
    """Папки запущенной игры: её собственная и тех, кто работает вместе с ней, вроде RAGE MP."""
    if not found:
        return []
    low = found[1].lower()
    out = [next((g.folder for g in games if g.folder and low.startswith(g.folder + "\\")), "")
           or home(low) or low.rpartition("\\")[0]]
    running = winapi.processes()
    family, parent = {found[0]}, found[0]
    while (parent := running.get(parent, ("", 0))[1]) in running and parent not in family:
        if running[parent][0] in LAUNCHERS:
            break
        family.add(parent)
    children = {found[0]}
    while children:
        children = {pid for pid, (_, owner) in running.items() if owner in children} - family
        family |= children
    family |= {pid for pid, (name, _) in running.items() if CLIENTS.search(name)}
    for pid in sorted(family - {found[0]}):
        folder = home(winapi.process_path(pid))
        if folder and not any(folder == known or folder.startswith(known + "\\") for known in out):
            out.append(folder)
    return out


def fullscreen_pid() -> int:
    """PID программы, которая заняла весь экран через Direct3D. 0, если такой нет."""
    state = ctypes.c_int()
    if winapi.shell32.SHQueryUserNotificationState(ctypes.byref(state)) or state.value != 3:
        return 0
    return screen.front()[1]


def _weight(pid: int) -> int:
    """Сколько памяти заняла программа. Сама игра всегда тяжелее своих помощников."""
    try:
        return psutil.Process(pid).memory_info().rss
    except psutil.Error:
        return 0


# во весь экран, но не игры
NOT_GAMES = {"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "browser.exe", "brave.exe", "vivaldi.exe", "vlc.exe",
             "mpc-hc64.exe", "mpc-be64.exe", "potplayermini64.exe", "mpv.exe", "wmplayer.exe", "kodi.exe", "obs64.exe",
             "explorer.exe", "wallpaper32.exe", "wallpaper64.exe", "powerpnt.exe", "applicationframehost.exe",
             "discord.exe", "telegram.exe", "zoom.exe", "ms-teams.exe", "mstsc.exe", "anydesk.exe", "teamviewer.exe",
             "vmware.exe", "virtualboxvm.exe", "nigimi.exe",
             "snippingtool.exe", "sharex.exe", "lightshot.exe", "greenshot.exe", "gamebar.exe", "nvidia overlay.exe",
             "nvidia share.exe", "steamwebhelper.exe", "gameoverlayui.exe", "gameoverlayui64.exe"}


def looks_like_game(path: str) -> bool:
    """Незнакомая программа во весь экран похожа на игру, если это не браузер, не видео и не сама Windows."""
    low = path.lower()
    return bool(low) and low.rsplit("\\", 1)[-1] not in NOT_GAMES and low.split("\\")[1:2] != ["windows"]


def plain_name(path: str) -> str:
    """Имя игры из имени файла: Palworld для Palworld-Win64-Shipping.exe."""
    name = os.path.splitext(path.rsplit("\\", 1)[-1])[0]
    return re.sub(r"([-_ ](win(64|32)|x64|x86|dx1[12]|vulkan|shipping|release))+$", "", name, flags=re.I)


class Detector:
    """Следит, запущена ли игра. Снимок процессов стоит пару миллисекунд, поэтому можно часто."""

    def __init__(self) -> None:
        self.games: list[Game] = []
        self.ignored: set[str] = set()
        self.sure = False  # найденное точно игра, а не просто что-то во весь экран
        self._guess: tuple[int, str, str] | None = None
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

    def _surely(self, path: str) -> bool:
        """Это точно сама игра: программа знает её в лицо, или человек показал на неё сам."""
        low = path.lower()
        return low.rsplit("\\", 1)[-1] in KNOWN or any(g.source == "custom" and g.exe == low for g in self.games)

    def _choose(self, fits: list[tuple[int, str, str]]) -> tuple[int, str, str] | None:
        """Выбирает саму игру из всех программ её папки. Рядом живут лаунчеры и защитники, они кадров не рисуют."""
        windows, front = screen.windowed(), screen.front()[1]
        real = [f for f in fits if f[0] in windows or self._surely(f[1])]
        return max(real, default=None, key=lambda f: (self._surely(f[1]), f[0] == front, f[0] in windows, _weight(f[0])))

    def find(self, processes: dict[int, tuple[str, int]] | None = None) -> tuple[int, str, str] | None:
        """(PID, путь, название) запущенной игры. В sure остаётся, можно ли за неё ручаться."""
        processes = winapi.processes() if processes is None else processes
        known, fits = {}, []
        for pid, (name, _parent) in processes.items():
            key = (pid, name)
            path = self._paths.get(key)
            if path is None:
                path = winapi.process_path(pid)
            known[key] = path
            title = self.match(path)
            if title:
                fits.append((pid, path, title))
        self._paths = known
        best = self._choose(fits) if fits else None
        self.sure = best is not None
        return best or (self._unknown() if winapi.WINDOWS else None)

    def _unknown(self) -> tuple[int, str, str] | None:
        """Игра, которой нет ни в одной библиотеке: незнакомая программа во весь экран."""
        window, pid = screen.front()
        path = self._path(pid)
        if window and path and looks_like_game(path) and path.lower() not in self.ignored and screen.covers(window):
            self._guess = pid, path, plain_name(path)
            self.sure = fullscreen_pid() == pid  # через Direct3D весь экран занимают только игры
        elif self._guess and self._path(self._guess[0]) != self._guess[1]:
            self._guess = None  # закрылась
        return self._guess

    def _path(self, pid: int) -> str:
        return next((path for (number, _), path in self._paths.items() if number == pid), "")
