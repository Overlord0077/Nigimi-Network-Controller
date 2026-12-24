"""Места видеокарт и процессоров относительно лучших домашних 2026–2027 года.

Видеокарты: кадры в 1440p, RTX 5090 = 100. Процессоры: кадры в 1080p с самой быстрой видеокартой,
Ryzen 7 9850X3D = 100. Опора: сводные таблицы Tom's Hardware (осень 2026). Модели, которых там уже нет,
пересчитаны через общие с прежними таблицами карты, поэтому их место примерное.
"""

from __future__ import annotations

import re

GPU = {
    # NVIDIA
    "RTX 5090": 100, "RTX 5090 D": 98, "RTX 4090": 85.7, "RTX 4090 D": 81, "RTX 5080": 76.7, "RTX 4080 SUPER": 70.9,
    "RTX 4080": 70.3, "RTX 5070 TI": 69.8, "RTX 4070 TI SUPER": 62.1, "RTX 3090 TI": 59.7, "RTX 4070 TI": 58.6, "RTX 5070": 57.6,
    "RTX 3090": 54.7, "RTX 4070 SUPER": 54.5, "RTX 3080 TI": 53.3, "RTX 3080": 49, "RTX 4070": 46.5, "RTX 5060 TI 16": 43.9,
    "RTX 5060 TI": 41, "RTX 3070 TI": 40, "RTX 4060 TI 16": 36.2, "RTX 5060": 35.8, "RTX 4060 TI": 35.2, "RTX 3070": 34.8,
    "RTX 2080 TI": 34.8, "TITAN RTX": 35.8, "RTX 3060 TI": 30.5, "RTX 2080 SUPER": 30, "RTX 4060": 28.4, "RTX 2080": 28.1,
    "RTX 5050": 27.1, "RTX 2070 SUPER": 26.8, "RTX 3060": 25, "RTX 3060 8": 21.5, "GTX 1080 TI": 24, "RTX 2070": 23.9,
    "RTX 2060 SUPER": 22.8, "RTX 2060": 19.8, "RTX 2060 12": 21, "GTX 1080": 19.5, "GTX 1070 TI": 18, "RTX 3050": 17.8,
    "RTX 3050 6": 14.5, "GTX 1660 SUPER": 16.8, "GTX 1660 TI": 16.8, "GTX 1070": 15.8, "GTX 1660": 14.8, "GTX 980 TI": 13.3,
    "GTX 1650 SUPER": 12, "GTX 1060": 11.5, "GTX 1060 3": 9.3, "GTX 980": 10.8, "GTX 1650 TI": 10.5, "GTX 1650": 9.2, "GTX 970": 9.2,
    "GTX 780 TI": 8, "GTX 1050 TI": 7, "GTX 780": 6.6, "GTX 960": 6, "GTX 1050": 5.2, "GTX 950": 5, "GTX 770": 5, "GTX 680": 4.6,
    "GTX 760": 4, "GTX 750 TI": 4, "GTX 670": 4.2, "GTX 660": 3.2, "GTX 750": 3.4, "GT 1030": 2.9, "GT 730": 1, "GT 710": 0.6,
    # NVIDIA в ноутбуках
    "RTX 5090 LAPTOP": 58, "RTX 5080 LAPTOP": 52, "RTX 4090 LAPTOP": 50, "RTX 5070 TI LAPTOP": 46, "RTX 4080 LAPTOP": 43,
    "RTX 5070 LAPTOP": 39.5, "RTX 3080 TI LAPTOP": 36, "RTX 5060 LAPTOP": 33, "RTX 3080 LAPTOP": 32, "RTX 4070 LAPTOP": 31.5,
    "RTX 3070 TI LAPTOP": 29, "RTX 3070 LAPTOP": 27, "RTX 4060 LAPTOP": 26.5, "RTX 5050 LAPTOP": 25, "RTX 3060 LAPTOP": 22,
    "RTX 4050 LAPTOP": 20, "RTX 3050 TI LAPTOP": 13, "RTX 3050 LAPTOP": 11.5, "RTX 3050 6 LAPTOP": 13, "RTX 2050": 10,
    "MX570": 8, "MX550": 5.5, "MX450": 5, "MX350": 3.8, "MX330": 3, "MX250": 2.8, "MX150": 2.8, "MX230": 2,
    # AMD
    "RX 7900 XTX": 73.1, "RX 9070 XT": 69.7, "RX 7900 XT": 64.6, "RX 9070": 62.1, "RX 7900 GRE": 55, "RX 6950 XT": 53.5,
    "RX 9070 GRE": 51.8, "RX 7800 XT": 50.7, "RX 6900 XT": 50.2, "RX 6800 XT": 47.6, "RX 7700 XT": 43.4, "RX 6800": 42,
    "RX 9060 XT 16": 40.2, "RX 9060 XT": 37.3, "RX 6750 XT": 34.4, "RX 6700 XT": 32.5, "RX 9060": 32, "RX 7600 XT": 30,
    "RX 6700": 28.5, "RX 7600": 27.2, "RADEON VII": 26.5, "RX 5700 XT": 25.5, "RX 6650 XT": 25, "RX 6600 XT": 24.3, "RX 5700": 22.9,
    "RX 6600": 20.5, "RX 5600 XT": 20.5, "RX VEGA 64": 20.5, "RX VEGA 56": 18.3, "RX 590": 14, "RX 5500 XT": 14, "RX 5500 XT 4": 12,
    "RX 580": 13, "RX 580 2048SP": 11.3, "RX 480": 12.6, "R9 FURY X": 12.8, "R9 FURY": 12, "R9 390X": 11.6, "R9 390": 11,
    "R9 290X": 11, "R9 290": 10.4, "RX 6500 XT": 10.5, "RX 570": 10.5, "RX 470": 10.3, "RX 6400": 8.3, "R9 380": 7, "R9 280X": 6.6,
    "RX 560": 5.4, "RX 460": 4.6, "R9 270X": 4.6, "R7 370": 4.4, "RX 550": 3.5, "R7 250": 1.4,
    # Intel
    "ARC B580": 30.3, "ARC B570": 26.5, "ARC A770": 26, "ARC A750": 24, "ARC A580": 22, "ARC A380": 9.5, "ARC A310": 6.5,
    # внутри процессора
    "8060S": 26, "8050S": 22, "890M": 9, "ARC 140V": 8.5, "ARC 140T": 8.5, "ARC 130V": 7.5, "ARC 130T": 7.5, "880M": 8, "780M": 7.5,
    "ARC": 6.5, "760M": 6.3, "680M": 6.3, "740M": 4, "660M": 4, "610M": 1.7, "VEGA 11": 3, "VEGA 10": 2.8, "VEGA 8": 2.8, "VEGA 7": 2.8,
    "VEGA 6": 2.2, "VEGA 3": 1.3, "RADEON": 2.8, "IRIS XE": 3, "IRIS PLUS": 1.6, "UHD 770": 1.3, "UHD 750": 1.2, "UHD 730": 1,
    "UHD 630": 0.8, "UHD 620": 0.6, "UHD 610": 0.4, "UHD 600": 0.3, "UHD": 1, "HD 630": 0.7, "HD 620": 0.6, "HD 530": 0.6,
    "HD 520": 0.5, "HD 4600": 0.5, "HD 4400": 0.4, "HD 4000": 0.3, "HD": 0.4, "INTEL": 1,
}

