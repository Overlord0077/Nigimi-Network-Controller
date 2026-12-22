"""Проверка собранной программы: Nigimi.exe --selftest <папка>.

Запускает всё по-настоящему, снимает страницы и пишет result.json. Ничего после себя не оставляет.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import time
import traceback
from pathlib import Path

from . import __version__
from .core import paths
from .system import winapi

PAGES = ("dashboard", "game", "network", "tweaks", "tools", "dns", "rollback", "settings")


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


def run(folder: str) -> int:
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QSystemTrayIcon

    from . import app
    from .system import fps

    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    report = Report(out)
    report.check("network", _network)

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
        for page in PAGES:
            program.app.page = page
            wait(2.2 if page in ("network", "tools", "game") else 1.2)
            _need(program.window.grabWindow().save(str(out / f"{page}.png")), f"снимок {page}")
        return len(PAGES)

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

    def mini() -> str:
        program.settings.change("mini_visible", True)
        wait(1.5)
        program.mini.grabWindow().save(str(out / "mini.png"))
        program.settings.change("mini_visible", False)
        program.hide()
        program._key("free")
        wait(0.6)
        program.hud.grabWindow().save(str(out / "hud.png"))
        return "ok"

    for job in (window, pages, frames, resize, game, mini, cost):
        report.check(job.__name__, job)
    report.data["qml_warnings"] = warnings
    report.data["key_errors"] = program.app._key_errors
    report.check("quit", program.finish)
    report.save()
    return report.failed
