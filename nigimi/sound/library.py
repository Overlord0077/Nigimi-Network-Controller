"""Сама находит звуковые файлы: сначала в папках человека, потом на остальных дисках."""

from __future__ import annotations

import ctypes
import html
import os
import re
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..core import log
from ..system import files, winapi

LOG = log.get("library")
MB = 1024 ** 2
KINDS = {".mp3", ".wav", ".m4a", ".aac", ".wma", ".flac", ".ogg", ".opus"}
MUSIC = {".mp3", ".m4a", ".flac", ".wma"}  # на остальных дисках берём только это: wav и ogg там почти всегда чужие
BIGGEST = 200 * MB
LONGEST = 30 * 60
SHORT = 30  # до стольких секунд это звук, дальше уже музыка
DEEPEST = 12
WET = 3  # секунд: файл моложе этого, может быть, ещё пишется
NEAR = 300  # за столькими вложенными папками следим, чтобы заметить скачанное
BREATH = 0.03  # пауза после каждого нового звука, пока идёт игра: процессор нужнее ей
OWN = {"music": "{4BD8D571-6D19-48D3-BE97-422220080E43}", "downloads": winapi.DOWNLOADS,
       "desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "documents": winapi.DOCUMENTS,
       "videos": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}"}
# здесь лежат программы и игры, своей музыки тут не бывает
STRANGE = {"node_modules", "site-packages", "steamapps", "steamlibrary", "epic games", "riot games", "rockstar games",
           "xboxgames", "windowsapps", "appdata", "$recycle.bin", "__pycache__"}
TOOLS = {"lib", "include", "share"}  # рядом с bin это набор инструментов: тысячи папок и ни одной песни
PROJECT = {"assets", "projectsettings"}  # проект Unity: внутри сотни чужих щелчков и шагов
# по этим файлам и папкам видно, что рядом игра, программа или чужой код, а не музыка человека
GAME_FILES = {".bsp", ".mdl", ".wad", ".vpk", ".gma", ".vtf", ".vmt", ".spr", ".pak", ".pck", ".rpf", ".ytd", ".awc", ".bnk",
              ".fsb", ".uasset", ".umap", ".unity", ".prefab", ".rpgmvp", ".rpyc", ".jar", ".asar", ".dll", ".sln", ".csproj"}
CODE_FILES = {"package.json", "pyproject.toml", "requirements.txt", "composer.json", "cargo.toml", "go.mod", "project.godot"}
ENGINES = {"cstrike", "valve", "czero", "hl2", "csgo", "garrysmod", "left4dead2", "steamapps", ".git", ".svn"}
SOUNDS = {"sound", "sounds", "audio", "sfx"}
PARTS = {"models", "textures", "sprites", "maps", "materials", "shaders", "gfx", "levels", "meshes"}  # с чем в играх лежат звуки
HIDDEN = 0x2 | 0x4  # скрытое или системное
DISK_TURN = 22  # ThreadIoPriority: очередь потока к диску. 0: после всех, 2: обычная


@dataclass(frozen=True)
class Found:
    path: str
    size: int
    changed: int


def own_folders() -> list[str]:
    return [folder for ident in OWN.values() if (folder := winapi.known_folder(ident)) and os.path.isdir(folder)]


def soundpad() -> list[str]:
    """Звуки из списка Soundpad, если он стоит. Сам список только читаем."""
    path = Path(os.environ.get("APPDATA", ""), "Leppsoft", "soundlist.spl")
    try:
        text = path.read_text(encoding="utf-8", errors="replace") if path.stat().st_size < 20 * MB else ""
    except OSError:
        return []
    return list(dict.fromkeys(html.unescape(found) for found in re.findall(r'\burl="([^"]+)"', text)))


def take(path: str, info: os.stat_result) -> Found | None:
    """Подходит ли файл по размеру. Пустые и огромные не берём."""
    return Found(path, info.st_size, int(info.st_mtime)) if 0 < info.st_size <= BIGGEST else None


def single(path: str) -> Found | None:
    try:
        return take(path, os.stat(path)) if Path(path).suffix.lower() in KINDS else None
    except OSError:
        return None


def marks(folders: Iterable[str]) -> dict[str, int]:
    """Отметки времени: такая меняется, когда в самой папке появился, пропал или сменил имя файл.

    Смотрим и те папки, что лежат прямо в этих: Telegram, например, складывает скачанное в свою внутри «Загрузок».
    """
    found = {}
    for folder in folders:
        inside = []
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    name = entry.name.lower()
                    if entry.is_dir(follow_symlinks=False) and name not in STRANGE and not name.startswith("."):
                        inside.append(entry.path)
        except OSError:
            pass
        for path in (folder, *inside[:NEAR]):
            if winapi.may_open(os.path.join(path, "")):
                try:
                    found[path] = os.stat(path).st_mtime_ns
                except OSError:
                    found[path] = 0
    return found