CPU = {
    # Intel Core i, цифры с буквой K отдельно от обычных
    "14900K": 78.2, "14700K": 76.4, "14600K": 72.8, "13900K": 76.8, "13700K": 75.8, "13600K": 70.9, "12900K": 69, "12700K": 65.8,
    "12600K": 60.8, "14900": 74, "14700": 72, "14600": 65, "14500": 62, "14400": 58, "14100": 50, "13900": 73, "13700": 71, "13600": 64,
    "13500": 61, "13400": 57, "13100": 49.5, "12900": 65, "12700": 62, "12600": 55, "12500": 54, "12400": 52.5, "12300": 50,
    "12100": 49, "11900K": 56, "11700K": 53, "11600K": 51, "11900": 54, "11700": 51, "11600": 50, "11500": 49, "11400": 48,
    "10900K": 54, "10850K": 53, "10700K": 52, "10600K": 49, "10900": 52, "10700": 50, "10600": 47, "10500": 46, "10400": 45,
    "10320": 43.5, "10300": 43, "10105": 40.5, "10100": 40, "9900K": 49, "9700K": 46, "9600K": 42, "9900": 47, "9700": 44, "9600": 41,
    "9500": 39.5, "9400": 38, "9350K": 35, "9100": 32, "8700K": 44, "8600K": 41, "8350K": 33, "8700": 42, "8600": 39.5, "8500": 38,
    "8400": 37.5, "8300": 32, "8100": 31, "7700K": 37, "7600K": 31, "7700": 35, "7600": 30, "7500": 29, "7400": 27.5, "7350K": 27,
    "7100": 23, "6700K": 35, "6600K": 29.5, "6700": 32.5, "6600": 28, "6500": 27, "6400": 25, "6100": 21, "4790K": 32, "4770K": 30,
    "4690K": 26.5, "4670K": 25.5, "4790": 30, "4770": 29, "4690": 25.5, "4670": 25, "4590": 24.5, "4570": 24, "4460": 23, "4440": 22.5,
    "4430": 22, "4170": 18, "4160": 18, "4130": 17, "3770K": 28, "3770": 27, "3570K": 23.5, "3570": 22.5, "3550": 22, "3470": 21.5,
    "3450": 21, "3330": 20, "3240": 14.5, "3220": 14, "2700K": 25, "2600K": 24.5, "2600": 24, "2500K": 20.5, "2500": 20, "2400": 19,
    "2120": 12, "2100": 11.5,
    # Intel Core Ultra
    "ULTRA 285K": 71.8, "ULTRA 270K PLUS": 77.5, "ULTRA 265K": 70.3, "ULTRA 250K PLUS": 73.3, "ULTRA 245K": 67.1, "ULTRA 285": 69,
    "ULTRA 265": 68, "ULTRA 245": 65.5, "ULTRA 235": 65, "ULTRA 225": 62.5,
    # AMD Ryzen
    "R 9850X3D": 100, "R 9800X3D": 97, "R 9950X3D": 95.7, "R 9900X3D": 86.9, "R 7800X3D": 85.6, "R 7950X3D": 83.9, "R 7600X3D": 80.6,
    "R 7900X3D": 77.1, "R 9950X": 76.9, "R 5800X3D": 75, "R 9700X": 74.5, "R 9900X": 73.9, "R 9600X": 72.6, "R 7950X": 71,
    "R 5700X3D": 71, "R 7700X": 70.6, "R 9600": 70, "R 5600X3D": 69.5, "R 7900X": 69.2, "R 7700": 69, "R 7900": 68, "R 7600X": 67.3,
    "R 5500X3D": 65, "R 7600": 64.5, "R 7500F": 63, "R 7400F": 60, "R 5950X": 57, "R 5900X": 57, "R 5900XT": 57, "R 5800XT": 57,
    "R 5800X": 56, "R 5700X": 55, "R 5600XT": 54, "R 5600X": 53.5, "R 5600T": 53, "R 5600": 52, "R 5600F": 51, "R 8700G": 52,
    "R 8700F": 52, "R 8600G": 49, "R 8500G": 45, "R 8400F": 47, "R 8300G": 41, "R 5700": 47, "R 5700G": 46, "R 5600GT": 45, "R 5500": 45,
    "R 5500GT": 44, "R 5600G": 44, "R 5300G": 41, "R 4600G": 39, "R 4500": 38, "R 4100": 34, "R 3950X": 47, "R 3900X": 47, "R 3900XT": 47.5,
    "R 3800X": 45.5, "R 3800XT": 46, "R 3700X": 45, "R 3600XT": 44.5, "R 3600X": 44, "R 3600": 43, "R 3500X": 40, "R 3500": 38,
    "R 3300X": 41, "R 3100": 35, "R 3400G": 28, "R 3200G": 26, "R 2700X": 37, "R 2700": 34.5, "R 2600X": 36, "R 2600": 34, "R 2500X": 31,
    "R 2400G": 27, "R 2300X": 29, "R 2200G": 24, "R 1800X": 33, "R 1700X": 32.5, "R 1700": 31, "R 1600X": 32, "R 1600": 30.5,
    "R 1500X": 27, "R 1400": 25.5, "R 1300X": 24, "R 1200": 22,
    "FX 9590": 21, "FX 8350": 19, "FX 8320": 18, "FX 8300": 17.5, "FX 6350": 16, "FX 6300": 15, "FX 4300": 12,
}
# серверные Xeon на домашних сборках: у одного поколения разница между моделями невелика
XEON = {"": 20, "V2": 23, "V3": 27, "V4": 27.5}

