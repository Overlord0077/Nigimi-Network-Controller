"""Живая проба без жёлтой рамки: Windows не разрешила её прятать, как всегда бывает в Windows 10.

Запускает её test_cam.py: framing.py <папка>. Игру снимаем во весь экран, потом поверх неё открываем другое окно и возвращаемся.
Последней строкой печатает, каким способом камера смотрела и сколько жёлтых точек было на экране.
"""

import json
import sys
from pathlib import Path

from hands import bring, children, disguise, until, wait, window_of, yellow
from PySide6.QtGui import QColor, QGuiApplication, QRasterWindow

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from nigimi.video.camera import Camera, Plan, about


def main(out: Path) -> dict:
    app = QGuiApplication(sys.argv)
    screen, news = app.primaryScreen(), []
    result: dict = {"about": about(), "path": str(out / "рамка.mp4")}
    ways = lambda: [rest for what, rest in news if what == "way"]  # noqa: E731

    def note(name: str) -> None:
        shot = screen.grabWindow(0).toImage()
        shot.save(str(out / f"frame-{name}.png"))
        result[name] = {"way": ways()[-1], "yellow": yellow(shot)}

    game = disguise(out, "GTA5.exe", str(HERE / "fake_film.py"))
    assert until(lambda: window_of(game.pid), 30)
    window = window_of(game.pid)
    assert bring(window)
    wait(2)
    camera = Camera(Plan(window=window, game=True, program=game.pid, height=720, fps=30, levels=(1.0, 0.0, 0.0, 0.0)),
                    lambda what, rest, _data: news.append((what, rest)))
    camera.open()
    try:
        assert until(ways, 20), news
        camera.start(result["path"])
        wait(3)
        note("front")
        chat = QRasterWindow()  # Discord поверх игры
        chat.setGeometry(500, 300, 800, 500)
        chat.setTitle("Чат")
        chat.show()
        assert bring(int(chat.winId()))
        until(lambda: ways()[-1] == "window", 8)
        wait(1.5)
        note("behind")
        chat.close()
        assert bring(window)
        until(lambda: ways()[-1] == "screen", 8)
        wait(1.5)
        note("again")
        camera.stop()
        assert until(lambda: any(what == "done" for what, _rest in news), 15), news
    finally:
        camera.close()
    result["news"] = [f"{what} {rest}" for what, rest in news if what not in ("beat", "loud")]
    return result


try:
    answer = main(Path(sys.argv[1]).resolve())
finally:
    for child in children:
        child.kill()
print(json.dumps(answer, ensure_ascii=True))
