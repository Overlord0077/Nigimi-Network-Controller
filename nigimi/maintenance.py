"""То, что просят установщик и удаление программы. Окон здесь нет."""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

from .core import i18n, log, paths
from .system import winapi

LOG = log.get("maintenance")


def quit_running(wait: float = 25) -> int:
    """Просит работающую программу закрыться и ждёт."""
    from .system import single

    if not single.ring(single.QUIT):
        return 0
    until = time.monotonic() + wait
    while time.monotonic() < until:
        if not single.exists(single.SHOW):
            return 0
        time.sleep(0.25)
    return 1


def after_install(autostart_on: bool) -> int:
    """После установки: убрать следы версии 2.0 и включить автозапуск, если попросили."""
    from .core.config import Config
    from .system import autostart

    failed = 0
    for job in (forget_old_version, *([autostart.enable] if autostart_on else [])):
        try:
            job()
        except Exception:  # noqa: BLE001
            LOG.exception("После установки: %s", job.__name__)
            failed += 1
    if autostart_on and not failed:
        Config()["autostart"] = True
    return failed


def forget_old_version() -> None:
    """Версия 2.0 оставляла правила в брандмауэре: программы сидели без сети и после её удаления."""
    from .system import autostart

    autostart.forget_old_version()
    subprocess.run([winapi.powershell_exe(), "-NoProfile", "-NonInteractive", "-Command",
                    "Get-NetFirewallRule -DisplayName 'Nigimi_Rule_*' -ErrorAction SilentlyContinue | "
                    "Remove-NetFirewallRule"],
                   creationflags=0x08000000, capture_output=True, timeout=120, check=False)
    old = paths.user_dir().parent / "NigimiController"
    if old.is_dir():
        shutil.rmtree(old, ignore_errors=True)


def uninstall(restore: bool) -> int:
    """Перед удалением: закрыть программу, убрать автозапуск, вернуть настройки Windows."""
    from .core.config import Config
    from .core.journal import Journal
    from .system import autostart, power
    from .system.gamemode import GameMode
    from .ui.bridge.system import undo_entry, undo_everything

    quit_running()
    i18n.use(Config()["language"])
    journal = Journal()
    # программа могла упасть посреди игры: временное возвращаем всегда, даже если твики просили оставить
    GameMode(Config(), journal, lambda _rules: {}, lambda *_: None).recover()
    failed = undo_everything(journal, undo_entry) if restore else 0
    # виртуальный микрофон ставила программа, с ней он и уходит. Иначе основным остался бы он, и человек онемел
    for place in (("sound", "mic"), ("cable", "vb")):
        if entry := journal.active(*place):
            try:
                undo_entry(journal, entry)
            except OSError:
                LOG.exception("Перед удалением: %s", place[0])
                failed += 1
    for job in (autostart.disable, power.remove_ours):
        try:
            job()
        except OSError:
            LOG.exception("Перед удалением: %s", job.__name__)
            failed += 1
    if restore and not failed:
        # журнал больше не нужен: возвращать нечего
        for name in ("journal.json", "journal.tmp"):
            Path(paths.machine_dir() / name).unlink(missing_ok=True)
    return min(failed, 100)
