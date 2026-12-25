"""Проверка компьютера: что мешает играм и что с этим сделать.

Каждая проверка отвечает на один вопрос и ничего не меняет. Не вышло узнать: молчит, а не гадает.
"""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

import psutil

from ..core import log
from ..net import adapter
from . import cleanup, games, hardware, memory, procs, profiles, registry, screen, startup, tweaks, winapi

LOG = log.get("checkup")
GB = 1024 ** 3
BAD, WARN, TIP, GOOD = "bad", "warn", "tip", "good"
ORDER = (BAD, WARN, TIP, GOOD)
UPDATE = r"SOFTWARE\Microsoft\Windows\CurrentVersion"


@dataclass(frozen=True)
class Finding:
    """Ответ одной проверки. action: что предложить, вид и адрес через двоеточие."""

    key: str
    level: str
    facts: dict = field(default_factory=dict)
    action: str = ""


@dataclass(frozen=True)
class Context:
    """То, что программа уже знает к началу проверки."""

    playing: str = ""  # папка запущенной игры, в неё не заглядываем
    gpu_temp: float = 0
    iron: profiles.Iron = profiles.Iron()
    library: tuple = ()


# --- экран и видеокарта ---------------------------------------------------------------------------------

def screen_rate(_context: Context) -> list[Finding]:
    """Монитор умеет больше герц, чем включено: самая частая и самая обидная находка."""
    out = []
    for monitor in screen.monitors():
        now = screen.current(monitor.device)
        if now is None or not now.hertz:
            continue
        best = screen.fastest(now, screen.modes(monitor.device))
        if best >= now.hertz + 5:
            out.append(Finding("hertz", BAD, {"now": now.hertz, "best": best}, "open:ms-settings:display-advanced"))
    return out or [Finding("hertz_ok", GOOD, {"now": max((m.hertz for m in screen.monitors()), default=0)})]


def video_driver(_context: Context) -> list[Finding]:
    driver = hardware.driver()
    if driver is None:
        return []
    months = (date.today() - driver.made).days // 30
    if months >= 9:
        link = {"nvidia": "https://www.nvidia.com/Download/index.aspx", "amd": "https://www.amd.com/en/support",
                "intel": "https://www.intel.com/content/www/us/en/download-center/home.html"}[driver.maker]
        return [Finding("driver", TIP, {"name": driver.name, "months": months}, f"url:{link}")]
    return [Finding("driver_ok", GOOD, {"name": driver.name})]


def heat(context: Context) -> list[Finding]:
    if context.gpu_temp >= 84:
        return [Finding("heat", WARN, {"temp": round(context.gpu_temp)})]
    return [Finding("heat_ok", GOOD, {"temp": round(context.gpu_temp)})] if context.gpu_temp > 0 else []


# --- память ------------------------------------------------------------------------------------------------

def memory_used(context: Context) -> list[Finding]:
    now = psutil.virtual_memory()
    facts = {"share": round(now.percent), "free": now.available, "total": round(now.total / GB)}
    # до игры должно оставаться место под саму игру, во время неё смотрим только на край
    if now.percent >= (92 if context.playing else 60) and now.available < 9 * GB:
        rows = [e for e in memory.eaters(300 * 1024 ** 2) if memory.can_close(e.exe)
                and not games.KNOWN.get(e.exe)][:3]
        facts["who"] = [(procs.title(e.exe, winapi.process_path(e.pids[0])), e.size) for e in rows]
        level = BAD if now.available < 2 * GB else WARN
        return [Finding("ram_full", level, facts, "page:check:memory")]
    return [Finding("ram_ok", GOOD, facts)]


def memory_sticks(_context: Context) -> list[Finding]:
    found = hardware.sticks()
    if not found:
        return []
    out = []
    total = round(sum(stick.size for stick in found) / 1024)
    kind, speed, rated = found[0].kind, min(s.speed for s in found), min(s.rated for s in found)
    if len(found) == 1 and "LP" not in kind:
        out.append(Finding("one_stick", WARN, {"size": total}))
    if speed and rated - speed >= 200:
        out.append(Finding("slow_ram", WARN, {"now": speed, "best": rated}))
    if total < 15:
        out.append(Finding("little_ram", TIP, {"size": total}))
    if not out and speed and kind:
        out.append(Finding("sticks_ok", GOOD, {"n": len(found), "size": total, "speed": speed, "kind": kind}))
    return out or [Finding("sticks_bare_ok", GOOD, {"n": len(found), "size": total})]  # плата не назвала тип и частоту


def page_file(_context: Context) -> list[Finding]:
    """Без файла подкачки игры вылетают, как только память кончится."""
    swap = psutil.swap_memory().total
    if swap < GB and psutil.virtual_memory().total < 40 * GB:
        return [Finding("no_swap", BAD, {}, "run:SystemPropertiesPerformance.exe")]
    return [Finding("swap_ok", GOOD, {"size": swap})]


# --- диски ----------------------------------------------------------------------------------------------------

def _letters(context: Context) -> dict[str, list[str]]:
    """Диск -> игры на нём."""
    out: dict[str, list[str]] = {}
    for game in context.library:
        place = game.folder or game.exe
        if place[1:2] == ":":
            out.setdefault(place[0].upper(), []).append(game.name)
    return out