def walk(root: str, kinds: Iterable[str], skip: Iterable[str] = (), stopped: Callable[[], bool] = lambda: False,
         own: bool = True, deepest: int = DEEPEST) -> Iterator[Found]:
    """Обходит папку. Туда, где лежат программы, не заглядывает: их звуки человеку не нужны."""
    skip = tuple(folder.lower().rstrip("\\/") for folder in skip if folder)
    waiting = [(root, 0)]
    while waiting and not stopped():
        folder, depth = waiting.pop()
        if folder.lower().rstrip("\\/") in skip or not winapi.may_open(os.path.join(folder, "")):
            continue
        inside, sounds, names, program = [], [], set(), False
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                        marks = getattr(info, "st_file_attributes", 0)
                        if entry.is_symlink() or (marks & files.LINK and not marks & files.CLOUD):
                            continue
                        name = entry.name.lower()
                        if entry.is_dir(follow_symlinks=False):
                            names.add(name)
                            if not marks & HIDDEN and name not in STRANGE and not name.startswith("."):
                                inside.append((entry.path, depth + 1))
                            continue
                    except OSError:
                        continue
                    ending = os.path.splitext(name)[1]
                    program = program or ending == ".dll" or (ending == ".exe" and not own)
                    # файл из облака пришлось бы сначала скачать, поэтому без спроса его не трогаем
                    if ending in kinds and not marks & files.CLOUD and (one := take(entry.path, info)):
                        sounds.append(one)
        except OSError:
            continue
        if depth and (program or ("bin" in names and names & TOOLS) or PROJECT <= names):
            continue
        yield from sounds
        if depth < deepest:
            waiting += reversed(inside)


class Judge:
    """Чей это звук: человека или игры, программы и чужого проекта. Смотрит на соседние файлы, ничего не меняет."""

    def __init__(self, own: Iterable[str], trusted: Iterable[str]) -> None:
        self._trusted = {_plain(folder) for folder in trusted}  # эти папки человек добавил сам
        self._tops = set(self._trusted)  # выше своих папок не смотрим: там весь компьютер
        for folder in map(_plain, own):
            while folder not in self._tops:
                self._tops.add(folder)
                folder = os.path.dirname(folder)
        self._seen: dict[str, bool | None] = {}

    def owner(self, path: str) -> str | None:
        """Папка игры, которой принадлежит звук. Пусто: звук свой. None: сейчас не посмотреть, например вынули флешку."""
        found, folder = "", os.path.dirname(path)
        if self._foreign(folder) is None:
            return None
        while (plain := _plain(folder)) not in self._tops and os.path.dirname(folder) != folder:
            if self._foreign(folder):
                found = folder
            folder = os.path.dirname(folder)
        return "" if plain in self._trusted else found

    def _foreign(self, folder: str) -> bool | None:
        plain = _plain(folder)
        if plain not in self._seen:
            self._seen[plain] = self._look(folder)
        return self._seen[plain]

    @staticmethod
    def _look(folder: str) -> bool | None:
        if not winapi.may_open(os.path.join(folder, "")):
            return True  # папка игры, которая сейчас запущена
        inside, endings, names = set(), set(), set()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    name = entry.name.lower()
                    if entry.is_dir(follow_symlinks=False):
                        inside.add(name)
                    else:
                        names.add(name)
                        endings.add(os.path.splitext(name)[1])
        except OSError:
            return None
        return bool(endings & GAME_FILES or names & CODE_FILES or inside & ENGINES or PROJECT <= inside
                    or ("bin" in inside and inside & TOOLS) or (inside & SOUNDS and len(inside & PARTS) > 1))


def _plain(folder: str) -> str:
    return os.path.normpath(folder).lower()


def other_places(games: Iterable[str], known: Iterable[str]) -> tuple[list[str], list[str]]:
    """Остальные диски: что обойти и что пропустить. Папки игр, Windows и программ не открываем."""
    letters = [f"{drive.letter}:\\" for drive in files.drives()]
    skip = [*games, *known]
    for letter in letters:
        skip += [letter + name for name in files.SYSTEM_NAMES if name != "users"]
    return letters, skip


