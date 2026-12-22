"""Нагрузка железа. Процессор, память и сеть через psutil, видеокарта через NVML или счётчики Windows."""

from __future__ import annotations

import ctypes
import re
import time
from ctypes import wintypes as w

import psutil

from ..core import log
from . import pdh, registry, winapi

LOG = log.get("metrics")


class _UTIL(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _MEMORY(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class Nvidia:
    """Видеокарта NVIDIA через библиотеку её же драйвера."""

    HOT = 0x20 | 0x40  # драйвер сам сбросил частоты из-за нагрева

    def __init__(self) -> None:
        self._lib = ctypes.CDLL(winapi.system_exe("nvml.dll"))
        if self._lib.nvmlInit_v2():
            raise OSError("NVML не запустился")
        self._device = ctypes.c_void_p()
        if self._lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self._device)):
            raise OSError("NVML не нашёл видеокарту")

    def read(self) -> dict:
        util, temp, memory, why = _UTIL(), ctypes.c_uint(), _MEMORY(), ctypes.c_ulonglong()
        ok = self._lib.nvmlDeviceGetUtilizationRates(self._device, ctypes.byref(util)) == 0
        hot = self._lib.nvmlDeviceGetTemperature(self._device, 0, ctypes.byref(temp)) == 0
        space = self._lib.nvmlDeviceGetMemoryInfo(self._device, ctypes.byref(memory)) == 0
        try:
            slowed = self._lib.nvmlDeviceGetCurrentClocksThrottleReasons(self._device, ctypes.byref(why)) == 0
        except AttributeError:  # в очень старых драйверах такой функции нет
            slowed = False
        return {"load": float(util.gpu) if ok else -1.0, "temp": float(temp.value) if hot else 0.0,
                "used": memory.used if space else 0, "total": memory.total if space else 0,
                "hot": slowed and bool(why.value & self.HOT)}

    def close(self) -> None:
        self._lib.nvmlShutdown()


class AnyGpu:
    """Любая видеокарта: те же счётчики, что в диспетчере задач. Температуры тут нет."""

    def __init__(self) -> None:
        self._query = pdh.Query()
        self._load = self._query.add(r"\GPU Engine(*engtype_3D)\Utilization Percentage")
        self._memory = self._query.add(r"\GPU Adapter Memory(*)\Dedicated Usage")
        self._total = gpu_card()[1]
        if self._load is None:
            self.close()
            raise OSError("нет счётчика видеокарты")
        self._query.collect()

    def read(self) -> dict:
        self._query.collect()
        engines: dict[str, float] = {}
        for name, value in self._query.values(self._load):
            place = re.search(r"luid_\w+?_phys_\d+_eng_\d+", name)
            key = place.group(0) if place else name
            engines[key] = engines.get(key, 0.0) + value
        used = max((value for _, value in self._query.values(self._memory)), default=0.0)
        return {"load": min(100.0, max(engines.values(), default=0.0)), "temp": 0.0, "used": int(used),
                "total": self._total, "hot": False}

    def close(self) -> None:
        self._query.close()


class Strain:
    """Признаки того, что игре чего-то не хватает: диск занят, Windows подкачивает память с диска."""

    def __init__(self) -> None:
        self._query = pdh.Query()
        self._idle = self._query.add(r"\PhysicalDisk(*)\% Idle Time")
        self._pages = self._query.add(r"\Memory\Pages Input/sec")
        self._query.collect()

    def read(self) -> dict:
        self._query.collect()
        idle = [value for name, value in self._query.values(self._idle) if name != "_Total"]
        pages = [value for _, value in self._query.values(self._pages)]
        return {"disk": max(0.0, 100.0 - min(idle)) if idle else 0.0, "paging": pages[0] if pages else 0.0,
                "commit": commit_share()}

    def close(self) -> None:
        self._query.close()


class _MEMORYSTATUS(ctypes.Structure):
    _fields_ = [("length", w.DWORD), ("load", w.DWORD), ("total", ctypes.c_uint64), ("free", ctypes.c_uint64),
                ("page_total", ctypes.c_uint64), ("page_free", ctypes.c_uint64), ("virtual", ctypes.c_uint64),
                ("virtual_free", ctypes.c_uint64), ("extended", ctypes.c_uint64)]


def commit_share() -> float:
    """Сколько процентов памяти вместе с файлом подкачки уже обещано программам. Около 100 игры вылетают."""
    state = _MEMORYSTATUS()
    state.length = ctypes.sizeof(state)
    if not winapi.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)) or not state.page_total:
        return 0.0
    return 100.0 * (state.page_total - state.page_free) / state.page_total


def cpu_name() -> str:
    value = registry.read("HKLM", r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString")
    text = value[0] if value else ""
    text = re.sub(r"\((R|TM|C)\)|\bCPU\b|@.*$|\d+th Gen|Processor|\d+-Core", " ", text)
    return re.sub(r"\s+", " ", text).strip().removeprefix("Intel ").removeprefix("AMD ")


def gpu_card() -> tuple[str, int]:
    """Название и память самой мощной видеокарты: у неё памяти больше всего."""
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
    return best.removeprefix("NVIDIA ").removeprefix("AMD "), max(0, size)


class Metrics:
    """Один замер за вызов read()."""

    def __init__(self) -> None:
        self.cpu_name = cpu_name()
        self.gpu_name = gpu_card()[0]
        self._gpu = None
        self._strain = None
        for kind in (Nvidia, AnyGpu):
            try:
                self._gpu = kind()
                break
            except (OSError, AttributeError) as exc:
                LOG.info("Видеокарта через %s недоступна: %s", kind.__name__, exc)
        try:
            self._strain = Strain()
        except (OSError, AttributeError) as exc:
            LOG.info("Счётчики диска недоступны: %s", exc)
        psutil.cpu_percent(percpu=True)
        self._net = psutil.net_io_counters()
        self._at = time.monotonic()

    def read(self) -> dict:
        memory = psutil.virtual_memory()
        net, now = psutil.net_io_counters(), time.monotonic()
        span = max(0.05, now - self._at)
        down = max(0, net.bytes_recv - self._net.bytes_recv) / span
        up = max(0, net.bytes_sent - self._net.bytes_sent) / span
        self._net, self._at = net, now
        gpu = {"load": -1.0, "temp": 0.0, "used": 0, "total": 0, "hot": False}
        if self._gpu:
            try:
                gpu = self._gpu.read()
            except OSError:
                LOG.exception("Видеокарта перестала отвечать")
                self._gpu = None
        cores = psutil.cpu_percent(percpu=True) or [0.0]
        strain = self._strain.read() if self._strain else {"disk": 0.0, "paging": 0.0, "commit": 0.0}
        return {
            "cpu": sum(cores) / len(cores), "core": max(cores), "ram": memory.percent,
            "ram_used": memory.total - memory.available, "ram_total": memory.total, "down": down, "up": up,
            "gpu": gpu["load"], "gpu_temp": gpu["temp"], "gpu_used": gpu["used"], "gpu_total": gpu["total"],
            "gpu_hot": gpu["hot"], **strain,
        }

    def close(self) -> None:
        for part in (self._gpu, self._strain):
            if part:
                part.close()
        self._gpu = self._strain = None