def disk_space(context: Context) -> list[Finding]:
    out = []
    system = os.environ.get("SystemDrive", "C:")[0].upper()
    for letter in sorted({system, *_letters(context)}):
        try:
            space = shutil.disk_usage(f"{letter}:\\")
        except OSError:
            continue
        if space.free < (20 * GB if letter == system else 10 * GB) or space.free < space.total * 0.05:
            out.append(Finding("space", BAD if space.free < 5 * GB else WARN, {"disk": letter, "free": space.free},
                               "page:files:clean" if letter == system else "page:files:disk"))
    return out or [Finding("space_ok", GOOD)]


def disk_kind(context: Context) -> list[Finding]:
    out = []
    for letter, titles in sorted(_letters(context).items()):
        if hardware.spins(letter):
            out.append(Finding("hdd", WARN, {"disk": letter, "games": ", ".join(titles[:3])}))
    return out or ([Finding("ssd_ok", GOOD)] if _letters(context) else [])


def disk_health(_context: Context) -> list[Finding]:
    found = hardware.disks()
    sick = [disk.name for disk in found if not disk.healthy]
    if sick:
        return [Finding("disk_sick", BAD, {"name": ", ".join(sick)})]
    return [Finding("disk_ok", GOOD, {"n": len(found)})] if found else []


def junk(_context: Context) -> list[Finding]:
    size = sum(cleanup.scan(item)[0] for item in cleanup.items() if item.checked)
    return [Finding("junk", TIP, {"size": size}, "page:files:clean")] if size >= 3 * GB else []


# --- Windows -----------------------------------------------------------------------------------------------------

def restart(_context: Context) -> list[Finding]:
    waits = any(name in registry.subkeys("HKLM", f"{UPDATE}\\{path}") for path, name in
                (("WindowsUpdate\\Auto Update", "RebootRequired"), ("Component Based Servicing", "RebootPending")))
    days = int((time.time() - psutil.boot_time()) // 86400)
    if waits:
        return [Finding("restart", WARN)]
    return [Finding("uptime", TIP, {"days": days})] if days >= 7 else []


def windows_settings(_context: Context) -> list[Finding]:
    off = [tweak.key for tweak in tweaks.fitting()
           if tweak.recommended and tweak.group != tweaks.REPAIR and tweak.state() != tweaks.ON]
    if "game_dvr" in off:
        return [Finding("recording", WARN, {}, "tweak:game_dvr")]
    return [Finding("tweaks", TIP, {"n": len(off)}, "page:tweaks")] if off else [Finding("tweaks_ok", GOOD)]


def traces(_context: Context) -> list[Finding]:
    """Что сломали сборки «для FPS» и файлы .reg из интернета."""
    found = [tweak.key for tweak in tweaks.fitting() if tweak.group == tweaks.REPAIR and tweak.state() != tweaks.ON]
    return [Finding("traces", WARN, {"n": len(found), "tweaks": found}, "page:tweaks:repair")] if found else []


def guard(_context: Context) -> list[Finding]:
    return [Finding("guard", WARN, {}, "open:windowsdefender:")] if hardware.guarded() is False else []


def startup_load(_context: Context) -> list[Finding]:
    on = sum(entry.on for entry in startup.entries())
    return [Finding("startup", TIP, {"n": on}, "page:tools:startup")] if on >= 9 else []


def battery(_context: Context) -> list[Finding]:
    return [Finding("battery", BAD)] if hardware.on_battery() else []


# --- сеть ---------------------------------------------------------------------------------------------------------

def network(_context: Context) -> list[Finding]:
    now = adapter.current()
    if now is None:
        return []
    if now.kind == adapter.VPN:
        return [Finding("vpn", WARN, {"name": now.name})]
    if now.kind == adapter.WIFI:
        level = WARN if 0 <= now.signal < 60 else TIP
        return [Finding("wifi", level, {"signal": max(0, now.signal)}, "page:network:link")]
    if now.kind == adapter.CABLE and 0 < now.mbit <= 100:
        return [Finding("slow_cable", TIP, {"mbit": now.mbit})]
    return [Finding("net_ok", GOOD, {"mbit": now.mbit})] if now.mbit > 0 else []


# --- игры ----------------------------------------------------------------------------------------------------------

def game_settings(context: Context) -> list[Finding]:
    out = []
    for profile in profiles.PROFILES:
        places = profiles.files(profile)
        if not places or profiles.running(profile):
            continue
        heavy = [s.row.key for s in profiles.look(profile, places, context.iron)
                 if s.heavy and s.row.pick and s.row.gain >= 2]
        if heavy:
            out.append(Finding("game_heavy", WARN if "msaa" in heavy else TIP, {"name": profile.name, "n": len(heavy)},
                               f"profile:{profile.key}"))
        else:
            out.append(Finding("game_ok", GOOD, {"name": profile.name}))
    return out


CHECKS: tuple[Callable[[Context], list[Finding]], ...] = (
    screen_rate, video_driver, heat, memory_used, memory_sticks, page_file, disk_kind, disk_space, disk_health,
    battery, network, restart, guard, traces, windows_settings, startup_load, game_settings, junk)


def run(context: Context, progress: Callable[[float], None] = lambda _share: None,
        stopped: Callable[[], bool] = lambda: False) -> list[Finding]:
    """Все проверки по очереди. Сначала самое важное."""
    found = []
    for number, check in enumerate(CHECKS):
        if stopped():
            break
        try:
            found += check(context)
        except Exception:  # noqa: BLE001
            LOG.exception("Проверка %s не удалась", check.__name__)
        progress((number + 1) / len(CHECKS))
    return sorted(found, key=lambda f: ORDER.index(f.level))
