"""Проверка собранной программы: Nigimi.exe --selftest <папка>.

Запускает всё по-настоящему, снимает страницы и пишет result.json. Ничего после себя не оставляет.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import traceback
from pathlib import Path

from . import __version__
from .core import paths
from .system import winapi

PAGES = ("dashboard", "game:mode", "game:lag", "game:lists", "sounds:list", "sounds:setup",
         "video:film", "video:list", "video:setup", "profiles", "pc:parts", "check",
         "check:memory", "network:programs", "network:link", "network:dns", "tweaks", "files:clean", "files:disk",
         "files:games", "tools:tools", "tools:startup", "rollback", "settings:main", "settings:look",
         "settings:mini", "settings:keys")
SLOW = ("game", "sounds", "video", "network", "files", "tools", "profiles", "check:memory")  # этим нужно время собрать данные


class Report:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.data: dict = {"version": __version__, "frozen": paths.FROZEN, "admin": winapi.is_admin(), "checks": {}}

    def check(self, name: str, job) -> None:
        started = time.monotonic()
        try:
            result, ok = job(), True
        except Exception:  # noqa: BLE001
            result, ok = traceback.format_exc().strip().splitlines()[-6:], False
        self.data["checks"][name] = {"ok": ok, "result": result, "seconds": round(time.monotonic() - started, 2)}
        self.save()

    def save(self) -> None:
        text = json.dumps(self.data, ensure_ascii=False, indent=1, default=str)
        (self.folder / "result.json").write_text(text, encoding="utf-8")

    @property
    def failed(self) -> int:
        return sum(not check["ok"] for check in self.data["checks"].values())


def _need(value, text: str):
    if not value:
        raise AssertionError(text)
    return value


def _network() -> dict:
    """Сетевой помощник из собранной программы: глушилка, драйвер лимита, выход без следов."""
    from .net.client import EngineClient

    folder = Path(tempfile.mkdtemp(prefix="nigimi-"))
    target = folder / "проверка.exe"
    shutil.copy(winapi.system_exe("curl.exe"), target)
    client = EngineClient(lambda _message: None)
    try:
        muted = client.apply([{"path": str(target), "mute": True, "down": 0, "up": 0}])
        _need(muted["muted"] and not muted["errors"], f"глушилка: {muted}")
        limited = client.apply([{"path": str(target), "mute": False, "down": 300000, "up": 0}])
        _need(limited["driver"] and not limited["errors"], f"лимит: {limited}")
        free = client.apply([])
        _need(not free["driver"], f"драйвер не выгрузился: {free}")
    finally:
        client.close()
        shutil.rmtree(folder, ignore_errors=True)
    return {"muted": len(muted["muted"]), "limited": len(limited["limited"])}


def _trust() -> int:
    """Список подписей Mozilla попал в сборку: по нему обновление узнаёт GitHub."""
    from .system import update

    known = len(update.trust().get_ca_certs())
    _need(known > 100, f"подписей всего {known}")
    return known


def _voice() -> str:
    """Помощник голоса попал в сборку и запускается: без указаний он сразу закрывается с кодом 1."""
    from .sound import voice

    code = subprocess.run([str(paths.bin_dir() / voice.PROGRAM)], timeout=20, check=False).returncode
    _need(code == 1, f"ответил кодом {code}")
    return "запускается"


def _bench() -> str:
    """То же для замеров: без указаний помощник ничего не нагружает и закрывается с кодом 2."""
    from .pc import bench

    code = subprocess.run([str(paths.bin_dir() / bench.PROGRAM)], timeout=20, check=False).returncode
    _need(code == 2, f"ответил кодом {code}")
    return "запускается"


def _camera() -> dict:
    """Камера попала в сборку и знает, чем здесь сжимать видео."""
    from .video import camera

    found = camera.about()
    _need(found.get("windows") == "1" and "card" in found, f"камера ответила: {found}")
    return found


def run(folder: str) -> int:
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QSystemTrayIcon

    from . import app
    from .system import fps

    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    report = Report(out)
    report.check("network", _network)
    report.check("trust", _trust)
    report.check("voice", _voice)
    report.check("bench", _bench)
    report.check("camera", _camera)

    started = time.monotonic()
    program = app.Program(["--selftest"])
    program.config["welcome_done"] = True
    warnings: list[str] = []

    def wait(seconds: float) -> None:
        loop = QEventLoop()
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()

    def window() -> dict:
        program.start()
        program.show()
        program.engine.warnings.connect(lambda items: warnings.extend(item.toString() for item in items))
        wait(3)
        _need(program.window.isVisible(), "окно не показалось")
        context = program.window.rendererInterface().graphicsApi()
        return {"start": round(time.monotonic() - started - 3, 2), "graphics": str(context),
                "tray": QSystemTrayIcon.isSystemTrayAvailable(), "scale": program.window.devicePixelRatio()}

    def pages() -> int:
        for place in PAGES:
            page, _, tab = place.partition(":")
            program.app.open(page, tab)
            wait(2.2 if place.startswith(SLOW) else 1.2)
            _need(program.window.grabWindow().save(str(out / f"{place.replace(':', '-')}.png")), f"снимок {place}")
        return len(PAGES)

    def backdrops() -> dict:
        """Каждый живой фон: шейдер собрался на этой видеокарте и что-то рисует."""
        program.app.page = "rollback"
        names = [path.name.split(".")[0].removeprefix("back_") for path in (paths.package_dir() / "ui" / "shaders").glob("back_*.qsb")]
        before, light = program.config["backdrop"], {}
        for name in names:
            told = len(warnings)
            program.settings.change("backdrop", name)
            wait(1.6)
            picture = program.window.grabWindow()
            _need(picture.save(str(out / f"back-{name}.png")), f"снимок {name}")
            small = picture.scaled(40, 24).copy(0, 12, 40, 12)
            tones = [small.pixelColor(x, y).lightness() for x in range(40) for y in range(12)]
            light[name] = [min(tones), max(tones)]
            _need(len(warnings) == told, f"{name}: {warnings[told:]}")
        program.settings.change("backdrop", before)
        _need(len(names) == 8, f"фонов {len(names)}")
        return light

    def frames() -> dict:
        """Кадры считает тот же код, что и в играх, только на нашем окне."""
        import os

        program.app.page = "dashboard"
        wait(1)
        record = fps.Recorder(os.getpid(), 5)
        wait(6.5)
        found = record.finish()
        _need(found.fps > 5, f"кадры не посчитались: {found}")
        return {"fps": round(found.fps, 1), "low": round(found.low, 1), "count": found.count}

    def live() -> dict:
        """Живой счётчик для полоски: как скоро появляется первая цифра и идёт ли она дальше."""
        import os

        began, first, seen = time.monotonic(), 0.0, []
        meter = fps.Live(os.getpid())
        try:
            while time.monotonic() - began < 9:
                wait(0.5)
                now = meter.read()
                seen.append(round(now.fps, 1))
                if now.fps > 0 and not first:
                    first = round(time.monotonic() - began, 1)
        finally:
            meter.stop()
        _need(first and seen[-1] > 5, f"живой счётчик молчит: {seen}")
        return {"first": first, "fps": seen}

    def checkup() -> list:
        """Проверка компьютера целиком, со страницы."""
        program.app.open("check", "check")
        program.check.run()
        for _ in range(180):
            wait(0.5)
            if program.check._state == "done":
                break
        _need(program.check._state == "done", "проверка не закончилась")
        wait(1)
        program.window.grabWindow().save(str(out / "check-done.png"))
        return [f"{row['level']}: {row['title']} | {row['text']}" for row in program.check._rows.rows()]

    def link() -> dict:
        program.app.open("network", "link")
        program.link.check()
        for _ in range(120):
            wait(0.5)
            if program.link._state["state"] != "running":
                break
        wait(0.6)
        program.window.grabWindow().save(str(out / "link-done.png"))
        return {"state": program.link._state, "hops": program.link._hops.rows()}

    def mini() -> dict:
        """Мини-панель: каждый вид по своим цифрам, поверх всех и на своём месте. Мышью её можно взять."""
        from ctypes import wintypes as w

        from .system import screen

        program.settings.change("mini_visible", True)
        wait(1.5)
        _need(program.mini is not None and program.mini.isVisible(), "мини-панель не показалась")
        handle, area, result = int(program.mini.winId()), program.overlay._monitor.desk, {}
        winapi.user32.WindowFromPoint.argtypes = [w.POINT]
        winapi.user32.WindowFromPoint.restype = w.HWND
        for look in ("row", "column", "card"):
            program.overlay.tune("look", look)
            wait(0.8)
            program.mini.grabWindow().save(str(out / f"mini-{look}.png"))
            place = screen.area_of(handle)
            result[look] = size = screen.size_of(handle)
            _need(place.top == area.top + 4 and abs(place.left + place.right - area.left - area.right) <= 2, f"место {place}")
            _need(min(size) > 20, f"размер {size}")
            under = winapi.user32.WindowFromPoint(w.POINT((place.left + place.right) // 2, (place.top + place.bottom) // 2))
            _need(under == handle, "мышью панель не взять")
        style = winapi.user32.GetWindowLongW(w.HWND(handle), -20)
        _need(style & 0x8, f"стиль окна {style:#x}: не поверх всех")
        program.overlay.setAuto(True)
        program.settings.change("mini_visible", False)
        wait(0.3)
        _need(not program.mini.isVisible(), "мини-панель не спряталась")
        return result

    def game() -> dict:
        from .system import power

        before = power.active()
        program.game.toggle()
        wait(5)
        _need(program.game.active, "режим не включился")
        during, steps = power.active(), {row["key"]: [row["state_"], row["detail"]] for row in program.game._steps.rows()}
        program.app.page = "game"
        wait(1.5)
        program.window.grabWindow().save(str(out / "game-on.png"))
        program.game.toggle()
        wait(6)
        _need(not program.game.active, "режим не выключился")
        _need(power.active() == before, f"план питания не вернулся: {before} -> {power.active()}")
        return {"steps": steps, "plan": [before, during]}

    def cost() -> dict:
        import psutil

        me = psutil.Process()
        result = {}
        program.app.page = "dashboard"
        for name, turn in (("shown", program.show), ("hidden", program.hide)):
            turn()
            wait(2)
            me.cpu_percent()
            wait(4)
            result[name] = {"memory_mb": round(me.memory_info().private / 1048576), "cpu_percent": me.cpu_percent()}
        return result

    def resize() -> dict:
        area = program.window.screen().availableGeometry()
        size = program.window.size()
        program.window.showMaximized()
        wait(1.5)
        full = program.window.geometry()
        program.window.grabWindow().save(str(out / "maximized.png"))
        program.window.showNormal()
        wait(1)
        _need(area.contains(full), f"развёрнутое окно вылезло за рабочую область: {full} и {area}")
        _need(program.window.size() == size, f"размер не вернулся: {size} -> {program.window.size()}")
        return {"area": str(area), "maximized": str(full)}

    def hud() -> str:
        program.hide()  # пока окно открыто, надпись не нужна
        program._key("free")
        wait(0.6)
        program.hud.grabWindow().save(str(out / "hud.png"))
        return "ok"

    for job in (window, pages, backdrops, frames, live, resize, game, checkup, link, mini, hud, cost):
        report.check(job.__name__, job)
    report.data["qml_warnings"] = warnings
    report.data["key_errors"] = program.app._key_errors
    report.check("quit", program.finish)
    report.save()
    return report.failed
