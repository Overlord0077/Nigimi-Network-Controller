"""Сборка программы: порядок запуска, окно, трей, горячие клавиши и аккуратный выход."""

from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes as w
from pathlib import Path

from . import __version__
from .core import i18n, log, paths
from .core.i18n import tr
from .system import winapi

LOG = log.get("app")
UI = Path(__file__).resolve().parent / "ui"
APP_ID = "Overlord0077.Nigimi"
SMALLEST = 1120, 660  # меньше окно не бывает, так же в Main.qml
HOTKEYS = {"show": "hotkey_show", "game": "hotkey_game", "free": "hotkey_free", "strip": "hotkey_strip",
           "lag": "hotkey_lag"}
# эти настройки меняют то, что лежит поверх экрана
LOOKS = {"mini_visible", "mini_game", "strip_auto", "strip_spot", "strip_spots", "strip_items", "strip_fps", "strip_column",
         "strip_scale", "strip_back"}


def run(args: list[str]) -> int:
    log.setup("nigimi")
    if "--quit" in args or "--uninstall" in args or "--after-install" in args:
        from . import maintenance

        if "--uninstall" in args:
            return maintenance.uninstall("--restore" in args)
        return maintenance.after_install("--autostart" in args) if "--after-install" in args else maintenance.quit_running()
    if "--selftest" in args:
        from . import selftest

        return selftest.run(args[args.index("--selftest") + 1])
    if winapi.WINDOWS:
        from .system import single

        if single.ring(single.SHOW):
            return 0
        if not winapi.is_admin() and "--no-elevate" not in args:
            if single.elevate(args):
                return 0
            from .core.config import Config

            i18n.use(Config()["language"])
            winapi.user32.MessageBoxW(None, tr("need_admin"), "Nigimi", 0x40)
            return 1
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_ID))
    return Program(args).run()