# Доли игроков Steam, ноябрь 2026, проценты (store.steampowered.com/hwsurvey)
STEAM_CARDS = {
    "RTX 5070": 3.91, "RTX 3060": 3.74, "RTX 4060 LAPTOP": 3.61, "RTX 4060": 3.44, "RTX 3050": 3.26, "RTX 5060": 3.20, "RTX 5060 TI": 2.74,
    "RTX 5060 LAPTOP": 2.70, "GTX 1650": 2.41, "RTX 4060 TI": 2.22, "RTX 3060 TI": 2.10, "RTX 3070": 1.96, "RTX 5070 TI": 1.95,
    "RTX 5080": 1.84, "RTX 4050 LAPTOP": 1.81, "IRIS XE": 1.77, "RTX 3060 LAPTOP": 1.75, "RADEON": 3.18, "RTX 4070": 1.68,
    "RX 9070 XT": 1.68, "RTX 2060": 1.58, "GTX 1060": 1.43, "RTX 4070 SUPER": 1.42, "RTX 3080": 1.37, "GTX 1660 SUPER": 1.36, "UHD": 1.95,
    "GTX 1050 TI": 1.12, "RTX 4070 LAPTOP": 0.93, "RX 9060 XT": 0.92, "RTX 3070 TI": 0.90, "RTX 4070 TI": 0.88, "GTX 1660 TI": 0.86,
    "RX 6600": 0.84, "RTX 3050 6 LAPTOP": 0.77, "RTX 5070 LAPTOP": 0.75, "RTX 4070 TI SUPER": 0.73, "RTX 2060 SUPER": 0.73,
    "RTX 4090": 0.71, "RTX 2070 SUPER": 0.68, "RTX 4080": 0.67, "RX 7800 XT": 0.63, "RTX 4080 SUPER": 0.62, "RTX 3050 TI LAPTOP": 0.61,
    "INTEL": 0.61, "GTX 1070": 0.61, "RX 580 2048SP": 0.58, "RX 580": 0.56, "RX 6700 XT": 0.56, "RX 5700 XT": 0.55, "RTX 3080 TI": 0.54,
    "RX 7600": 0.54, "RTX 5050 LAPTOP": 0.52, "GTX 1050": 0.52, "RTX 2050": 0.49, "RTX 5070 TI LAPTOP": 0.45, "GTX 1660": 0.45,
    "UHD 620": 0.43, "RTX 5090": 0.43, "RTX 2070": 0.43, "RX 7900 XTX": 0.42, "RTX 3070 LAPTOP": 0.42, "GTX 1080": 0.39, "RX 570": 0.36,
    "RTX 3090": 0.35, "GTX 1650 TI": 0.35, "RTX 3050 LAPTOP": 0.34, "RX 7900 XT": 0.33, "780M": 0.33, "GTX 1080 TI": 0.30, "VEGA 8": 0.29,
    "ARC": 0.29, "RX 6600 XT": 0.28, "RTX 5050": 0.27, "GTX 1650 SUPER": 0.27, "UHD 630": 0.26, "RX 6650 XT": 0.25, "RX 6750 XT": 0.25,
    "RTX 2080 SUPER": 0.25, "RX 7700 XT": 0.24, "RX 6800 XT": 0.24, "RX 9070": 0.24, "RTX 2080 TI": 0.22, "RTX 3070 TI LAPTOP": 0.22,
    "RTX 2080": 0.21, "RX 550": 0.21, "GT 1030": 0.20, "GTX 1070 TI": 0.20, "HD 520": 0.19, "HD 620": 0.18, "RX 6500 XT": 0.18,
    "GTX 970": 0.18, "VEGA 3": 0.18, "RTX 4080 LAPTOP": 0.18, "GTX 750 TI": 0.16, "GTX 960": 0.16, "HD 4600": 0.16, "RX 6800": 0.16,
    "RX 6900 XT": 0.16,
}
STEAM_RAM = {4: 1.29, 8: 7.26, 12: 2.40, 16: 41.39, 24: 2.35, 32: 37.38, 48: 1.18, 64: 3.98, 96: 0.61}
STEAM_VRAM = {0.1: 1.81, 0.5: 1.29, 1: 0.64, 2: 2.71, 3: 0.73, 4: 5.62, 6: 7.11, 8: 35.01, 10: 1.84, 11: 0.72, 12: 20.81, 16: 17.07,
              20: 0.50, 24: 2.32}
