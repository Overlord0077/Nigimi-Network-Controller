"""Камера на настоящей Windows: Nigimi сняла подставную игру, экран и рабочий стол, а здесь видео разбирают по кадрам.

Ей, как и саундпаду, нужен звук, которого у сервера нет: без NIGIMI_SOUND эти проверки пропускаются.
"""

import array
import cmath
import itertools
import json
import math
import os
import subprocess
import sys
import time
import winreg
from pathlib import Path

import imageio_ffmpeg
import psutil
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mixing

from nigimi.video import films, modes

pytestmark = pytest.mark.skipif("NIGIMI_SOUND" not in os.environ, reason="нет поддельного микрофона")
COLORS = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (0, 255, 255), (255, 0, 255), (128, 128, 128), (255, 255, 255)]


def read(path, *words):
    """Расшифровывает видео чужой программой, не той, что его сжимала."""
    done = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error", "-i", str(path), *words, "-"],
                          capture_output=True, timeout=120)
    assert not done.stderr, done.stderr.decode("utf-8", "replace")[:600]
    return done.stdout


def sound_of(path):
    return array.array("h", read(path, "-vn", "-ac", "1", "-ar", "48000", "-f", "s16le"))


class Film:
    """Разобранное видео: часы на каждом кадре, вспышки и писк."""

    def __init__(self, path, fps):
        self.path, self.fps, self.bytes = path, fps, os.path.getsize(path)
        self.clock = [sum(1 << bit for bit, light in enumerate(row) if light > 128) for row in self.rows(5, 20)]
        self.length = len(self.clock) / fps
        lit = [row[0] > 128 for row in self.rows(6, 1)]
        self.flashes = [at / fps for at, (before, now) in enumerate(itertools.pairwise(lit), start=1) if now and not before]
        sound = sound_of(path)
        self.sound = len(sound) / 48000
        loud = [at / 100 for at in range(len(sound) // 480) if max(map(abs, sound[at * 480:at * 480 + 480])) > 1500]
        self.beeps = [now for before, now in itertools.pairwise([-1.0, *loud]) if now - before > 0.5]

    def rows(self, row, cells):
        """Яркость клеток одной полоски на каждом кадре."""
        raw = read(self.path, "-vf", f"crop=iw:ih/12:0:ih*{row}/12,scale={cells}:1:flags=area,format=gray", "-f", "rawvideo",
                   "-fps_mode", "cfr", "-r", str(self.fps))
        return [raw[at:at + cells] for at in range(0, len(raw), cells)]

    def tiles(self, at):
        """Цвета плиток, усреднённые, чтобы не мешали края."""
        # сначала цвета, потом размер: иначе на восемь точек придётся всего четыре цвета
        raw = read(self.path, "-ss", str(at), "-frames:v", "1", "-vf", "crop=iw:ih/12:0:ih*7/24,format=rgb24,scale=8:1:flags=area",
                   "-f", "rawvideo")
        return [tuple(raw[at:at + 3]) for at in range(0, 24, 3)]

    def wrong(self, at):
        """Самая большая ошибка цвета, из 255."""
        return max(abs(ours - real) for ours, real in zip(itertools.chain(*self.tiles(at)), itertools.chain(*COLORS)))

    def drift(self):
        """Насколько часы на видео ушли от настоящего времени, в долях 1/60 секунды. Заминки слабого сервера не в счёт."""
        late = sorted(now - at * 60 / self.fps for at, now in enumerate(self.clock))
        cut = len(late) // 10
        return late[-cut - 1] - late[cut]

    def apart(self):
        """Насколько звук разъехался с картинкой, секунды."""
        pairs = [min((beep - flash for beep in self.beeps), key=abs) for flash in self.flashes if 0.3 < flash < self.length - 0.3]
        return max(pairs, key=abs)

    def words(self):
        return (f"{self.length:.1f} с, {self.bytes / 1024:.0f} КБ, часы ушли на {self.drift():.1f}/60 с, "
                f"вспышки {[round(at, 2) for at in self.flashes]}, писк {self.beeps}, "
                f"новых кадров {len(set(self.clock)) / self.length:.0f} в секунду")


def permit(answer):
    """Можно ли программам прятать жёлтую рамку. В параметрах Windows 11 это «Границы снимков экрана»."""
    path = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\graphicsCaptureWithoutBorder"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for one in (path, path + r"\NonPackaged"):
            with winreg.CreateKeyEx(root, one, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, "Value", 0, winreg.REG_SZ, answer)


@pytest.fixture(scope="module")
def day(tmp_path_factory):
    permit("Allow")  # на домашней Windows 11 так и есть, а у сервера нет
    folder = Path(os.environ.get("NIGIMI_SHOTS") or tmp_path_factory.mktemp("film")).resolve()
    done = subprocess.run([sys.executable, str(HERE / "filming.py"), str(folder)], capture_output=True, text=True, timeout=300)
    print(done.stdout, done.stderr)
    assert (folder / "result.json").exists()
    print(json.dumps(answer := json.loads((folder / "result.json").read_text(encoding="utf-8")), ensure_ascii=False, indent=1))
    return answer


def judge(film, seconds):
    """Видео нужной длины, идёт ровно, звук вместе с картинкой."""
    assert seconds - 1 <= film.length <= seconds + 3 and abs(film.sound - film.length) < 0.3
    assert all(now >= before for before, now in itertools.pairwise(film.clock)), "кадры перепутались"
    assert film.wrong(0) < 40, f"первый кадр: {film.tiles(0)}"  # он же картинка видео в Discord
    assert film.drift() < 14
    assert film.flashes and film.beeps and abs(film.apart()) < 0.12


def test_hotkey_films_the_game(day, report):
    """Клавиша сработала поверх игры, которая чужие клавиши запретила. Видео чёткое, цвета те же, вес не больше обещанного."""
    seen = day["game"]
    assert day["game_found"] and day["in_front"] and seen["started"] and seen["stopped"] and seen["path"]
    assert seen["goal"]["kind"] == "game" and seen["goal"]["name"] == "GTA V" and not seen["black"]
    assert Path(seen["path"]).name.startswith("Откат GTA V 20")
    film = Film(seen["path"], 60)
    report(f"игра клавишей, «Откат» 720p: {film.words()}, камера проснулась за {seen['after']} с")
    judge(film, 9)
    report(f"цвета: {film.tiles(3)}, самая большая ошибка {film.wrong(3)} из 255")
    assert film.wrong(3) <= 12
    assert film.bytes < modes.proof("middle", (1920, 1080)).minute * film.length / 60 * 1.1


def test_last_minutes_are_saved(day, report):
    """Никто ничего не начинал, а прошедшие секунды всё равно есть. Когда их больше не помнят, на диске пусто."""
    assert day["keeping"] and day["memory"] == 1 and day["forgotten"]
    film = Film(day["last"]["path"], 60)
    report(f"последние минуты: {film.words()}")
    judge(film, 8)


def test_picker_shows_live_pictures(day):
    apps, screens = day["apps"], day["screens"]
    assert apps[0]["key"] == "auto" and apps[0]["name"] and apps[0]["note"] == "GTA V"
    game = next(row for row in apps[1:] if row["note"] == "Подставная игра")
    assert game["shot"] and screens[0]["shot"] and screens[0]["note"] == "1920×1080"


def test_whole_screen(day, report):
    seen = day["screen"]
    assert seen["started"] and seen["stopped"] and seen["goal"]["kind"] == "screen"
    film = Film(seen["path"], 30)
    report(f"экран 720p30: {film.words()}")
    judge(film, 7)


def test_camera_in_the_mini_panel(day, report):
    """Зелёная, пока снимает, и серая, когда нет. На рабочем столе по ней щёлкают, в игре она просто горит."""
    for name in ("game", "screen", "desk"):
        (before, during), after = day[name]["green"], day[name]["green_after"]
        report(f"камера в мини-панели, {name}: зелёных точек {before}, {during}, {after}")
        assert before == after == 0 and during > 20, name
    assert day["closed"] and day["desk"]["started"] and day["desk"]["stopped"] and os.path.getsize(day["desk"]["path"]) > 10_000


def test_no_yellow_border(day, report):
    """Windows обводит то, что снимают, жёлтой рамкой. С Windows 11 её можно убрать."""
    report(f"жёлтых точек у края экрана: {day['game']['yellow']}, камера о себе: {day['about']}")
    assert day["about"]["border"] == "0" and not day["game"]["yellow"]


def test_no_yellow_border_without_permission(tmp_path, report):
    """Прятать рамку нельзя: игру во весь экран снимаем с экрана. Открыли поверх чат, и в видео всё равно игра, а не чат."""
    folder = Path(os.environ.get("NIGIMI_SHOTS") or tmp_path).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    permit("Deny")
    try:
        done = subprocess.run([sys.executable, str(HERE / "framing.py"), str(folder)], capture_output=True, text=True, timeout=120)
    finally:
        permit("Allow")
    assert not done.returncode, done.stdout + done.stderr
    seen = json.loads(done.stdout.splitlines()[-1])
    film = Film(seen["path"], 30)
    report(f"без разрешения: впереди {seen['front']}, под чатом {seen['behind']}, снова впереди {seen['again']}; {film.words()}")
    report(f"камера: {seen['news']}")
    assert seen["about"]["border"] == "1"
    assert [seen[name]["way"] for name in ("front", "behind", "again")] == ["screen", "window", "screen"]
    assert not seen["front"]["yellow"] and not seen["again"]["yellow"]
    assert all(now >= before for before, now in itertools.pairwise(film.clock)), "кадры перепутались"
    assert all(film.wrong(at) < 40 for at in range(0, int(film.length), 1)), "в видео попал чат"
    pauses = [len(list(group)) / film.fps for _clock, group in itertools.groupby(film.clock)]
    assert max(pauses) < 2.5, f"картинка стояла {max(pauses):.1f} с"


def test_page_and_list(day, report):
    report(f"сказано: {day['said']}, картинки видео: {day['shots']}")
    assert day["view"] and day["asleep"] and not day["warnings"]
    assert len(day["films"]) == 4 and all(row["length"] > 2 and row["bytes"] for row in day["films"])
    assert all(light - dark > 60 for _wide, _tall, dark, light in list(day["shots"].values())[1:])  # первое снято на пустом столе


def test_quit_does_not_spoil_the_film(day, report):
    """Нигими закрыли посреди съёмки: видео дописано, лишних программ и файлов не осталось."""
    path = day["quit"]["path"]
    frames = len(read(path, "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "gray", "-fps_mode", "passthrough"))
    report(f"закрыли посреди съёмки: {films.length(path):.1f} с, кадров {frames}")
    assert films.length(path) > 3 and frames > 10
    assert not [one.pid for one in psutil.process_iter(["name"]) if one.info["name"] == "nigimi_cam.exe"]


# --- звук ----------------------------------------------------------------------------------------

SING = "import sys, time, winsound as w; w.PlaySound(sys.argv[1], w.SND_FILENAME | w.SND_ASYNC | w.SND_LOOP); time.sleep(600)"


def strength(sound, hertz):
    """Насколько громко звучит нота: 1 значит так же, как её играли."""
    turn = -2j * math.pi * hertz / 48000
    return 2 * abs(sum(value * cmath.exp(turn * n) for n, value in enumerate(sound))) / len(sound) / mixing.LEVEL


def test_every_slider_moves_only_its_own_sound(tmp_path, report):
    """У каждого звука своя нота, и по готовому видео слышно, кто куда попал. Звуки самой Nigimi в видео не нужны."""
    singers = [subprocess.Popen([sys.executable, "-c", SING, mixing.note_file(tmp_path, name)]) for name in ("game", "desk")]
    try:
        time.sleep(2)
        done = subprocess.run([sys.executable, str(HERE / "mixing.py"), str(tmp_path), str(singers[0].pid)], capture_output=True,
                              text=True, timeout=90)
    finally:
        for one in singers:
            one.kill()
    assert not done.returncode, done.stdout + done.stderr
    sound, table = sound_of(tmp_path / "звук.mp4"), []
    for turn, mark in zip(mixing.TURNS, json.loads(done.stdout.splitlines()[-1])):
        piece = sound[int((mark + 1) * 48000):int((mark + 1.5) * 48000)]
        table.append({name: round(strength(piece, hertz), 2) for name, hertz in mixing.NOTES.items()})
        report(f"ползунки {turn or 'все на месте'}: {table[-1]}")
    for turn, row in zip(mixing.TURNS, table):
        assert row.pop("nigimi") < 0.03
        assert all(abs(level - turn.get(name, 1)) < 0.15 for name, level in row.items()), (turn, row)
