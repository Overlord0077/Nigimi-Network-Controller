"""Профиль драйвера NVIDIA: то же, что «Управление параметрами 3D», но в один щелчок."""

from __future__ import annotations

import ctypes

from . import winapi

FUNCTIONS = {
    "Initialize": 0x0150E828, "Unload": 0xD22BDD7E, "CreateSession": 0x0694D52E, "DestroySession": 0xDAD9CFF8,
    "LoadSettings": 0x375DBD6B, "SaveSettings": 0xFCBC7E14, "GetBaseProfile": 0xDA8466A0,
    "SetSetting": 0x577DD202, "GetSetting": 0x73BF8338, "DeleteProfileSetting": 0xE4A26362,
}
PSTATE = 0x1057EB71  # режим электропитания: 1 = максимальная производительность
PRERENDER = 0x007BA09E  # кадров в очереди: 1 = низкая задержка
WANTED = {PSTATE: 1, PRERENDER: 1}
NOT_FOUND = -160


class SETTING(ctypes.Structure):
    """NVDRS_SETTING_V1 для настроек-чисел."""

    _pack_ = 4
    _fields_ = [
        ("version", ctypes.c_uint32), ("settingName", ctypes.c_uint16 * 2048), ("settingId", ctypes.c_uint32),
        ("settingType", ctypes.c_uint32), ("settingLocation", ctypes.c_uint32), ("isCurrentPredefined", ctypes.c_uint32),
        ("isPredefinedValid", ctypes.c_uint32), ("predefinedValue", ctypes.c_uint32),
        ("_predefinedRest", ctypes.c_uint8 * 4096), ("currentValue", ctypes.c_uint32),
        ("_currentRest", ctypes.c_uint8 * 4096),
    ]


class NvidiaError(OSError):
    pass


class _Session:
    def __init__(self) -> None:
        lib = ctypes.CDLL(winapi.system_exe("nvapi64.dll"))
        lib.nvapi_QueryInterface.restype = ctypes.c_void_p
        lib.nvapi_QueryInterface.argtypes = [ctypes.c_uint32]
        self._lib = lib
        self._call("Initialize")
        self.handle, self.profile = ctypes.c_void_p(), ctypes.c_void_p()
        self._call("CreateSession", ctypes.byref(self.handle))
        self._call("LoadSettings", self.handle)
        self._call("GetBaseProfile", self.handle, ctypes.byref(self.profile))

    def _raw(self, name: str, *args) -> int:
        address = self._lib.nvapi_QueryInterface(FUNCTIONS[name])
        if not address:
            raise NvidiaError(f"в драйвере NVIDIA нет функции {name}")
        return ctypes.CFUNCTYPE(ctypes.c_int, *([ctypes.c_void_p] * len(args)))(address)(
            *(ctypes.cast(a, ctypes.c_void_p) if not isinstance(a, (int, ctypes.c_void_p)) else a for a in args))

    def _call(self, name: str, *args) -> None:
        code = self._raw(name, *args)
        if code:
            raise NvidiaError(f"NVIDIA {name}: ошибка {code}")

    def get(self, number: int) -> int | None:
        """Своё значение в общем профиле или None, если стоит обычное."""
        setting = SETTING()
        setting.version = ctypes.sizeof(SETTING) | (1 << 16)
        code = self._raw("GetSetting", self.handle, self.profile, number, ctypes.byref(setting))
        if code == NOT_FOUND:
            return None
        if code:
            raise NvidiaError(f"NVIDIA GetSetting: ошибка {code}")
        return None if setting.isCurrentPredefined else setting.currentValue

    def set(self, number: int, value: int) -> None:
        setting = SETTING()
        setting.version = ctypes.sizeof(SETTING) | (1 << 16)
        setting.settingId = number
        setting.settingType = 0
        setting.currentValue = value
        self._call("SetSetting", self.handle, self.profile, ctypes.byref(setting))

    def drop(self, number: int) -> None:
        code = self._raw("DeleteProfileSetting", self.handle, self.profile, number)
        if code not in (0, NOT_FOUND):
            raise NvidiaError(f"NVIDIA DeleteProfileSetting: ошибка {code}")

    def save(self) -> None:
        self._call("SaveSettings", self.handle)

    def close(self) -> None:
        if self.handle:
            self._raw("DestroySession", self.handle)
        self._raw("Unload")


def available() -> bool:
    try:
        _Session().close()
        return True
    except OSError:
        return False


def read() -> dict[str, int | None]:
    session = _Session()
    try:
        return {str(number): session.get(number) for number in WANTED}
    finally:
        session.close()


def write(values: dict[str, int | None]) -> None:
    """None возвращает настройку к обычной."""
    session = _Session()
    try:
        for number, value in values.items():
            if value is None:
                session.drop(int(number))
            else:
                session.set(int(number), value)
        session.save()
    finally:
        session.close()
    if read() != values:
        raise NvidiaError("драйвер NVIDIA не сохранил настройки")