class Program:
    """Собирает части вместе. Живёт столько же, сколько процесс."""

    def __init__(self, args: list[str]) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QFontDatabase, QIcon, QPixmap
        from PySide6.QtWidgets import QApplication

        from .core.config import Config
        from .core.journal import Journal
        from .ui import mark
        from .ui.bridge import (app, base, check, files, game, lag, link, net, overlay, profiles, settings, startup, stats,
                                system)
        from .ui.tray import Tray

        QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings)
        shrunk = shrink_to_screen()
        self.qt = QApplication.instance() or QApplication(sys.argv[:1])
        if shrunk:  # иначе её унаследуют программы, которые мы запускаем
            os.environ.pop("QT_SCALE_FACTOR", None)
        self.qt.setApplicationName("Nigimi")
        self.qt.setApplicationVersion(__version__)
        self.qt.setQuitOnLastWindowClosed(False)
        for font in (UI / "fonts").glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(font))
        icon = QIcon()
        for side in (16, 24, 32, 48, 64, 128, 256):
            icon.addPixmap(QPixmap.fromImage(mark.full(side)))
        self.qt.setWindowIcon(icon)

        self.args = args
        self.config = Config()
        self.fresh = not self.config["welcome_done"]
        self.lang = settings.Lang(self.config)
        self.jobs = base.Jobs()
        self.journal = Journal()
        self.settings = settings.Settings(self.config)
        self.stats = stats.Stats(self.jobs)
        self.net = net.Net(self.config, self.jobs)
        self.game = game.Game(self.config, self.jobs, self.journal, self.net)
        self.app = app.App(self.jobs, self.game, self.net, self.settings)
        self.lag = lag.Lag(self.config, self.jobs, self.stats, self.game)
        self.link = link.Link(self.jobs, self.stats, self.game)
        self.overlay = overlay.Overlay(self.config, self.settings, lambda: self.game.current)
        self.tweaks = system.Tweaks(self.jobs, self.journal)
        self.cleanup = system.Cleanup(self.jobs)
        self.tools = system.Tools(self.jobs, self.journal, self.game.mode)
        self.dns = system.Dns(self.config, self.jobs, self.journal)
        self.rollback = system.Rollback(self.jobs, self.journal)
        self.profiles = profiles.Profiles(self.jobs, self.journal, self.stats)
        self.check = check.Check(self.jobs, self.app, self.stats, self.game, self.profiles, self.tweaks)
        self.files = files.Files(self.jobs, self.game)
        self.startup = startup.Startup(self.jobs, self.journal)
        self.names = {"Settings": self.settings, "Lang": self.lang, "App": self.app, "Stats": self.stats,
                      "Net": self.net, "Game": self.game, "Tweaks": self.tweaks, "Cleanup": self.cleanup,
                      "Tools": self.tools, "Dns": self.dns, "Journal": self.rollback, "Lag": self.lag,
                      "Link": self.link, "Overlay": self.overlay, "Profiles": self.profiles, "Check": self.check,
                      "Files": self.files, "Startup": self.startup}
        self.engine = None
        self.window = None
        self.mini = None
        self.strip = None
        self.hud = None
        self.hotkeys = None
        self.bells = None
        self._closing = False
        self.tray = Tray(self.app, self.game, self.net, self.show)
        self._connect()

    def _connect(self) -> None:
        for source in (self.net, self.game, self.tweaks, self.cleanup, self.tools, self.dns, self.rollback, self.lag,
                       self.link, self.profiles, self.check, self.files, self.startup):
            source.toast.connect(self.app.toast)
        self.app.toast.connect(self._to_tray)
        self.app.hideWanted.connect(self.hide)
        self.app.showWanted.connect(self.show)
        self.app.quitWanted.connect(self.quit)
        self.app.miniWanted.connect(self._toggle_mini)
        self.overlay.changed.connect(self._look)
        self.lag.say.connect(self._hud)
        self.app.keysPaused.connect(self._pause_keys)
        self.settings.updated.connect(self._setting)
        self.rollback.reverted.connect(self.tweaks.refresh)
        self.rollback.reverted.connect(self.dns.refresh)
        self.rollback.reverted.connect(self.tools.refreshPlans)
        self.rollback.reverted.connect(self.profiles.refresh)
        self.rollback.reverted.connect(self.startup.refresh)
        self.qt.commitDataRequest.connect(lambda _manager: self.close())
        self.qt.aboutToQuit.connect(self.close)

    # --- запуск ---------------------------------------------------------------------------

    def run(self) -> int:
        self.start()
        hidden = "--tray" in self.args or self.config["start_hidden"]
        if self.fresh or not hidden:
            self.show()
        elif "--tray" not in self.args:
            self.tray.say(tr("tray_hello"), tr("tray_hello_text"))
        code = self.qt.exec()
        self.finish()
        return code

    def start(self) -> None:
        self.tray.show(not self.config["stealth"])
        self.stats.start()
        self.net.start()
        self.jobs.run(self.game.mode.recover, self._recovered)
        self.game.start()
        if winapi.WINDOWS:
            from .system import autostart, hotkeys, single

            self.bells = single.Doorbell({single.SHOW: lambda: self.jobs.ui(self.show),
                                          single.QUIT: lambda: self.jobs.ui(self.quit)})
            self.hotkeys = hotkeys.Hotkeys(lambda name: self.jobs.ui(lambda: self._key(name)))
            self._set_keys()
            self.jobs.run(autostart.enabled, lambda on: self.settings.change("autostart", on))
        self.app.auto_update(self.config["check_updates"])
        self.overlay.start()

    def _recovered(self, happened: bool) -> None:
        if happened:
            self.app.toast.emit("warn", tr("crash_restored"))

    # --- окна -----------------------------------------------------------------------------

    def _load_engine(self) -> None:
        if self.engine is not None:
            return
        from PySide6.QtQml import QQmlApplicationEngine

        from .ui import icons, mark

        self.engine = QQmlApplicationEngine()
        self.engine.addImageProvider("ic", icons.LineIcons())
        self.engine.addImageProvider("exe", icons.AppIcons())
        self.engine.addImageProvider("mark", mark.MarkImages())
        self.engine.warnings.connect(lambda items: [LOG.warning("QML: %s", item.toString()) for item in items])
        for name, value in self.names.items():
            self.engine.rootContext().setContextProperty(name, value)

    def _load(self, name: str):
        from PySide6.QtCore import QUrl

        self._load_engine()
        before = len(self.engine.rootObjects())
        self.engine.load(QUrl.fromLocalFile(str(UI / "qml" / name)))
        objects = self.engine.rootObjects()
        if len(objects) == before:
            raise RuntimeError(f"{name} не загрузился, подробности в журнале")
        return objects[-1]

    def show(self, toggle: bool = False) -> None:
        """Показывает окно. toggle: если оно уже перед глазами, прячет."""
        if self._closing:
            return
        if self.window is None:
            self.window = self._load("Main.qml")
            self.window.setIcon(self.qt.windowIcon())
            # спрятанному окну память видеокарты не нужна
            self.window.setPersistentGraphics(False)
            self.window.setPersistentSceneGraph(False)
            self.window.visibilityChanged.connect(self._watch_window)
            self._center(self.window)
            round_corners(int(self.window.winId()))
        elif toggle and self.window.isVisible() and self.window.isActive():
            self.hide()
            return
        from PySide6.QtGui import QWindow

        if self.window.visibility() == QWindow.Visibility.Minimized:
            self.window.showNormal()
        else:
            self.window.show()
        self.window.raise_()
        self.window.requestActivate()
        self._watch_window()

    def hide(self) -> None:
        if self.window is None or not self.window.isVisible():
            return
        self.window.hide()
        self._watch_window()
        if not self.config["tray_told"] and not self.config["stealth"]:
            self.config["tray_told"] = True
            self.tray.say(tr("tray_hello"), tr("tray_hello_text"))

    def _watch_window(self, *_args) -> None:
        from PySide6.QtGui import QWindow

        window = self.window
        seen = window is not None and window.isVisible() and window.visibility() != QWindow.Visibility.Minimized
        self.stats.watch("window", seen)

    def _center(self, window) -> None:
        area = self.qt.primaryScreen().availableGeometry()
        window.resize(min(window.width(), area.width()), min(window.height(), area.height()))
        window.setPosition(area.x() + (area.width() - window.width()) // 2,
                           area.y() + (area.height() - window.height()) // 2)

    def _toggle_mini(self) -> None:
        on = not self.config["mini_visible"]
        self.settings.change("mini_visible", on)
        if on and self.mini is not None and not self.mini.isVisible():
            self.app.toast.emit("info", tr("mini_waits"))

    def _look(self) -> None:
        """Поверх игры лежит тонкая полоска, поверх рабочего стола мини-панель."""
        mode = self.overlay.mode
        self.stats.see(self.overlay.playing, self.overlay.hertz)
        self.stats.watch("mini", bool(mode))
        self._mini(mode == "panel")
        if mode == "strip" and self.strip is None:
            self.strip = self._load("Strip.qml")
            self.strip.widthChanged.connect(self._put_strip)
            self.strip.heightChanged.connect(self._put_strip)
        if self.strip is not None and self.strip.isVisible() != (mode == "strip"):
            self.strip.setVisible(mode == "strip")
        self._put_strip()

    def _put_strip(self, *_size) -> None:
        """Держит полоску на месте: сменился размер, значит и угол теперь в другой точке."""
        if self.strip is not None and self.overlay.mode == "strip":
            self.overlay.place(int(self.strip.winId()))

    def _covers_us(self) -> bool:
        """Мини-панель легла бы на открытое окно Nigimi и закрыла его кнопки."""
        window = self.window
        return (window is not None and window.isVisible() and window.isActive()
                and self.mini.frameGeometry().intersects(window.frameGeometry()))

    def _mini(self, on: bool) -> None:
        from PySide6.QtCore import Qt

        if on and self.mini is None:
            self.mini = self._load("MiniPanel.qml")
            self.mini.placed.connect(lambda x, y: self.config.__setitem__("mini_pos", [x, y]))
            area = self.qt.primaryScreen().availableGeometry()
            place = self.config["mini_pos"]
            seen = place and any(s.availableGeometry().contains(place[0] + 40, place[1] + 40) for s in self.qt.screens())
            if not seen:
                place = [area.right() - self.mini.width() - 8, area.top() + 8]
            self.mini.setPosition(int(place[0]), int(place[1]))
        if self.mini is not None:
            on = on and not self._covers_us()
            # в игре мышь проходит сквозь панель, а на рабочем столе её по-прежнему таскают
            through = Qt.WindowType.WindowTransparentForInput
            if bool(self.mini.flags() & through) != self.overlay.playing:
                self.mini.setFlag(through, self.overlay.playing)
            if self.mini.isVisible() != on:
                self.mini.setVisible(on)

    def _hud(self, icon: str, text: str, tone: str) -> None:
        """Короткая надпись поверх экрана: ответ на горячую клавишу, когда окна не видно."""
        if self.window is not None and self.window.isVisible() and self.window.isActive():
            return
        if self.hud is None:
            self.hud = self._load("Hud.qml")
        area = self.qt.primaryScreen().availableGeometry()
        self.hud.say(icon, text, tone)
        if not (self.overlay.playing and self.overlay.place(int(self.hud.winId()), "t", 60)):
            self.hud.setPosition(area.x() + (area.width() - self.hud.width()) // 2, area.y() + 48)

    def _to_tray(self, kind: str, text: str) -> None:
        """Плохие новости видны, даже если окно спрятано."""
        if kind == "bad" and (self.window is None or not self.window.isVisible()):
            self.tray.say("Nigimi", text)

    # --- настройки и клавиши -----------------------------------------------------------------

    def _setting(self, key: str) -> None:
        if key == "language":
            self.lang.use(self.config["language"])
            self.app.refresh(True)
            self.tray.refresh()
            self.dns.relabel()
            self.rollback.relabel()
            for part in (self.lag, self.link, self.profiles, self.check, self.files):
                part.relabel()
            self._set_keys()
        elif key == "stealth":
            self.tray.show(not self.config["stealth"])
        elif key in HOTKEYS.values():
            self._set_keys()
        elif key == "check_updates":
            self.app.auto_update(self.config["check_updates"])
        elif key in LOOKS:
            self.overlay.look()
        elif key == "box":
            self.lag.set_on()

    def _set_keys(self) -> None:
        if self.hotkeys is None:
            return
        errors = self.hotkeys.set({name: self.config[key] for name, key in HOTKEYS.items()})
        self.app.set_key_errors({name: tr(f"key_{code}") for name, code in errors.items()})

    def _pause_keys(self, on: bool) -> None:
        """Пока человек выбирает новое сочетание, старые не должны срабатывать."""
        if on and self.hotkeys is not None:
            self.hotkeys.set({})
        elif not on:
            self._set_keys()

    def _key(self, name: str) -> None:
        if name == "show":
            self.show(True)
        elif name == "game":
            on = not self.game.active
            self.game.toggle()
            self._hud("swords", tr("game_on") if on else tr("game_off_hud"), "#35ffa4" if on else "#9aa5c4")
        elif name == "free":
            self.net.clearAll()
            self._hud("shield-off", tr("net_all_cleared"), "#1fe0ff")
        elif name == "strip":
            self._move_strip()
        elif name == "lag":
            self.lag.ask()

    def _move_strip(self) -> None:
        """Мышь сквозь полоску проходит, поэтому переставляют её клавишей."""
        if not self.config["mini_visible"]:
            self.settings.change("mini_visible", True)
            return
        if not self.overlay.playing or self.config["mini_game"] != "strip":
            self.settings.change("mini_visible", False)
            return
        if self.overlay.move_on() == "off":
            self._hud("eye-off", tr("strip_hidden", key=self.config["hotkey_strip"]), "#9aa5c4")

    # --- выход ----------------------------------------------------------------------------

    def quit(self) -> None:
        if self._closing:
            return
        for window in (self.window, self.mini, self.strip, self.hud):
            if window is not None:
                window.hide()
        self.close()
        self.qt.quit()

    def close(self) -> None:
        """Возвращает всё временное и закрывает помощников. Второй вызов ничего не делает."""
        if self._closing:
            return
        self._closing = True
        self.tray.show(False)
        for job in (self.hotkeys and self.hotkeys.close, self.overlay.close, self.lag.close, self.link.close,
                    self.check.stop, self.files.close, self.game.close, self.net.close, self.stats.close,
                    self.jobs.close, self.bells and self.bells.close):
            if job:
                try:
                    job()
                except Exception:  # noqa: BLE001
                    LOG.exception("Выход: %s", job)

    def finish(self) -> None:
        """Последний шаг: окна удаляются раньше данных, на которые смотрят."""
        self.close()
        if self.engine is not None:
            import shiboken6

            self.window = self.mini = self.strip = self.hud = None
            shiboken6.delete(self.engine)
            self.engine = None


def shrink_to_screen() -> bool:
    """Маленький экран или крупный масштаб Windows: рисуем всё мельче, чтобы окно влезло целиком."""
    if not winapi.WINDOWS or "QT_SCALE_FACTOR" in os.environ:
        return False
    area = w.RECT()
    if not winapi.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0):
        return False
    scale = winapi.user32.GetDpiForSystem() / 96
    factor = min((area.right - area.left) / scale / SMALLEST[0], (area.bottom - area.top) / scale / SMALLEST[1])
    if factor >= 1:
        return False
    os.environ["QT_SCALE_FACTOR"] = f"{max(factor, 0.5):.3f}"
    return True


def round_corners(handle: int) -> None:
    """Скругление окна в Windows 11. На Windows 10 просто ничего не изменится."""
    if winapi.WINDOWS:
        value = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(handle), 33, ctypes.byref(value), 4)


if os.environ.get("NIGIMI_DATA"):
    LOG.info("Данные программы лежат в %s", paths.user_dir())
