"""Разбор двух табличек, которые железо пишет само о себе: SMBIOS материнской платы и EDID монитора.

Серийные номера там тоже есть. Мы их не читаем: для оценки они не нужны.
"""

from __future__ import annotations

import re
import struct
from collections.abc import Iterator
from dataclasses import dataclass, field

LAPTOPS = {8, 9, 10, 14, 30, 31, 32}  # виды корпусов, у которых экран и клавиатура свои
EMPTY = re.compile(r"^(to be filled.*|default string|system (manufacturer|product name|version)|not (specified|applicable|available)|"
                   r"none|n/a|o\.?e\.?m\.?|x\.x|0+|unknown|invalid|base board.*)$", re.I)
LEGAL = re.compile(r"[,.]?\s*(co\.?,?\s*ltd\.?|inc\.?|corp(oration)?\.?|technology|computer|international|electronics|gmbh|llc)\b\.?", re.I)


# --- материнская плата -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Board:
    maker: str = ""
    model: str = ""
    bios: str = ""
    made: tuple[int, int] = (0, 0)  # год и месяц BIOS
    laptop: bool = False
    system: str = ""  # название ноутбука или готового компьютера
    slots: int = 0  # гнёзд под память
    channels: tuple[str, ...] = field(default=())  # в каких гнёздах стоят планки, как их называет плата


def _records(table: bytes) -> Iterator[tuple[int, bytes, list[str]]]:
    """Записи таблицы: вид, тело и строки, на которые тело ссылается по номеру."""
    place = 0
    while place + 4 <= len(table):
        kind, length = table[place], table[place + 1]
        if length < 4:
            return
        body, end = table[place:place + length], table.find(b"\0\0", place + length)
        if end < 0:
            return
        texts = [part.decode("latin-1").strip() for part in table[place + length:end].split(b"\0")]
        yield kind, body, texts
        if kind == 127:
            return
        place = end + 2


def tidy(text: str) -> str:
    """Заглушки вроде «To be filled by O.E.M.» и юридические хвосты в названии ни о чём не говорят."""
    text = re.sub(r"\s+", " ", text).strip()
    return "" if EMPTY.match(text) else text


def maker(text: str) -> str:
    text = LEGAL.sub("", tidy(text)).strip(" ,.")
    known = {"asustek": "ASUS", "micro-star": "MSI", "gigabyte": "Gigabyte", "asrock": "ASRock", "hewlett-packard": "HP",
             "lenovo": "Lenovo", "acer": "Acer", "dell": "Dell", "biostar": "Biostar", "huananzhi": "Huananzhi"}
    return next((name for word, name in known.items() if text.lower().startswith(word)), text)


def parse_board(table: bytes) -> Board:
    found: dict = {"slots": 0}
    taken = []
    for kind, body, texts in _records(table):
        def text(offset: int, body=body, texts=texts) -> str:
            number = body[offset] if len(body) > offset else 0
            return tidy(texts[number - 1]) if 0 < number <= len(texts) else ""

        if kind == 0 and "bios" not in found:
            found["bios"] = text(0x05)
            date = re.fullmatch(r"(\d\d?)[/.-](\d\d?)[/.-](\d{4}|\d\d)", text(0x08))
            if date:
                year = int(date[3])
                found["made"] = (year if year > 99 else 2000 + year, int(date[1]))
        elif kind == 1 and "system" not in found:
            found["system"] = f"{maker(text(0x04))} {text(0x05)}".strip() if text(0x05) else ""
        elif kind == 2 and "model" not in found:
            found["maker"], found["model"] = maker(text(0x04)), text(0x05)
        elif kind == 3 and "laptop" not in found and len(body) > 5:
            found["laptop"] = body[5] & 0x7F in LAPTOPS
        elif kind == 17 and len(body) >= 0x12:
            found["slots"] += 1
            if struct.unpack_from("<H", body, 0x0C)[0] not in (0, 0xFFFF):
                taken.append(f"{text(0x11)} {text(0x10)}".strip())
    return Board(**found, channels=tuple(taken))


# --- монитор ----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Panel:
    name: str = ""
    inches: float = 0
    year: int = 0
    width: int = 0  # родное разрешение
    height: int = 0
    bits: int = 0  # бит на цвет, 0: монитор не сказал
    hdr: bool = False


MAKERS = {"GSM": "LG", "SAM": "Samsung", "SDC": "Samsung", "DEL": "Dell", "ACR": "Acer", "AUS": "ASUS", "AOC": "AOC", "BNQ": "BenQ",
          "MSI": "MSI", "GBT": "Gigabyte", "XMI": "Xiaomi", "PHL": "Philips", "HWP": "HP", "HPN": "HP", "LEN": "Lenovo",
          "VSC": "ViewSonic", "IVM": "iiyama", "HKC": "HKC", "SNY": "Sony", "HWV": "Huawei", "AUO": "AUO", "BOE": "BOE",
          "CMN": "Innolux", "LGD": "LG", "SHP": "Sharp", "CSO": "CSOT", "NEC": "NEC", "EIZ": "EIZO", "ENC": "EIZO"}


def parse_panel(raw: bytes) -> Panel | None:
    if len(raw) < 128 or raw[:8] != b"\0\xff\xff\xff\xff\xff\xff\0":
        return None
    code = struct.unpack_from(">H", raw, 8)[0]
    letters = "".join(chr(64 + (code >> shift & 31)) for shift in (10, 5, 0))
    name, wide, tall, width, height = "", raw[21] * 10, raw[22] * 10, 0, 0
    for place in range(54, 126, 18):
        block = raw[place:place + 18]
        if block[0] or block[1]:  # первое описание режима: родное разрешение и точный размер
            if not width:
                width, height = block[2] | (block[4] & 0xF0) << 4, block[5] | (block[7] & 0xF0) << 4
                exact = block[12] | (block[14] & 0xF0) << 4, block[13] | (block[14] & 0x0F) << 8
                if abs(exact[0] - wide) <= 15 and abs(exact[1] - tall) <= 15:  # бывает размер другой модели
                    wide, tall = exact
        elif block[3] == 0xFC:
            name = block[5:18].split(b"\n")[0].decode("latin-1").strip()
    brand = MAKERS.get(letters, "")
    if brand and brand.lower() not in name.lower():
        name = f"{brand} {name}".strip()
    bits = {1: 6, 2: 8, 3: 10, 4: 12, 5: 14, 6: 16}.get(raw[20] >> 4 & 7, 0) if raw[20] & 0x80 and raw[19] >= 4 else 0
    return Panel(name, round((wide ** 2 + tall ** 2) ** 0.5 / 25.4, 1), 1990 + raw[17] if raw[17] else 0, width, height,
                 bits, _hdr(raw))


def _hdr(raw: bytes) -> bool:
    """Блок «HDR Static Metadata» в дополнении CTA-861: монитор принимает HDR10."""
    for start in range(128, len(raw) - 127, 128):
        page = raw[start:start + 128]
        if page[0] != 2:
            continue
        place, end = 4, min(page[2] or 127, 127)
        while place < end:
            kind, length = page[place] >> 5, page[place] & 31
            if kind == 7 and length >= 2 and page[place + 1] == 6:
                return bool(page[place + 2] & 0b1100)
            place += 1 + length
    return False
