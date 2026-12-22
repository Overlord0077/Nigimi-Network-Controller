"""Твики: только документированные настройки Windows, каждая с проверкой и возвратом.

Состояние всегда читается из системы, а не из памяти программы. Поэтому переключатель
показывает правду, даже если настройку поменяли в другом месте.
"""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..core import log
from . import nvidia, registry, winapi
from .registry import DWORD, SZ

LOG = log.get("tweaks")
ON, OFF, MIXED = "on", "off", "mixed"


@dataclass(frozen=True)
class Value:
    """Одно значение реестра. missing: что Windows подразумевает, когда его нет."""

    hive: str
    path: str
    name: str
    on: Any
    off: Any = None  # None: удалить, и будет как в чистой Windows
    kind: int = DWORD
    missing: Any = None

    def read(self) -> Any:
        found = registry.read(self.hive, self.path, self.name)
        return self.missing if found is None else found[0]


@dataclass(frozen=True)
class Tweak:
    key: str
    group: str
    icon: str
    values: tuple[Value, ...] = ()
    recommended: bool = False
    reboot: bool = False
    relogin: bool = False
    build: int = 0
    after: Callable[[bool], None] | None = None
    fits: Callable[[], bool] = field(default=lambda: True)

    def state(self) -> str:
        hits = sum(value.read() == value.on for value in self.values)
        return ON if hits == len(self.values) else (OFF if hits == 0 else MIXED)

    def snapshot(self) -> list:
        return [registry.read(v.hive, v.path, v.name) for v in self.values]

    def enable(self) -> None:
        for value in self.values:
            registry.write(value.hive, value.path, value.name, value.on, value.kind)
        self._finish(True)

    def disable(self) -> None:
        """Как в чистой Windows: нужно, если настройку включили ещё до Нигими."""
        for value in self.values:
            registry.restore(value.hive, value.path, value.name, None if value.off is None else (value.off, value.kind))
        self._finish(False)

    def restore(self, before: list) -> None:
        for value, old in zip(self.values, before):
            registry.restore(value.hive, value.path, value.name, old)
        self._finish(self.state() == ON)

    def _finish(self, on: bool) -> None:
        if self.after:
            self.after(on)


class WindowedGames(Tweak):
    """Оптимизация игр в окне хранится строкой вместе с чужими настройками, их нельзя затирать."""

    def _parts(self) -> dict[str, str]:
        value = self.values[0]
        found = registry.read(value.hive, value.path, value.name)
        pairs = (part.split("=", 1) for part in (found[0] if found else "").split(";") if "=" in part)
        return {name.strip(): setting.strip() for name, setting in pairs}

    def state(self) -> str:
        return ON if self._parts().get("SwapEffectUpgradeEnable") == "1" else OFF

    def _write(self, setting: str) -> None:
        value = self.values[0]
        parts = self._parts()
        parts["SwapEffectUpgradeEnable"] = setting
        registry.write(value.hive, value.path, value.name, "".join(f"{k}={v};" for k, v in parts.items()), SZ)

    def enable(self) -> None:
        self._write("1")

    def disable(self) -> None:
        self._write("0")


class NvidiaProfile(Tweak):
    def state(self) -> str:
        now = nvidia.read()
        hits = sum(now[str(number)] == value for number, value in nvidia.WANTED.items())
        return ON if hits == len(nvidia.WANTED) else (OFF if hits == 0 else MIXED)

    def snapshot(self) -> list:
        return [nvidia.read()]

    def enable(self) -> None:
        nvidia.write({str(number): value for number, value in nvidia.WANTED.items()})

    def disable(self) -> None:
        nvidia.write({str(number): None for number in nvidia.WANTED})

    def restore(self, before: list) -> None:
        nvidia.write({str(number): before[0].get(str(number)) for number in nvidia.WANTED})


# --- то, что должно подействовать сразу, без перезахода -------------------------------------

def _spi(action: int, number: int, data) -> None:
    if not winapi.user32.SystemParametersInfoW(action, number, data, 0x3):
        raise winapi.WinError("Windows не применила настройку", ctypes.get_last_error())


def _mouse(_on: bool) -> None:
    values = [registry.read("HKCU", r"Control Panel\Mouse", n) for n in
              ("MouseThreshold1", "MouseThreshold2", "MouseSpeed")]
    numbers = [int(v[0]) if v and str(v[0]).isdigit() else d for v, d in zip(values, (6, 10, 1))]
    _spi(0x0004, 0, (ctypes.c_int * 3)(*numbers))


class _KEYS(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("flags", ctypes.c_uint32)]


