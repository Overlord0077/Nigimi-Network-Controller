"""Живая проба камеры: Nigimi сама снимает подставную GTA и рабочий стол, а нажимаем мы то же, что и человек.

Запускает её test_cam.py отдельным процессом: filming.py <папка>. Кладёт туда видео, снимки экрана и result.json.
"""

import json
import os
import sys
import time
from pathlib import Path

from hands import bring, children, disguise, point, press, strike, until, wait, window_of, yellow

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
os.environ["NIGIMI_DATA"] = str(out / "data")

CTRL, ALT, F9, F10 = 0x11, 0x12, 0x78, 0x79
FILMS = out / "Мои видео"
CONFIG = {"welcome_done": True, "language": "ru", "check_updates": False, "mini_visible": True, "strip_auto": False, "strip_spot": "b",
          "strip_items": ["fps", "ping", "cpu"], "video_folder": str(FILMS), "video_mode": "proof", "video_proof": "middle"}


def find(item, kind: str):
    """Видимый элемент окна по имени его типа."""
    if item.metaObject().className().startswith(kind) and item.isVisible():
        return item
    return next((one for child in item.childItems() if (one := find(child, kind))), None)


def main() -> dict:
    data = Path(os.environ["NIGIMI_DATA"]) / "user"
    data.mkdir(parents=True, exist_ok=True)
    (data / "config.json").write_text(json.dumps(CONFIG), encoding="utf-8")

    from PySide6.QtCore import QPointF, QSize

    from nigimi import app
    from nigimi.core import log
    from nigimi.system import games
    from nigimi.ui import frames
    from nigimi.video import camera

    log.setup()
    result: dict = {"about": camera.about()}
    folder = str(out / "Grand Theft Auto V").lower()
    games.library = lambda: [games.Game("Grand Theft Auto V", folder, "steam")]
    program = app.Program(["--tray"])
    program.start()
    video, screen, said, warnings = program.video, program.qt.primaryScreen(), [], []
    video.toast.connect(lambda kind, text: said.append([kind, text]))

    def lamp() -> tuple[int, int, int, int]:
        """Где на экране камера мини-панели."""
        item, ratio = find(program.mini.contentItem(), "MiniCam"), program.mini.devicePixelRatio()
        corner = item.mapToScene(QPointF(0, 0))
        return (round((program.mini.x() + corner.x()) * ratio), round((program.mini.y() + corner.y()) * ratio),
                round(item.width() * ratio), round(item.height() * ratio))

    def green() -> int:
        """Сколько в ней зелёных точек."""
        shot = screen.grabWindow(0, *lamp()).toImage()
        tones = [shot.pixelColor(x, y) for x in range(shot.width()) for y in range(shot.height())]
        return sum(tone.green() - max(tone.red(), tone.blue()) > 60 for tone in tones)

    def click_lamp() -> None:
        left, top, wide, tall = lamp()
        point(left + wide // 2, top + tall // 2)
        wait(0.2)
        press(2)
        press(4)

    def newest(before: set[Path]) -> str:
        """Какой файл появился."""
        new = sorted(set(FILMS.glob("*.mp4")) - before, key=lambda path: path.stat().st_mtime)
        return str(new[-1]) if new else ""

    def film(name: str, turn, seconds: float) -> None:
        """Начинает съёмку, ждёт и заканчивает. turn: чем человек её включает и выключает."""
        before, grey, began = set(FILMS.glob("*.mp4")), green(), time.monotonic()
        turn()
        note = {"started": until(lambda: video.state == "film", 15), "after": round(time.monotonic() - began, 1), "goal": dict(video.goal)}
        wait(seconds / 2)
        shot = screen.grabWindow(0).toImage()
        shot.save(str(out / f"{name}.png"))
        note |= {"live": video.live, "skipped": video.skipped, "black": video.black, "green": [grey, green()], "yellow": yellow(shot)}
        wait(seconds / 2)
        turn()
        note["stopped"] = until(lambda: video.state in ("off", "keep"), 15)
        wait(0.5)
        result[name] = note | {"path": newest(before), "green_after": green()}

    try:
        point(960, 700)
        wait(3)
        game = disguise(out, "GTA5.exe", str(HERE / "fake_film.py"))
        result["game_found"] = until(lambda: window_of(game.pid) and program.game.current, 30)
        result["in_front"] = bring(window_of(game.pid))
        wait(6)

        # клавиша начинает и заканчивает прямо поверх игры, хотя игра чужие клавиши запретила
        film("game", lambda: strike(CTRL, ALT, F9), 9)

        # последние минуты: съёмку никто не начинал, а нажали, когда всё уже случилось
        video.tune("keep", True)
        result["keeping"] = until(lambda: video.state == "keep", 15)
        wait(8)
        before = set(FILMS.glob("*.mp4"))
        strike(CTRL, ALT, F10)
        until(lambda: newest(before), 10)
        wait(1)
        result["last"] = {"path": newest(before), "kept": round(video.kept, 1), "state": video.state, "green": green()}
        result["memory"] = len(list(data.glob("last-*.tmp")))
        video.tune("keep", False)
        result["forgotten"] = until(lambda: not list(data.glob("last-*.tmp")), 12)

        # выбор, что снимать: у каждой карточки живая картинка
        video.pick(True)
        cards = lambda: video.screens.rows() + video.apps.rows()[1:]  # noqa: E731
        until(lambda: len(cards()) > 1 and all(one["shot"] or one["asleep"] for one in cards()), 12)
        result["apps"], result["screens"] = video.apps.rows(), video.screens.rows()
        for key, shot in video.album.pictures.items():
            shot.save(str(out / f"pick-{key}.png"))
        video.choose(video.screens.rows()[0]["key"])
        video.pick(False)
        for key, value in ("mode", "normal"), ("height", 720), ("fps", 30):
            video.tune(key, value)
        film("screen", video.toggle, 7)

        # игру закрыли: на рабочем столе щёлкаем по камере в мини-панели
        video.choose("auto")
        game.kill()
        result["closed"] = until(lambda: not program.game.current and not program.game.active and not program.game._busy, 20)
        wait(1.5)
        film("desk", click_lamp, 4)

        # страница: что видно, что слышно, что снято
        program.app.open("video", "film")
        program.show()
        program.engine.warnings.connect(lambda items: warnings.extend(item.toString() for item in items))
        result["view"] = until(lambda: video.view, 12)
        wait(2)
        for tab in ("film", "list", "setup"):
            program.app.open("video", tab)
            wait(2.5)
            program.window.grabWindow().save(str(out / f"page-{tab}.png"))
        result["asleep"] = until(lambda: video._shoot is None, 10)  # картинку больше не смотрят, и камера закрылась
        result["films"], result["shots"], shots = video.list.rows(), {}, frames.FilmShots()
        for row in result["films"]:
            small = shots.requestImage(row["shot"].removeprefix("image://film/"), QSize(), QSize(320, 180))
            tones = [small.pixelColor(x, y).lightness() for x in range(10, small.width() - 10, 20)
                     for y in range(10, small.height() - 10, 20)]
            small.save(str(out / f"film-{len(result['shots'])}.png"))
            result["shots"][row["key"]] = [small.width(), small.height(), min(tones, default=0), max(tones, default=0)]

        # Нигими закрыли посреди съёмки: видео всё равно целое
        before = set(FILMS.glob("*.mp4"))
        video.toggle()
        until(lambda: video.state == "film", 15)
        wait(4)
    finally:
        result["said"], result["warnings"] = said, warnings
        program.finish()
    result["quit"] = {"path": newest(before)}
    return result


try:
    answer = main()
finally:
    for child in children:
        child.kill()
(out / "result.json").write_text(json.dumps(answer, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
