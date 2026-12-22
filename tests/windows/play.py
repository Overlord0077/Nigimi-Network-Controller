"""Живая проба: мини-панель на рабочем столе, в настройках и в подставной GTA, рядом с которой живёт её лаунчер.

Запускает её test_screen.py отдельным процессом: play.py <папка>. Кладёт туда снимки экрана и result.json.
"""

import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes as w
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
os.environ["NIGIMI_DATA"] = str(out / "data")
user32 = ctypes.windll.user32
user32.GetForegroundWindow.restype = w.HWND
children: list[subprocess.Popen] = []


def disguise(name: str, *args: str) -> subprocess.Popen:
    """Копия python.exe под чужим именем, в той же папке, что и игра."""
    home = Path(sys.base_prefix)
    folder = out / "Grand Theft Auto V"
    folder.mkdir(exist_ok=True)
    for dll in home.glob("*.dll"):
        if not (folder / dll.name).exists():
            shutil.copy(dll, folder)
    exe = folder / name
    if not exe.exists():
        shutil.copy(home / "python.exe", exe)
    child = subprocess.Popen([str(exe), *args], env={**os.environ, "PYTHONHOME": str(home)}, creationflags=0x08000000)
    children.append(child)
    return child


def window_of(pid: int) -> int:
    found = []
    kind = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    def note(window, _data) -> int:
        owner = w.DWORD()
        user32.GetWindowThreadProcessId(w.HWND(window), ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(w.HWND(window)):
            found.append(window)
        return 1

    user32.EnumWindows(kind(note), 0)
    return found[0] if found else 0


def bring(window: int) -> bool:
    """Выводит окно вперёд, как если бы по нему щёлкнул человек."""
    for _ in range(20):
        user32.keybd_event(0x12, 0, 0, 0)
        user32.SetForegroundWindow(w.HWND(window))
        user32.keybd_event(0x12, 0, 2, 0)
        wait(0.2)
        if user32.GetForegroundWindow() == window:
            return True
    return False


def point(x: int, y: int) -> None:
    """Ведёт мышь, как рука: от одной перестановки стрелка на сервере без мыши не появляется."""
    user32.SetCursorPos(x - 2, y)
    user32.mouse_event(1, 2, 0, 0, 0)


def press(what: int) -> None:
    """2 и 4: левая кнопка вниз и вверх, 8 и 16: правая."""
    user32.mouse_event(what, 0, 0, 0, 0)
    wait(0.15)


def carry(start: tuple[int, int], by: tuple[int, int]) -> None:
    """Берёт мышью и тащит, как человек: по чуть-чуть."""
    point(*start)
    wait(0.3)
    press(2)
    for step in range(1, 21):
        point(start[0] + by[0] * step // 20, start[1] + by[1] * step // 20)
        wait(0.03)
    wait(0.2)
    press(4)


def under(x: int, y: int) -> int:
    """Окно, которое получит щелчок в этой точке."""
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [w.POINT], w.HWND
    return user32.WindowFromPoint(w.POINT(x, y))


def wait(seconds: float) -> None:
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


# так панель настроил живой человек в версии 3.1.0-beta.2: выбрал строку слева сверху, а на столе видел другую панель
OLD = {"welcome_done": True, "language": "ru", "theme": "crimson", "check_updates": False, "mini_visible": True,
       "mini_pos": [535, 12], "mini_opacity": 0.69, "mini_game": "strip", "strip_auto": False, "strip_spot": "tl", "strip_spots": {},
       "strip_items": ["fps", "low", "ping", "gpu", "cpu", "ram"], "strip_fps": "game", "strip_column": False, "strip_scale": 0.95,
       "strip_back": 0.36}


def main() -> dict:
    data = Path(os.environ["NIGIMI_DATA"]) / "user"
    data.mkdir(parents=True, exist_ok=True)
    (data / "config.json").write_text(json.dumps(OLD), encoding="utf-8")

    from nigimi import app
    from nigimi.system import games, screen

    folder = str(out / "Grand Theft Auto V").lower()
    games.library = lambda: [games.Game("Grand Theft Auto V", folder, "steam")]
    program = app.Program(["--tray"])
    program.start()
    result: dict = {}

    def state(name: str) -> list[int]:
        """Что сейчас на экране: и по словам программы, и по словам Windows."""
        window, box = program.mini, None
        if window is not None and window.isVisible():
            box = list(screen.area_of(int(window.winId())))
        current, style = program.game.current, program.overlay.style
        result[name] = {"game": current and [current[0], Path(current[1]).name, current[2]], "box": box, "kind": style.kind,
                        "place": str(style.place), "fps": round(program.stats._frames.fps), "active": program.game.active,
                        "shy": program.overlay.shy, "editing": program.overlay.editing, "where": program.overlay.where,
                        "takes_mouse": bool(box) and under((box[0] + box[2]) // 2, (box[1] + box[3]) // 2) == int(window.winId())}
        program.qt.primaryScreen().grabWindow(0).save(str(out / f"{name}.png"))
        return box or [0, 0, 0, 0]

    def middle(box: list[int]) -> tuple[int, int]:
        return (box[0] + box[2]) // 2, (box[1] + box[3]) // 2

    try:
        point(900, 700)
        wait(4)
        area = program.qt.primaryScreen().geometry()
        result["screen"] = [area.width(), area.height(), program.qt.primaryScreen().devicePixelRatio()]
        at = middle(state("desktop"))
        point(*at)
        wait(0.3)
        press(8)
        press(16)
        wait(1.2)  # за это время панель два раза возвращает себя на место
        menu = program.tray._menu
        result["menu"] = {"opened": menu.isVisible(), "whole": under(at[0] + 12, at[1] + 10) == int(menu.winId())}
        program.qt.primaryScreen().grabWindow(0).save(str(out / "menu.png"))
        point(900, 700)
        press(2)
        press(4)
        wait(0.4)
        result["menu"]["closed"] = not menu.isVisible()

        program.app.open("settings", "mini")
        program.show()
        wait(1)
        result["opened"] = bring(int(program.window.winId()))
        wait(1.5)
        state("setting_up")
        program.overlay.tune("look", "card")
        wait(1)
        state("card")
        program.overlay.tune("look", "row")
        program.hide()
        wait(0.8)
        carry(middle(state("closed_settings")), (420, 260))
        point(900, 700)
        wait(0.8)
        state("dragged")

        game = disguise("GTA5.exe", str(HERE / "fake_game.py"))
        launcher = disguise("PlayGTAV.exe", "-c", "import time; time.sleep(600)")
        while launcher.pid < game.pid and len(children) < 200:  # номера раздаёт Windows, а нужен случай, когда лаунчер старше
            launcher = disguise("PlayGTAV.exe", "-c", "import time; time.sleep(600)")
        result["pids"] = {"game": game.pid, "launcher": launcher.pid}
        for _ in range(60):
            wait(0.5)
            if window_of(game.pid) and program.game.current:
                break
        result["brought"] = bring(window_of(game.pid))
        wait(9)  # счётчику кадров нужно несколько секунд
        point(*middle(state("in_game")))
        wait(0.8)
        state("mouse_near")
        point(900, 700)
        program.overlay.setAuto(True)
        wait(0.8)
        state("auto")
        game.kill()
        for _ in range(30):
            wait(0.5)
            if not program.game.current and not program.game.active and not program.game._busy:
                break
        wait(1)
        state("closed_game")
    finally:
        program.finish()
    return result


try:
    answer = main()
finally:
    for child in children:
        child.kill()
(out / "result.json").write_text(json.dumps(answer, ensure_ascii=False, indent=1), encoding="utf-8")