STEAM_CORES = {2: 2.71, 4: 12.14, 6: 27.13, 8: 29.00, 10: 7.47, 12: 4.96, 14: 4.78, 16: 5.92, 20: 2.21, 24: 2.97}
# экраны по числу точек, в миллионах
STEAM_SCREEN = {1.05: 2.15, 2.07: 49.92, 2.30: 3.05, 3.69: 22.25, 4.10: 5.37, 4.95: 3.27, 8.29: 5.11}


def _near(key: str, gigabytes: float) -> str:
    """У карты с тем же именем бывает другой объём памяти и другая скорость."""
    laptop = " LAPTOP" if key.endswith(" LAPTOP") else ""
    sized = f"{key.removesuffix(' LAPTOP')} {round(gigabytes)}{laptop}"
    return sized if sized in GPU else key


def gpu_key(name: str, memory: int = 0) -> str:
    """Под каким именем карта стоит в таблице. Пусто: такой карты тут нет."""
    text = re.sub(r"\((R|TM|C)\)|[®™]|NVIDIA|GEFORCE|\bAMD\b|\bSERIES\b|\bGRAPHICS\b|\bGPU\b|\bWITH\b|\bDESIGN\b", " ", name.upper())
    text = re.sub(r"\b(\d+)\s?GB\b", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    small = bool(re.search(r"\b(LAPTOP|MOBILE|MAX-?Q)\b", text))
    text = re.sub(r"\s+", " ", re.sub(r"\b(LAPTOP|MOBILE|MAX-?Q)\b", " ", text)).strip()
    text = text.removeprefix("INTEL ") or "INTEL"
    if text.startswith("RADEON ") and text not in GPU:
        text = text.removeprefix("RADEON ")
    if small and f"{text} LAPTOP" in GPU:
        text += " LAPTOP"
    text = _near(text, memory / 1024 ** 3)
    return text if text in GPU else ""


def gpu(name: str, memory: int = 0) -> tuple[float, bool]:
    """(место от 0 до 100, точно ли). Незнакомую карту оценивает по объёму памяти."""
    key = gpu_key(name, memory)
    if key:
        small = bool(re.search(r"laptop|mobile|max-?q", name, re.I)) and not key.endswith("LAPTOP") and key != "RTX 2050"
        return GPU[key] * (0.75 if small else 1), not small
    mobile = re.search(r"RX (\d{4})M?( XT)?S?\b", name.upper())
    if mobile and f"RX {mobile[1]}{mobile[2] or ''}" in GPU:
        return GPU[f"RX {mobile[1]}{mobile[2] or ''}"] * 0.85, False
    size = memory / 1024 ** 3
    return next((place for least, place in ((23, 60), (15, 45), (11, 35), (7.5, 25), (5.5, 15), (3.5, 9), (1.5, 3)) if size >= least), 1), False


def rays(name: str) -> bool:
    """Умеет ли карта трассировку лучей сама, а не силами процессора."""
    return bool(re.search(r"\bRTX\b|\bRX (6|7|9)\d{3}|\bArc\b|\b(6[68]|7[468]|8[89])0M\b|80[56]0S", name, re.I))


def inner(name: str) -> bool:
    """Карта внутри процессора, без своей памяти."""
    key = gpu_key(name)
    return key in GPU and list(GPU).index(key) >= list(GPU).index("8060S")


def cpu_key(name: str) -> str:
    text = name.upper()
    ryzen = re.search(r"RYZEN (?:\d |THREADRIPPER )?(?:PRO )?(\d{4})(X3D|XT|X|GT|GE|G|F|T)?(?![A-Z0-9])", text)
    if ryzen:
        number, letters = ryzen[1], (ryzen[2] or "").replace("GE", "G")
        return next((key for key in (f"R {number}{letters}", f"R {number}") if key in CPU), "")
    ultra = re.search(r"ULTRA \d (\d{3})(K|KF|F|T)?( PLUS)?(?![A-Z0-9])", text)
    if ultra:
        key = f"ULTRA {ultra[1]}{'K' if (ultra[2] or '').startswith('K') else ''}{ultra[3] or ''}"
        return key if key in CPU else ""
    core = re.search(r"I[3579]-(\d{4,5})(KS|KF|K|F|S|T)?(?![A-Z0-9])", text)
    if core:
        fast = f"{core[1]}K"
        return fast if (core[2] or "").startswith("K") and fast in CPU else (core[1] if core[1] in CPU else "")
    fx = re.search(r"FX\S?(\d{4})", text)
    return f"FX {fx[1]}" if fx and f"FX {fx[1]}" in CPU else ""


def cpu(name: str) -> float:
    """Место процессора от 0 до 100. 0: его тут нет, например он из ноутбука."""
    key = cpu_key(name)
    if key:
        return float(CPU[key])
    xeon = re.search(r"XEON.*\bE5-?\s?\d{4}\w?\s*(V[234])?", name.upper())
    return float(XEON[xeon[1] or ""]) if xeon else 0.0


def socket(name: str) -> str:
    """Разъём настольного процессора. Пусто, если не знаем или он припаян."""
    key = cpu_key(name)
    if key.startswith("R "):
        return "AM5" if key[2] in "789" else "AM4"
    if key.startswith("ULTRA"):
        return "LGA1851"
    if key[:2] in ("12", "13", "14") and len(key.rstrip("K")) == 5:
        return "LGA1700"
    return "old" if key else ""


def share(known: dict[float, float], mine: float, slack: float = 0.04) -> tuple[int, int, int]:
    """Сколько процентов игроков Steam ниже, на том же уровне и выше."""
    below = sum(part for value, part in known.items() if value < mine * (1 - slack))
    above = sum(part for value, part in known.items() if value > mine * (1 + slack))
    whole = sum(known.values())
    down, up = round(100 * below / whole), round(100 * above / whole)
    return down, 100 - down - up, up


def card_share(place: float) -> tuple[int, int, int]:
    known: dict[float, float] = {}
    for key, part in STEAM_CARDS.items():
        known[GPU[key]] = known.get(GPU[key], 0) + part
    return share(known, place)