class Scout:
    """Обход мест, где бывают звуки. Работает в фоне и уступает диск остальным программам."""

    def __init__(self, shelf, measure: Callable[[str], float]) -> None:
        self._shelf, self._measure = shelf, measure
        self._stopped: Callable[[], bool] = lambda: False
        self._told: Callable[[str], None] = lambda _place: None
        self._anywhere: Callable[[], bool] = lambda: True
        self._judge = Judge((), ())
        self._now = 0  # когда звук появился в списке. 0: список собираем впервые, новинок ещё нет
        self.fresh = 0

    def _begin(self, stopped: Callable[[], bool], told: Callable[[str], None]) -> None:
        self._stopped, self._told, self.fresh = stopped, told, 0
        self._now = int(time.time()) if self._shelf.all() else 0

    def sort_out(self) -> None:
        """Делит звуки на свои и чужие. Новые потом делятся сразу, как только нашлись."""
        self._judge = Judge(own_folders(), self._shelf.folders)
        self._shelf.sort_out(self._judge.owner)

    def run(self, games: Iterable[str], anywhere: Callable[[], bool], stopped: Callable[[], bool],
            told: Callable[[str], None]) -> bool:
        """Сначала папки человека, потом остальные диски. True, если обошли всё.

        anywhere: можно ли сейчас трогать остальные диски. Пока идёт игра, они нужны ей, а «Загрузки» и «Музыка» ей не мешают.
        """
        self._begin(stopped, told)
        self._anywhere = anywhere
        with _in_background():
            gone = self._shelf.tidy()
            self.sort_out()
            told("")
            for path in soundpad():
                if stopped():
                    break
                if one := single(path):
                    self._take(one)
            own = [*self._shelf.folders, *own_folders()]
            for folder in own:
                self._look(folder, KINDS, ())
            if anywhere() and not stopped():
                self._stopped = lambda: stopped() or not anywhere()
                letters, skip = other_places(games, own)
                for letter in letters:
                    self._look(letter, MUSIC, skip, own=False)
        if self.fresh or gone:
            self._shelf.save()
        return anywhere() and not stopped()

    def glance(self, folders: Iterable[str]) -> bool:
        """Только сами папки, без вложенных: сюда браузер кладёт скачанное. True, если какой-то файл ещё пишется."""
        self._begin(lambda: False, lambda _place: None)
        self._judge, wet = Judge(own_folders(), self._shelf.folders), False
        with _in_background():
            for folder in folders:
                for one in walk(folder, KINDS, deepest=0):
                    if 0 <= time.time() - one.changed < WET:
                        wet = True
                    else:
                        self._take(one)
        if self.fresh:
            self._shelf.save()
        return wet

    def bring(self, paths: Iterable[str], stopped: Callable[[], bool], told: Callable[[str], None]) -> tuple[list[str], int]:
        """Файлы и папки, которые человек принёс сам. Возвращает ключи звуков и сколько файлов не подошло."""
        self._begin(stopped, told)
        files, inside, bad = [], [], 0
        with _in_background():
            for path in paths:
                if os.path.isdir(path):
                    told(path)
                    found = [one for one in walk(path, KINDS, stopped=stopped) if self._keep(one)]
                    if found:
                        self._shelf.add_folder(path)
                    inside += found
                elif (one := single(path)) and self._keep(one, again=True):
                    files.append(one)
                else:
                    LOG.info("Не звук: %s", path)
                    bad += 1
            self.sort_out()  # папка, которую выбрал человек, своя, даже если лежит внутри чужой
        keys = [self._shelf.bring(one.path, one in files) for one in (*files, *inside)]
        self._shelf.save()
        return keys, bad

    def _keep(self, found: Found, again: bool = False) -> bool:
        """Есть ли звук на полке, а если нет, кладёт. again: проверить ещё раз то, что в прошлый раз не открылось."""
        if self._shelf.known(found) and (self._shelf.has(found.path) or not again):
            return self._shelf.has(found.path)
        self._told("")
        return self._shelf.add(found, self._length(found.path))

    def _look(self, folder: str, kinds: Iterable[str], skip: Iterable[str], own: bool = True) -> None:
        self._told(folder)
        for one in walk(folder, kinds, skip, self._stopped, own):
            self._take(one)
            if self._stopped():
                return

    def _length(self, path: str) -> float:
        """Сколько секунд длится. 0: Windows не смогла открыть."""
        try:
            return self._measure(path)
        except OSError as exc:
            if type(exc).__name__ == "NoCodecs":
                raise
            return 0.0

    def _take(self, found: Found) -> None:
        if self._shelf.known(found):
            return
        if self._shelf.add(found, self._length(found.path), self._judge.owner(found.path) or "", added=self._now):
            self.fresh += 1
            self._told("")
        if not self._anywhere():
            time.sleep(BREATH)


@contextmanager
def _in_background() -> Iterator[None]:
    """Диск сначала остальным: человек может в это время играть или смотреть видео.

    С процессором так нельзя. Python пускает свои потоки по одному, и ленивый, пока ждёт свободного ядра,
    держит остальных: на занятом компьютере окно замирало почти на пять секунд.
    """
    if not winapi.WINDOWS:
        yield
        return
    thread, usual = ctypes.c_void_p(winapi.kernel32.GetCurrentThread()), ctypes.c_ulong(2)
    winapi.ntdll.NtQueryInformationThread(thread, DISK_TURN, ctypes.byref(usual), 4, None)
    winapi.ntdll.NtSetInformationThread(thread, DISK_TURN, ctypes.byref(ctypes.c_ulong(0)), 4)
    try:
        yield
    finally:
        winapi.ntdll.NtSetInformationThread(thread, DISK_TURN, ctypes.byref(usual), 4)


def title(path: str) -> str:
    """Имя файла по-человечески: без расширения и подчёркиваний."""
    name = os.path.splitext(re.split(r"[\\/]", path)[-1])[0]
    return re.sub(r"\s+", " ", name.replace("_", " ")).strip() or name
