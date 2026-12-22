"""Нагрузка железа. Процессор, память и сеть через psutil, видеокарта через NVML или счётчики Windows."""

from __future__ import annotations

import ctypes
import re
import time
from ctypes import wintypes as w

import psutil

from ..core import log
from . import registry, winapi

LOG = log.get("metrics")


class _UTIL(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _MEMORY(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class Nvidia:
    """Видеокарта NVIDIA через библиотеку её же драйвера."""

    def __init__(self) -> None:
        self._lib = ctypes.CDLL(winapi.system_exe("nvml.dll"))
        if self._lib.nvmlInit_v2():
            raise OSError("NVML не запустился")
        self._device = ctypes.c_void_p()
        if self._lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self._device)):
            raise OSError("NVML не нашёл видеокарту")

    def read(self) -> dict:
        util, temp, memory = _UTIL(), ctypes.c_uint(), _MEMORY()
        ok = self._lib.nvmlDeviceGetUtilizationRates(self._device, ctypes.byref(util)) == 0
        hot = self._lib.nvmlDeviceGetTemperature(self._device, 0, ctypes.byref(temp)) == 0
        space = self._lib.nvmlDeviceGetMemoryInfo(self._device, ctypes.byref(memory)) == 0
        return {"load": float(util.gpu) if ok else -1.0, "temp": float(temp.value) if hot else 0.0,
                "used": memory.used if space else 0, "total": memory.total if space else 0}

    def close(self) -> None:
        self._lib.nvmlShutdown()


class _VALUE(ctypes.Structure):
    _fields_ = [("status", ctypes.c_uint32), ("value", ctypes.c_double)]


class _ITEM(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar_p), ("value", _VALUE)]


class AnyGpu:
    """Любая видеокарта: те же счётчики, что в диспетчере задач. Температуры тут нет."""

    PATH = r"\GPU Engine(*engtype_3D)\Utilization Percentage"

    def __init__(self) -> None:
        self._pdh = ctypes.WinDLL("pdh")
        self._pdh.PdhAddEnglishCounterW.argtypes = [w.HANDLE, w.LPCWSTR, ctypes.c_size_t, ctypes.c_void_p]
        self._query, self._counter = w.HANDLE(), w.HANDLE()
        if self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)):
            raise OSError("счётчики Windows не открылись")
        if self._pdh.PdhAddEnglishCounterW(self._query, self.PATH, 0, ctypes.byref(self._counter)):
            self.close()
            raise OSError("нет счётчика видеокарты")
        self._pdh.PdhCollectQueryData(self._query)

    def read(self) -> dict:
        self._pdh.PdhCollectQueryData(self._query)
        size, count = w.DWORD(0), w.DWORD(0)
        self._pdh.PdhGetFormattedCounterArrayW(self._counter, 0x200, ctypes.byref(size), ctypes.byref(count), None)
        engines: dict[str, float] = {}
        if size.value:
            buf = ctypes.create_string_buffer(size.value)
            if not self._pdh.PdhGetFormattedCounterArrayW(self._counter, 0x200, ctypes.byref(size),
                                                          ctypes.byref(count), buf):
                for item in ctypes.cast(buf, ctypes.POINTER(_ITEM * count.value)).contents:
                    if item.value.status in (0, 1):
                        place = re.search(r"luid_\w+?_phys_\d+_eng_\d+", item.name or "")
                        key = place.group(0) if place else item.name
                        engines[key] = engines.get(key, 0.0) + item.value.value
        return {"load": min(100.0, max(engines.values(), default=0.0)), "temp": 0.0, "used": 0, "total": 0}

    def close(self) -> None:
        self._pdh.PdhCloseQuery(self._query)


def cpu_name() -> str:
    value = registry.read("HKLM", r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString")
    text = value[0] if value else ""
    text = re.sub(r"\((R|TM|C)\)|\bCPU\b|@.*$|\d+th Gen|Processor|\d+-Core", " ", text)
    return re.sub(r"\s+", " ", text).strip().removeprefix("Intel ").removeprefix("AMD ")


def gpu_name() -> str:
    """Название видеокарты с самым большим объёмом памяти."""
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    best, size = "", -1
    for sub in registry.subkeys("HKLM", base):
        if not sub.isdigit():
            continue
        name = registry.read("HKLM", f"{base}\\{sub}", "DriverDesc")
        memory = registry.read("HKLM", f"{base}\\{sub}", "HardwareInformation.qwMemorySize")
        amount = memory[0] if memory and isinstance(memory[0], int) else 0
        if name and amount > size:
            best, size = name[0], amount
    return best.removeprefix("NVIDIA ").removeprefix("AMD ")


class Metrics:
    """Один замер за вызов read()."""

    def __init__(self) -> None:
        self.cpu_name = cpu_name()
        self.gpu_name = gpu_name()
        self._gpu = None
        for kind in (Nvidia, AnyGpu):
            try:
                self._gpu = kind()
                break
            except (OSError, AttributeError) as exc:
                LOG.info("Видеокарта через %s недоступна: %s", kind.__name__, exc)
        psutil.cpu_percent()
        self._net = psutil.net_io_counters()
        self._at = time.monotonic()

    def read(self) -> dict:
        memory = psutil.virtual_memory()
        net, now = psutil.net_io_counters(), time.monotonic()
        span = max(0.05, now - self._at)
        down = max(0, net.bytes_recv - self._net.bytes_recv) / span
        up = max(0, net.bytes_sent - self._net.bytes_sent) / span
        self._net, self._at = net, now
        gpu = {"load": -1.0, "temp": 0.0, "used": 0, "total": 0}
        if self._gpu:
            try:
                gpu = self._gpu.read()
            except OSError:
                LOG.exception("Видеокарта перестала отвечать")
                self._gpu = None
        return {
            "cpu": psutil.cpu_percent(), "ram": memory.percent, "ram_used": memory.total - memory.available,
            "ram_total": memory.total, "down": down, "up": up, "gpu": gpu["load"], "gpu_temp": gpu["temp"],
            "gpu_used": gpu["used"], "gpu_total": gpu["total"],
        }

    def close(self) -> None:
        if self._gpu:
            self._gpu.close()
            self._gpu = None
