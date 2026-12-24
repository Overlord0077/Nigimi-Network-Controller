"""Что стоит в компьютере. Только чтение, ничего не меняется и никуда не отправляется.

Каждая часть узнаётся сама по себе: не ответила одна, остальные всё равно видны.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
from collections.abc import Callable
from ctypes import wintypes as w
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

import psutil

from ..core import log
from ..net import adapter
from ..system import hardware, metrics, registry, screen, tools, winapi
from . import tables

LOG = log.get("pc")
GB = 1024 ** 3
NVME, SSD, HDD = "nvme", "ssd", "hdd"
USB = 7


@dataclass(frozen=True)
class Card:
    """Видеокарта. Ширина и поколение шины известны только у NVIDIA: их говорит её драйвер."""

    name: str
    memory: int = 0
    made: date | None = None  # дата драйвера
    lanes: int = 0  # линий PCIe сейчас
    most: int = 0  # сколько линий бывает у этой карты на этой плате
    gen: int = 0
    whole: bool | None = None  # Resizable BAR: процессор видит всю память карты
    temp: float = 0


@dataclass(frozen=True)
class Drive:
    name: str
    kind: str = ""
    size: int = 0
    healthy: bool = True
    worn: int = -1  # процентов ресурса израсходовано
    letters: tuple[str, ...] = ()
    free: int = 0
    total: int = 0
    system: bool = False
    outside: bool = False  # подключён по USB


@dataclass(frozen=True)
class Screen:
    name: str = ""
    width: int = 0
    height: int = 0
    hertz: int = 0
    best: int = 0  # сколько герц умеет при этом разрешении
    inches: float = 0
    year: int = 0
    bits: int = 0
    hdr: bool = False
    main: bool = False


@dataclass(frozen=True)
class Facts:
    cpu: str = ""
    cores: int = 0
    threads: int = 0
    cards: tuple[Card, ...] = ()
    sticks: tuple[hardware.Stick, ...] = ()
    memory: int = 0
    board: tables.Board = field(default_factory=tables.Board)
    drives: tuple[Drive, ...] = ()
    screens: tuple[Screen, ...] = ()
    windows: int = 0  # 10 или 11
    edition: str = ""
    build: str = ""
    secure: bool | None = None
    net: adapter.Adapter | None = None
    battery: bool = False


# --- видеокарты --------------------------------------------------------------------------------------------

class _DEVICE(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("DeviceName", w.WCHAR * 32), ("DeviceString", w.WCHAR * 128), ("StateFlags", w.DWORD),
                ("DeviceID", w.WCHAR * 128), ("DeviceKey", w.WCHAR * 128)]


def _devices(parent: str | None = None, flags: int = 0) -> list[_DEVICE]:
    found, number = [], 0
    while number < 64:
        one = _DEVICE()
        one.cb = ctypes.sizeof(one)
        if not winapi.user32.EnumDisplayDevicesW(w.LPCWSTR(parent), number, ctypes.byref(one), flags):
            break
        found.append(one)
        number += 1
    return found


def cards() -> tuple[Card, ...]:
    """В реестре остаются и вынутые видеокарты, поэтому берём только те, что Windows видит сейчас."""
    present = {one.DeviceString for one in _devices()}
    found: dict[str, Card] = {}
    for number in registry.subkeys("HKLM", hardware.DISPLAY):
        if not number.isdigit():
            continue
        name, memory, made = ((registry.read("HKLM", f"{hardware.DISPLAY}\\{number}", key) or ("",))[0]
                              for key in ("DriverDesc", "HardwareInformation.qwMemorySize", "DriverDate"))
        if name and (name in present or not present):
            card = Card(name, memory if isinstance(memory, int) else 0, hardware.parse_date(str(made)))
            if name not in found or card.memory > found[name].memory:
                found[name] = card
    return tuple(_nvidia(card) if "nvidia" in name.lower() else card for name, card in found.items())


class _BAR(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


def _nvidia(card: Card) -> Card:
    """Подробности, которые знает драйвер NVIDIA."""
    try:
        lib = ctypes.CDLL(winapi.system_exe("nvml.dll"))
        if lib.nvmlInit_v2():
            return card
    except (OSError, AttributeError):
        return card
    try:
        count = ctypes.c_uint()
        lib.nvmlDeviceGetCount_v2(ctypes.byref(count))
        for number in range(count.value):
            device, name = ctypes.c_void_p(), ctypes.create_string_buffer(96)
            if lib.nvmlDeviceGetHandleByIndex_v2(number, ctypes.byref(device)) or lib.nvmlDeviceGetName(device, name, 96):
                continue
            if name.value.decode("latin-1").removeprefix("NVIDIA ").strip() != card.name.removeprefix("NVIDIA ").strip():
                continue

            def ask(call: str, device=device) -> int:
                value = ctypes.c_uint()
                return value.value if not getattr(lib, call)(device, ctypes.byref(value)) else 0

            bar, temp = _BAR(), ctypes.c_uint()
            known = lib.nvmlDeviceGetBAR1MemoryInfo(device, ctypes.byref(bar)) == 0 and bar.total
            hot = lib.nvmlDeviceGetTemperature(device, 0, ctypes.byref(temp)) == 0
            return replace(card, lanes=ask("nvmlDeviceGetCurrPcieLinkWidth"), most=ask("nvmlDeviceGetMaxPcieLinkWidth"),
                           gen=ask("nvmlDeviceGetMaxPcieLinkGeneration"), temp=float(temp.value) if hot else 0.0,
                           whole=bar.total > 512 * 1024 ** 2 if known and card.memory else None)
        return card
    except AttributeError:  # старый драйвер без одной из функций
        return card
    finally:
        lib.nvmlShutdown()


# --- мониторы ------------------------------------------------------------------------------------------------

def _panel(device: str) -> tables.Panel | None:
    """EDID монитора, подключённого к этому выходу видеокарты."""
    for one in _devices(device, 1):
        parts = one.DeviceID.split("#")  # \\?\DISPLAY#модель#место#{вид}
        if len(parts) < 3 or not one.StateFlags & 1:
            continue
        raw = registry.read("HKLM", rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{parts[1]}\{parts[2]}\Device Parameters", "EDID")
        if raw and isinstance(raw[0], bytes):
            return tables.parse_panel(raw[0])
    return None


def screens() -> tuple[Screen, ...]:
    found = []
    for one in screen.monitors():
        now = screen.current(one.device)
        if not now:
            continue
        panel = _panel(one.device) or tables.Panel()
        upright = now.height > now.width and panel.width > panel.height
        width, height = (now.height, now.width) if upright else (now.width, now.height)
        found.append(Screen(panel.name, width, height, now.hertz, screen.fastest(now, screen.modes(one.device)), panel.inches,
                            panel.year, panel.bits, panel.hdr, one.left == 0 and one.top == 0))
    return tuple(sorted(found, key=lambda one: not one.main))


# --- диски -----------------------------------------------------------------------------------------------------

DISKS = """
$n = 'root/Microsoft/Windows/Storage'
$d = @(Get-CimInstance -Namespace $n -ClassName MSFT_PhysicalDisk | Select-Object DeviceId, FriendlyName, MediaType, BusType, Size, HealthStatus)
$p = @(Get-CimInstance -Namespace $n -ClassName MSFT_Partition | Where-Object DriveLetter | ForEach-Object { @{ d = $_.DiskNumber; l = [string]$_.DriveLetter } })
$w = @()
try { $w = @(Get-PhysicalDisk | ForEach-Object { $c = $_ | Get-StorageReliabilityCounter; @{ d = $_.DeviceId; w = $c.Wear } }) } catch { }
@{ d = $d; p = $p; w = $w } | ConvertTo-Json -Compress -Depth 4
"""


def parse_drives(found: dict, system: str, space: Callable[[str], tuple[int, int]]) -> tuple[Drive, ...]:
    """Диски из ответа Windows. space: сколько всего и свободно у буквы."""
    worn = {str(row["d"]): row["w"] for row in found.get("w") or () if row.get("w") is not None}
    drives = []
    for row in found.get("d") or ():
        number = str(row.get("DeviceId"))
        letters = tuple(sorted(part["l"] for part in found.get("p") or () if str(part["d"]) == number and part["l"].strip("\0")))
        sizes = [space(letter) for letter in letters]
        kind = NVME if row.get("BusType") == 17 else {3: HDD, 4: SSD}.get(row.get("MediaType"), "")
        drives.append(Drive(str(row.get("FriendlyName") or "").strip(), kind, int(row.get("Size") or 0),
                            row.get("HealthStatus") in (0, 5, None), int(worn.get(number, -1)), letters,
                            sum(free for _, free in sizes), sum(total for total, _ in sizes), system in letters,
                            row.get("BusType") == USB))
    return tuple(sorted(drives, key=lambda one: (not one.system, one.outside, -one.size)))


def _space(letter: str) -> tuple[int, int]:
    try:
        usage = psutil.disk_usage(f"{letter}:\\")
        return usage.total, usage.free
    except OSError:
        return 0, 0


def drives() -> tuple[Drive, ...]:
    done = tools.powershell(DISKS, 60)
    if done.returncode:
        raise OSError("Windows не рассказала про диски")
    found = parse_drives(json.loads(done.stdout.decode("utf-8", "replace")), os.environ.get("SystemDrive", "C:")[0].upper(), _space)
    return tuple(one if one.kind or not one.letters else replace(one, kind=_kind(one.letters[0])) for one in found)


def _kind(letter: str) -> str:
    """Некоторые диски не признаются, какие они. Тогда спрашиваем, есть ли внутри что-то крутящееся."""
    return {True: HDD, False: SSD}.get(hardware.spins(letter), "")


# --- плата и Windows ---------------------------------------------------------------------------------------------

def _firmware() -> bytes:
    provider = 0x52534D42  # 'RSMB'
    size = winapi.kernel32.GetSystemFirmwareTable(provider, 0, None, 0)
    data = ctypes.create_string_buffer(size or 1)
    if not size or winapi.kernel32.GetSystemFirmwareTable(provider, 0, data, size) != size:
        return b""
    return data.raw[8:]


def _windows() -> dict:
    path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    name, shown, number, patch, edition = ((registry.read("HKLM", path, key) or ("",))[0] for key in (
        "ProductName", "DisplayVersion", "CurrentBuild", "UBR", "EditionID"))
    secure = registry.read("HKLM", r"SYSTEM\CurrentControlSet\Control\SecureBoot\State", "UEFISecureBootEnabled")
    server = "server" in str(name).lower()
    return {"windows": 11 if int(number or 0) >= 22000 else 10, "build": f"{shown} ({number}.{patch})",
            "edition": "Server" if server else {"Professional": "Pro", "Core": "Home", "CoreSingleLanguage": "Home"}.get(edition, edition),
            "secure": bool(secure[0]) if secure else None}


# --- всё вместе ----------------------------------------------------------------------------------------------------

def collect(step: Callable[[str], None] = lambda _part: None) -> Facts:
    """Обходит компьютер. step говорит, какая часть сейчас на очереди."""
    found: dict[str, Any] = {}

    def look(part: str, job: Callable[[], dict]) -> None:
        step(part)
        try:
            found.update(job())
        except Exception:  # noqa: BLE001
            LOG.exception("Не узнала про %s", part)

    look("cpu", lambda: {"cpu": metrics.cpu_name(), "threads": psutil.cpu_count() or 0,
                         "cores": psutil.cpu_count(logical=False) or 0})
    look("gpu", lambda: {"cards": cards()})
    look("ram", lambda: {"memory": psutil.virtual_memory().total, "sticks": tuple(hardware.sticks())})
    look("board", lambda: {"board": tables.parse_board(_firmware()), "battery": hardware.on_battery()})
    look("disk", lambda: {"drives": drives()})
    look("screen", lambda: {"screens": screens()})
    look("system", _windows)
    look("net", lambda: {"net": adapter.current()})
    return Facts(**found)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(collect(lambda part: print("...", part)))