def _sticky(_on: bool) -> None:
    for action, path in ((0x003B, "StickyKeys"), (0x0035, "ToggleKeys")):
        found = registry.read("HKCU", rf"Control Panel\Accessibility\{path}", "Flags")
        if found and str(found[0]).isdigit():
            data = _KEYS(8, int(found[0]))
            _spi(action, 8, ctypes.byref(data))


def _menu(_on: bool) -> None:
    found = registry.read("HKCU", r"Control Panel\Desktop", "MenuShowDelay")
    _spi(0x006B, int(found[0]) if found and str(found[0]).isdigit() else 400, None)


def _colors(_on: bool) -> None:
    result = ctypes.c_size_t()
    winapi.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, ctypes.c_wchar_p("ImmersiveColorSet"), 0x2, 800,
                                      ctypes.byref(result))


# --- аппаратное планирование -----------------------------------------------------------------

class _ADAPTER(ctypes.Structure):
    _fields_ = [("handle", ctypes.c_uint32), ("luid", ctypes.c_uint32 * 2), ("sources", ctypes.c_uint32),
                ("precise", ctypes.c_uint32)]


class _ENUM(ctypes.Structure):
    _fields_ = [("count", ctypes.c_uint32), ("adapters", ctypes.POINTER(_ADAPTER))]


class _QUERY(ctypes.Structure):
    _fields_ = [("handle", ctypes.c_uint32), ("type", ctypes.c_uint32), ("data", ctypes.c_void_p),
                ("size", ctypes.c_uint32)]


def hags_caps() -> tuple[bool, bool]:
    """(видеокарта умеет аппаратное планирование, оно работает прямо сейчас)."""
    gdi = ctypes.WinDLL("gdi32")
    found = _ENUM()
    if gdi.D3DKMTEnumAdapters2(ctypes.byref(found)) or not found.count:
        return False, False
    adapters = (_ADAPTER * found.count)()
    found.adapters = adapters
    if gdi.D3DKMTEnumAdapters2(ctypes.byref(found)):
        return False, False
    able = working = False
    for adapter in adapters[:found.count]:
        caps = ctypes.c_uint32()
        query = _QUERY(adapter.handle, 70, ctypes.addressof(caps), 4)
        if gdi.D3DKMTQueryAdapterInfo(ctypes.byref(query)) == 0:
            able |= bool(caps.value & 1)
            working |= bool(caps.value & 2)
        gdi.D3DKMTCloseAdapter(ctypes.byref(ctypes.c_uint32(adapter.handle)))
    return able, working


def _hags_fits() -> bool:
    return hags_caps()[0]


CDM = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
ADVANCED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
DELIVERY = r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization"
BITS = r"SOFTWARE\Policies\Microsoft\Windows\BITS"
CALM = 4000  # килобит в секунду: полмегабайта, обновления браузера дойдут, а игра не заметит

