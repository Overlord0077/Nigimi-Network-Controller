"""Живая проба: подставная GTA, рядом её лаунчер с бóльшим номером процесса и настоящая Nigimi поверх них.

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


def wait(seconds: float) -> None:
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def main() -> dict:
    from nigimi import app
    from nigimi.system import games, screen

    game = disguise("GTA5.exe", str(HERE / "fake_game.py"))
    launcher = disguise("PlayGTAV.exe", "-c", "import time; time.sleep(600)")
    while launcher.pid < game.pid and len(children) < 200:  # номера раздаёт Windows, а нам нужен случай, когда лаунчер старше
        launcher = disguise("PlayGTAV.exe", "-c", "import time; time.sleep(600)")
    folder = str(out / "Grand Theft Auto V").lower()
    games.library = lambda: [games.Game("Grand Theft Auto V", folder, "steam")]

    program = app.Program(["--tray"])
    for key, value in {"welcome_done": True, "language": "ru", "theme": "crimson", "mini_visible": True, "check_updates": False,
                       "strip_spot": "tl", "strip_column": True, "strip_scale": 0.8}.items():  # так полоску накрутил живой человек
        program.config[key] = value
    program.lang.use("ru")
    program.start()
    result: dict = {"pids": {"game": game.pid, "launcher": launcher.pid}}

    def state(name: str) -> None:
        """Что сейчас на экране: и по словам программы, и по словам Windows."""
        seen = {}
        for key, window in (("strip", program.strip), ("panel", program.mini)):
            if window is not None and window.isVisible():
                area = w.RECT()
                user32.GetWindowRect(w.HWND(int(window.winId())), ctypes.byref(area))
                seen[key] = [area.left, area.top, area.right, area.bottom]
        current = program.game.current
        result[name] = {"game": current and [current[0], Path(current[1]).name, current[2]], "mode": program.overlay.mode, "seen": seen,
                        "fps": round(program.stats._frames.fps), "active": program.game.active,
                        "shy": getattr(program.overlay, "shy", None), "editing": getattr(program.overlay, "editing", None),
                        "cursor": cursor(), "front": user32.GetForegroundWindow() == window_of(game.pid)}
        program.qt.primaryScreen().grabWindow(0).save(str(out / f"{name}.png"))

    def cursor() -> list[int]:
        info = screen.CURSORINFO()
        info.cbSize = ctypes.sizeof(info)
        user32.GetCursorInfo(ctypes.byref(info))
        return [info.flags, info.ptScreenPos.x, info.ptScreenPos.y]

    try:
        point(900, 700)
        for _ in range(60):
            wait(0.5)
            if window_of(game.pid) and program.game.current:
                break
        result["brought"] = bring(window_of(game.pid))
        wait(9)  # счётчику кадров нужно несколько секунд
        area = program.qt.primaryScreen().geometry()
        result["screen"] = [area.width(), area.height(), program.qt.primaryScreen().devicePixelRatio()]
        state("in_game")
        if "--short" in sys.argv:
            return result
        left, top, right, bottom = result["in_game"]["seen"].get("strip", [0, 0, 0, 0])
        point((left + right) // 2, (top + bottom) // 2)
        wait(0.8)
        state("mouse_near")
        point(900, 700)

        program.app.open("settings", "mini")
        program.show()
        wait(1)
        result["opened"] = bring(int(program.window.winId()))
        wait(1.5)
        state("setting_up")
        program.overlay.tune("spot", "bl")
        wait(0.8)
        state("moved")
        program.overlay.setAuto(True)
        program.app.open("dashboard", "")
        wait(1.5)
        state("elsewhere")
        program.hide()
        wait(0.5)
        bring(window_of(game.pid))
        wait(1.5)
        state("back")
        game.kill()
        for _ in range(30):
            wait(0.5)
            if not program.game.current and not program.game.active and not program.game._busy:
                break
        wait(1)
        state("closed")
    finally:
        program.finish()
    return result


try:
    answer = main()
finally:
    for child in children:
        child.kill()
(out / "result.json").write_text(json.dumps(answer, ensure_ascii=False, indent=1), encoding="utf-8")