TWEAKS: tuple[Tweak, ...] = (
    Tweak("game_mode", "games", "gamepad-2", (
        Value("HKCU", r"Software\Microsoft\GameBar", "AutoGameModeEnabled", 1, 0, missing=1),
        Value("HKCU", r"Software\Microsoft\GameBar", "AllowAutoGameMode", 1, 0, missing=1),
    ), recommended=True),
    Tweak("game_dvr", "games", "video-off", (
        Value("HKCU", r"System\GameConfigStore", "GameDVR_Enabled", 0, 1, missing=1),
        Value("HKCU", r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled", 0, 1, missing=1),
    ), recommended=True),
    Tweak("hags", "games", "gpu", (
        Value("HKLM", r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers", "HwSchMode", 2, 1),
    ), reboot=True, build=19041, fits=_hags_fits),
    WindowedGames("windowed", "games", "app-window", (
        Value("HKCU", r"Software\Microsoft\DirectX\UserGpuPreferences", "DirectXUserGlobalSettings",
              "SwapEffectUpgradeEnable=1;", None, SZ),
    ), recommended=True, build=22000),
    NvidiaProfile("nvidia", "games", "rocket", fits=nvidia.available),
    Tweak("mouse", "input", "mouse-pointer-2", (
        Value("HKCU", r"Control Panel\Mouse", "MouseSpeed", "0", "1", SZ),
        Value("HKCU", r"Control Panel\Mouse", "MouseThreshold1", "0", "6", SZ),
        Value("HKCU", r"Control Panel\Mouse", "MouseThreshold2", "0", "10", SZ),
    ), after=_mouse),
    Tweak("sticky", "input", "keyboard", (
        Value("HKCU", r"Control Panel\Accessibility\StickyKeys", "Flags", "506", "510", SZ),
        Value("HKCU", r"Control Panel\Accessibility\ToggleKeys", "Flags", "58", "62", SZ),
    ), recommended=True, after=_sticky),
    Tweak("delivery", "background", "cloud-download", (
        Value("HKLM", DELIVERY, "DODownloadMode", 0),
    ), recommended=True),
    Tweak("calm_updates", "background", "gauge", (
        Value("HKLM", DELIVERY, "DOPercentageMaxBackgroundBandwidth", 20),
        # у фоновой передачи есть расписание, поэтому предел стоит и в эти часы, и во все остальные
        Value("HKLM", BITS, "EnableBITSMaxBandwidth", 1),
        Value("HKLM", BITS, "MaxTransferRateOnSchedule", CALM),
        Value("HKLM", BITS, "MaxBandwidthValidFrom", 8),
        Value("HKLM", BITS, "MaxBandwidthValidTo", 17),
        Value("HKLM", BITS, "UseSystemMaximum", 0),
        Value("HKLM", BITS, "MaxTransferRateOffSchedule", CALM),
    ), recommended=True),
    Tweak("store_apps", "background", "layers", (
        Value("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\AppPrivacy", "LetAppsRunInBackground", 2),
    )),
    Tweak("widgets", "background", "panel-top", (
        Value("HKLM", r"SOFTWARE\Policies\Microsoft\Dsh", "AllowNewsAndInterests", 0),
    ), relogin=True, build=22000),
    Tweak("ads", "quiet", "megaphone-off", (
        Value("HKCU", CDM, "SystemPaneSuggestionsEnabled", 0, 1, missing=1),
        Value("HKCU", CDM, "SilentInstalledAppsEnabled", 0, 1, missing=1),
        Value("HKCU", CDM, "SoftLandingEnabled", 0, 1, missing=1),
        Value("HKCU", CDM, "SubscribedContent-338388Enabled", 0, 1, missing=1),
        Value("HKCU", CDM, "SubscribedContent-338389Enabled", 0, 1, missing=1),
        Value("HKCU", CDM, "SubscribedContent-353694Enabled", 0, 1, missing=1),
        Value("HKCU", CDM, "SubscribedContent-353696Enabled", 0, 1, missing=1),
        Value("HKCU", ADVANCED, "ShowSyncProviderNotifications", 0, 1, missing=1),
        Value("HKCU", ADVANCED, "Start_IrisRecommendations", 0, 1, missing=1),
    ), recommended=True),
    Tweak("web_search", "quiet", "search", (
        Value("HKCU", r"Software\Policies\Microsoft\Windows\Explorer", "DisableSearchBoxSuggestions", 1),
    ), relogin=True),
    Tweak("transparency", "look", "sparkles", (
        Value("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "EnableTransparency", 0, 1,
              missing=1),
    ), after=_colors),
    Tweak("menu_delay", "look", "zap", (
        Value("HKCU", r"Control Panel\Desktop", "MenuShowDelay", "0", "400", SZ, "400"),
    ), after=_menu),
)
BY_KEY = {tweak.key: tweak for tweak in TWEAKS}
GROUPS = ("games", "input", "background", "quiet", "look")


def build() -> int:
    return sys.getwindowsversion().build if sys.platform == "win32" else 0


def fitting() -> list[Tweak]:
    """Твики, которые есть смысл показывать на этом компьютере."""
    number, out = build(), []
    for tweak in TWEAKS:
        try:
            if number >= tweak.build and tweak.fits():
                out.append(tweak)
        except OSError:
            LOG.exception("Твик %s не проверился", tweak.key)
    return out


class TweakBox:
    """Включает и выключает твики, записывая исходное состояние в журнал."""

    def __init__(self, journal) -> None:
        self._journal = journal

    def set(self, key: str, on: bool) -> str:
        """Возвращает настоящее состояние после переключения."""
        tweak = BY_KEY[key]
        if on:
            before = tweak.snapshot()
            fresh = self._journal.active("tweak", key) is None
            ident = self._journal.open("tweak", key, before)
            try:
                tweak.enable()
            except Exception:
                if fresh:
                    tweak.restore(before)
                    self._journal.drop(ident)
                raise
        else:
            entry = self._journal.active("tweak", key)
            if entry:
                self.undo(entry)
                if tweak.state() == ON:
                    # твик работал ещё до Нигими, а человек просит выключить
                    tweak.disable()
            else:
                tweak.disable()
        state = tweak.state()
        if (state == ON) != on:
            raise OSError("Windows не приняла настройку")
        return state

    def undo(self, entry: dict) -> None:
        """Возвращает то, что было до Нигими."""
        BY_KEY[entry["key"]].restore(entry["before"])
        self._journal.close(entry["id"])
