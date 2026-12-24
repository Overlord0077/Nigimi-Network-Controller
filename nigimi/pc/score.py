"""Оценки от 0 до 100. 100 значит лучший домашний компьютер 2026–2027 года, а не «всё хорошо».

Тут только счёт: ничего не читается с компьютера, поэтому любую оценку можно проверить на бумаге.
Чего не узнали, то в общей оценке не участвует, а вес остальных частей растёт.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from ..net import adapter
from . import chart
from .facts import HDD, NVME, SSD, Card, Drive, Facts

GB = 1024 ** 3
WEIGHTS = {"gpu": 34, "cpu": 22, "ram": 13, "disk": 8, "screen": 13, "board": 3, "cool": 3, "system": 2, "net": 2}
TOWER = ("gpu", "cpu", "ram", "disk", "board", "cool")  # то, что внутри системного блока
LIFT = 30  # общая оценка не бывает выше самой слабой главной части больше чем на столько
SINGLE = 5500.0  # заходов замера в секунду на одном ядре Ryzen 5 5600X
STEPS = (20, 32, 44, 56, 68, 80, 92)  # от медного до адамантитового
RANKS = ("copper", "iron", "silver", "gold", "platinum", "mithril", "orichalcum", "adamantite")
BAD, WARN, TIP, GOOD = "bad", "warn", "tip", "good"
FAKE = re.compile(r"microsoft|basic|virtual|parsec|remote|citrix|vmware|hyper-v|\bidd\b|spacedesk|meta |oray|todesk", re.I)


@dataclass(frozen=True)
class Note:
    """Что повлияло на оценку. free: исправляется без покупок."""

    key: str
    level: str = TIP
    facts: dict = field(default_factory=dict)
    free: bool = False


@dataclass
class Part:
    key: str
    score: int | None = None  # None: не узнали
    name: str = ""
    lines: list[tuple[str, str, float | str]] = field(default_factory=list)  # подпись, единица, значение
    notes: list[Note] = field(default_factory=list)
    share: tuple[int, int, int] | None = None  # игроков Steam ниже, наравне и выше


@dataclass(frozen=True)
class Advice:
    part: str
    key: str
    gain: int  # на сколько вырастет общая оценка
    what: str = ""  # модель, которую предлагаем
    size: int = 0  # её память или объём планок, гигабайты


@dataclass
class Report:
    parts: dict[str, Part]
    overall: int
    tower: int
    weak: str
    held: bool  # общую оценку сдержало слабое место
    balance: str  # gpu, cpu или пусто: кто кого придерживает
    advice: list[Advice]
    can: list[tuple[str, str, str]]  # занятие, потянет ли, чего не хватает


def scale(value: float, points: Iterable[tuple[float, float]]) -> float:
    """Оценка по точкам «значение, балл»: между ними по прямой, за краями не растёт."""
    points = list(points)
    if value <= points[0][0]:
        return points[0][1]
    for (left, low), (right, high) in zip(points, points[1:], strict=False):
        if value <= right:
            return low + (high - low) * (value - left) / (right - left)
    return points[-1][1]


def rank(score: int) -> str:
    return RANKS[sum(score >= step for step in STEPS)]


def _whole(score: float) -> int:
    return round(min(100.0, max(1.0, score)))


# --- видеокарта ---------------------------------------------------------------------------------------------

def main_card(facts: Facts) -> Card | None:
    """Самая сильная из видеокарт: игры идут на ней."""
    real = [card for card in facts.cards if not FAKE.search(card.name)]
    return max(real, key=lambda card: (chart.gpu(card.name, card.memory)[0], card.memory), default=None)


def gpu_score(place: float, gigabytes: float, rays: bool) -> int:
    """Вдвое быстрее: на 22 балла больше. Мало своей памяти или нет трассировки: баллы тают."""
    score = 100 + 22 * math.log2(max(place, 0.1) / 100)
    memory = scale(gigabytes, ((1, 0.4), (2, 0.5), (4, 0.7), (6, 0.84), (8, 0.95), (10, 0.98), (12, 1)))
    return _whole(score * memory * (1 if rays else 0.93))


def _gpu(facts: Facts, today: date) -> Part:
    part, card = Part("gpu"), main_card(facts)
    if not card:
        return part
    place, exact = chart.gpu(card.name, card.memory)
    size, inner, rays = card.memory / GB, chart.inner(card.name), chart.rays(card.name)
    part.name = card.name
    part.score = gpu_score(place, 8 if inner else size, rays)
    part.share = chart.card_share(place)
    if not inner:
        part.lines.append(("vram", "gb", round(size)))
    part.lines += [("place", "place" if exact else "about", round(place)), ("rays", "yes" if rays else "no", "")]
    if card.lanes and card.gen:
        part.lines.append(("bus", "", f"PCIe {card.gen}.0 x{card.lanes}"))
    if card.whole is not None:
        part.lines.append(("bar", "yes" if card.whole else "no", ""))
    if card.made:
        part.lines.append(("driver", "date", card.made.isoformat()))
    if inner:
        part.notes.append(Note("inner", BAD))
    elif size < 7.5:
        part.notes.append(Note("vram", BAD if size < 5.5 else WARN, {"n": round(size)}))
    elif size < 11:
        part.notes.append(Note("vram8", TIP, {"n": round(size)}))
    if not rays and not inner:
        part.notes.append(Note("rays", WARN))
    if not exact:
        part.notes.append(Note("unknown"))
    return part


# --- процессор -----------------------------------------------------------------------------------------------

def cpu_place(facts: Facts, bench: dict) -> tuple[float, bool]:
    """(место от 0 до 100, взято ли из таблиц). Незнакомый процессор ставим по его же замеру."""
    place = chart.cpu(facts.cpu)
    if place:
        return place, True
    return min(100.0, 53.5 * bench["single"] / SINGLE) if bench.get("single") else 0.0, False


def cpu_score(place: float, cores: int) -> int:
    return _whole(place * (0.75 if cores <= 2 else (0.92 if cores <= 4 else 1)))


def _cpu(facts: Facts, bench: dict) -> Part:
    part = Part("cpu", name=facts.cpu)
    place, known = cpu_place(facts, bench)
    if facts.cores:
        part.lines.append(("cores", "", f"{facts.cores} / {facts.threads}"))
        part.share = chart.share(chart.STEAM_CORES, facts.cores)
    if bench.get("cache"):
        part.lines.append(("cache", "mb", round(bench["cache"])))
    if place:
        part.score = cpu_score(place, facts.cores or 6)
        part.lines.append(("place", "place" if known else "about", round(place)))
    if bench.get("single"):
        part.lines.append(("single", "points", round(bench["single"] / 5)))
    if bench.get("seconds"):
        part.lines.append(("multi", "points", round(max(bench["seconds"]) / 5)))
    if 0 < facts.cores <= 4:
        part.notes.append(Note("cores", WARN, {"n": facts.cores}))
    if place and not known:
        part.notes.append(Note("measured"))
    if bench.get("busy", 0) > 30:
        part.notes.append(Note("busy", WARN, {"n": round(bench["busy"])}, free=True))
    return part


# --- память ----------------------------------------------------------------------------------------------------

def ram_score(gigabytes: float, kind: str = "", speed: int = 0, sticks: int = 2) -> int:
    score = scale(gigabytes, ((2, 1), (4, 6), (8, 26), (12, 44), (16, 62), (24, 80), (32, 96), (48, 100)))
    score *= {"DDR3": 0.75, "DDR4": 0.92, "LPDDR4": 0.92}.get(kind, 1)
    if speed and speed < {"DDR5": 5200, "DDR4": 2900}.get(kind, 0):
        score *= 0.95
    if sticks == 1:  # одна планка отдаёт данные вдвое медленнее пары
        score *= 0.9 if kind == "DDR5" else 0.8
    return _whole(score)


def _ram(facts: Facts, bench: dict) -> Part:
    part = Part("ram")
    sticks = facts.sticks
    size = sum(stick.size for stick in sticks) / 1024 if sticks else facts.memory / GB
    if size < 0.5:
        return part
    kind = next((stick.kind for stick in sticks if stick.kind), "")
    speed = min((stick.speed for stick in sticks if stick.speed), default=0)
    rated = min((stick.rated for stick in sticks if stick.rated), default=0)
    part.name = f"{kind} {speed}".strip() if speed else kind
    part.score = ram_score(size, kind, speed, len(sticks) or 2)
    part.share = chart.share(chart.STEAM_RAM, round(size))
    part.lines.append(("size", "gb", round(size)))
    if sticks:
        part.lines.append(("sticks", "gb", " + ".join(f"{stick.size / 1024:g}" for stick in sticks)))
    if facts.board.slots >= len(sticks) > 0:
        part.lines.append(("slots", "", f"{len(sticks)} / {facts.board.slots}"))
    if speed:
        part.lines.append(("speed", "mts", speed))
    if bench.get("read"):
        part.lines.append(("read", "gbs", round(bench["read"])))
    if bench.get("delay"):
        part.lines.append(("delay", "ns", round(bench["delay"])))
    if size < 15:
        part.notes.append(Note("little", BAD, {"n": round(size)}))
    elif size < 23:
        part.notes.append(Note("enough", WARN, {"n": round(size)}))
    if len(sticks) == 1:
        part.notes.append(Note("one", WARN))
    if rated > speed * 1.04 and speed:
        part.notes.append(Note("slow", WARN, {"now": speed, "best": rated}, free=True))
    return part


# --- диски -------------------------------------------------------------------------------------------------------

LOAD = ((0, 1), (80, 8), (150, 18), (300, 38), (550, 58), (1500, 72), (3000, 84), (5000, 93), (7000, 100))
RANDOM = ((0, 1), (0.5, 3), (2, 15), (10, 40), (20, 58), (35, 75), (50, 88), (70, 100))
KINDS = {NVME: 86, SSD: 62, HDD: 10}


def drive_score(drive: Drive, speed: tuple[float, float] | None = None) -> int | None:
    """speed: чтение подряд и вразброс, мегабайты в секунду. Без замера судим по виду диска."""
    if speed and speed[0]:
        return _whole((scale(speed[0], LOAD) + scale(speed[1], RANDOM)) / 2)
    return KINDS.get(drive.kind)


def games_drive(facts: Facts, letters: Iterable[str]) -> Drive | None:
    """Диск, на котором лежит больше всего игр."""
    letters = [letter.upper() for letter in letters]
    counted = [(sum(letters.count(letter) for letter in drive.letters), drive) for drive in facts.drives]
    most, drive = max(counted, key=lambda pair: pair[0], default=(0, None))
    return drive if most else None


def _disk(facts: Facts, bench: dict, games: Iterable[str]) -> Part:
    part = Part("disk")
    speeds = bench.get("drives") or {}
    system = next((drive for drive in facts.drives if drive.system), None)
    if not system:
        return part
    home = games_drive(facts, games) or system
    first, second = (drive_score(drive, speeds.get(drive.letters[0]) if drive.letters else None) for drive in (system, home))
    part.name = system.name
    if first is not None:
        score = first if home is system or second is None else 0.65 * first + 0.35 * second
        if system.total and system.free < 0.1 * system.total:
            score -= 8
            part.notes.append(Note("full", WARN, {"letter": system.letters[0], "free": system.free}, free=True))
        sick = next((drive for drive in facts.drives if not drive.healthy), None)
        old = next((drive for drive in facts.drives if drive.worn >= 80), None)
        if sick:
            score = min(score, 25)
            part.notes.append(Note("sick", BAD, {"name": sick.name}))
        elif old:
            score -= 10
            part.notes.append(Note("worn", WARN, {"name": old.name, "n": old.worn}))
        part.score = _whole(score)
    if system.kind == HDD:
        part.notes.append(Note("hdd", BAD))
    elif home is not system and home.kind == HDD:
        part.notes.append(Note("hdd_games", WARN, {"letter": home.letters[0]}))
    for drive in facts.drives:
        if drive.outside:
            continue
        part.lines.append((drive.name, "drive", f"{drive.kind}|{drive.size}|{''.join(drive.letters)}"))
        speed = speeds.get(drive.letters[0]) if drive.letters else None
        if speed and speed[0]:
            part.lines.append(("load", "speeds", f"{speed[0]:.0f}|{speed[1]:.1f}"))
    return part


# --- монитор -------------------------------------------------------------------------------------------------------

def screen_score(width: int, height: int, hertz: int, hdr: bool = False, bits: int = 0) -> int:
    dots = width * height / 1e6
    clear = scale(dots, ((0.9, 15), (1.05, 25), (2.07, 55), (2.3, 60), (3.69, 86), (4.95, 94), (8.29, 100)))
    smooth = scale(hertz, ((30, 5), (60, 40), (75, 52), (100, 68), (120, 78), (144, 86), (165, 90), (180, 93), (240, 100)))
    return _whole((clear + smooth) / 2 + 3 * hdr + 2 * (bits >= 10))


def _screen(facts: Facts) -> Part:
    part = Part("screen")
    if not facts.screens:
        return part
    main = facts.screens[0]
    best = max(main.best, main.hertz)
    part.name = main.name or f"{main.width}×{main.height}"
    part.score = screen_score(main.width, main.height, best, main.hdr, main.bits) if best else None
    part.share = chart.share(chart.STEAM_SCREEN, round(main.width * main.height / 1e6, 2))
    part.lines += [("dots", "", f"{main.width}×{main.height}"), ("hertz", "hz", main.hertz)]
    if main.inches > 5:
        density = (main.width ** 2 + main.height ** 2) ** 0.5 / main.inches
        part.lines += [("inches", "inch", main.inches), ("density", "ppi", round(density))]
    if main.year:
        part.lines += [("hdr", "yes" if main.hdr else "no", ""), ("year", "", str(main.year))]
    if len(facts.screens) > 1:
        part.lines.append(("more", "", ", ".join(one.name or f"{one.width}×{one.height}" for one in facts.screens[1:])))
    if main.hertz and best > main.hertz * 1.05:
        part.score = _whole((part.score or 0) - 6)
        part.notes.append(Note("hertz", WARN, {"now": main.hertz, "best": best}, free=True))
    elif best and best < 100:
        part.notes.append(Note("sixty", TIP, {"n": best}))
    return part


# --- плата, охлаждение, Windows, сеть --------------------------------------------------------------------------------

def _years(since: date, today: date) -> float:
    return max(0.0, (today - since).days / 365.25)


def _board(facts: Facts, today: date) -> Part:
    board, card = facts.board, main_card(facts)
    part = Part("board", name=board.system if board.laptop and board.system else f"{board.maker} {board.model}".strip())
    kind = next((stick.kind for stick in facts.sticks if stick.kind), "")
    base = {"DDR5": 100, "LPDDR5": 100, "DDR4": 68, "LPDDR4": 68, "DDR3": 30}.get(kind)
    place = chart.socket(facts.cpu)
    if place and place != "old":
        part.lines.append(("socket", "", place))
    if kind:
        part.lines.append(("kind", "", kind))
    if board.made[0] > 2000:
        made = date(board.made[0], min(12, max(1, board.made[1])), 1)
        age = _years(made, today)
        part.lines.append(("bios", "month", made.isoformat()))
        if base is not None:
            base = 0.6 * base + 0.4 * scale(age, ((1, 100), (3, 70), (6, 40), (10, 20)))
        if age > 3:
            part.notes.append(Note("bios", TIP, {"n": int(age)}, free=True))
    if base is None:
        return part
    if card and card.most >= 8 and card.lanes and card.lanes < card.most:
        base -= 12
        part.notes.append(Note("narrow", WARN, {"now": card.lanes, "best": card.most}, free=True))
    if card and card.whole is False and re.search(r"RTX [345]0|RTX [345]\d{3}", card.name):
        base -= 8
        part.notes.append(Note("bar", TIP, free=True))
    part.score = _whole(base)
    return part


def steady(seconds: list[float]) -> float:
    """Какая доля скорости осталась к концу нагрузки. 1: охлаждение справляется."""
    if len(seconds) < 8:
        return 0.0
    start, end = sorted(seconds[:4])[1:3], sorted(seconds[-5:])[1:4]
    return min(1.0, (sum(end) / len(end)) / (sum(start) / len(start)))


def _cool(facts: Facts, bench: dict, hottest: float) -> Part:
    part, card = Part("cool"), main_card(facts)
    kept = steady(bench.get("seconds") or [])
    if not kept:
        return part
    score = scale(kept, ((0.6, 1), (0.75, 35), (0.85, 60), (0.92, 80), (0.97, 95), (0.99, 100)))
    part.lines.append(("kept", "percent", round(100 * kept)))
    if card and card.temp:
        part.lines.append(("gpu_now", "degrees", round(card.temp)))
        score -= 15 if card.temp > 70 else 0
    if hottest:
        part.lines.append(("gpu_game", "degrees", round(hottest)))
        score -= 25 if hottest >= 88 else (10 if hottest >= 84 else 0)
        if hottest >= 84:
            part.notes.append(Note("hot", WARN, {"n": round(hottest)}, free=True))
    if kept < 0.9:
        part.notes.append(Note("drop", WARN, {"n": round(100 - 100 * kept)}, free=True))
    if facts.battery:
        part.notes.append(Note("battery", TIP, free=True))
    part.score = _whole(score)
    return part


def _system(facts: Facts, today: date) -> Part:
    part, card = Part("system"), main_card(facts)
    if not facts.windows:
        return part
    part.name = f"Windows {facts.edition if facts.edition == 'Server' else facts.windows} {'' if facts.edition == 'Server' else facts.edition}".strip()
    score = 100.0 if facts.windows >= 11 else 35.0
    part.lines.append(("build", "", facts.build))
    if facts.windows < 11:
        part.notes.append(Note("ten", WARN))
    if card and card.made:
        age = 12 * _years(card.made, today)
        score = 0.6 * score + 0.4 * scale(age, ((3, 100), (6, 80), (12, 50), (24, 20)))
        if age > 6:
            part.notes.append(Note("driver", WARN, {"n": int(age)}, free=True))
    if facts.secure is not None:
        part.lines.append(("secure", "yes" if facts.secure else "no", ""))
        if not facts.secure:
            score -= 10
            part.notes.append(Note("secure", TIP, free=True))
    part.score = _whole(score)
    return part


def _net(facts: Facts) -> Part:
    part, net = Part("net"), facts.net
    if not net or net.kind not in (adapter.CABLE, adapter.WIFI) or not net.mbit:
        return part
    part.name = net.name
    part.lines += [("link", net.kind, ""), ("rate", "mbit", net.mbit)]
    if net.kind == adapter.CABLE:
        score = scale(net.mbit, ((10, 5), (100, 45), (1000, 95), (2500, 100)))
        if net.mbit <= 100:
            part.notes.append(Note("cable", WARN, {"n": net.mbit}, free=True))
    else:
        score = scale(net.mbit, ((50, 20), (150, 40), (433, 58), (866, 70), (2400, 82)))
        if 0 <= net.signal < 50:
            score -= 15
        part.notes.append(Note("wifi"))
    part.score = _whole(score)
    return part


# --- общая оценка ----------------------------------------------------------------------------------------------------

def total(scores: dict[str, int | None], only: Iterable[str] = tuple(WEIGHTS)) -> tuple[int, bool]:
    """(общая оценка, сдержало ли её слабое место)."""
    seen = {key: scores[key] for key in only if scores.get(key) is not None}
    if not seen:
        return 0, False
    mean = sum(WEIGHTS[key] * value for key, value in seen.items()) / sum(WEIGHTS[key] for key in seen)
    top = min((seen[key] for key in ("gpu", "cpu", "ram") if key in seen), default=100) + LIFT
    return _whole(min(mean, top)), mean > top + 0.5


CARDS = (("GeForce RTX 5060 Ti", 43.9, 16), ("GeForce RTX 5070", 57.6, 12), ("Radeon RX 9070 XT", 69.7, 16),
         ("GeForce RTX 5080", 76.7, 16), ("GeForce RTX 5090", 100, 32))
PROCESSORS = {"LGA1700": ("Core i5-14600KF", 72.8, 14), "AM4": ("Ryzen 7 5800X3D", 75, 8), "AM5": ("Ryzen 7 9800X3D", 97, 8),
              "LGA1851": ("Core Ultra 7 270K Plus", 77.5, 24)}


def _advice(facts: Facts, parts: dict[str, Part], place: float, chip: float) -> list[Advice]:
    """Что купить первым: пробуем каждую замену и смотрим, насколько вырастет общая оценка."""
    scores = {key: part.score for key, part in parts.items()}
    now = total(scores)[0]
    found = []

    def offer(key: str, score: int, what: str = "", size: int = 0, **also: int) -> None:
        part = key.partition("_")[0]
        if scores[part] is not None and score > scores[part]:
            gain = total({**scores, part: score, **also})[0] - now
            if gain >= 1:
                found.append(Advice(part, key, gain, what, size))

    if not facts.board.laptop:
        # карта сильно быстрее процессора простаивает, поэтому слабому процессору предлагаем скромнее
        most = max(44.0, chip + 12) if chip else 100
        card = next((card for card in CARDS if card[1] >= max(1.5 * place, 40) and card[1] <= most), None)
        if card:
            offer("gpu", gpu_score(card[1], card[2], True), card[0], card[2])
        socket = chart.socket(facts.cpu)
        swap = PROCESSORS.get(socket)
        if swap and swap[1] >= chip + 10:
            offer("cpu_same", cpu_score(swap[1], swap[2]), swap[0])
        elif socket == "old" or (not swap and chip and chip < 60):
            offer("cpu_new", cpu_score(72.6, 6), "Ryzen 5 9600X", ram=ram_score(32, "DDR5", 6000), board=100)
    kind = next((stick.kind for stick in facts.sticks if stick.kind), "")
    speed = max((stick.speed for stick in facts.sticks), default=0)
    size = sum(stick.size for stick in facts.sticks) / 1024 or facts.memory / GB
    if size < 31:
        offer("ram", ram_score(32, kind, speed), kind, 32)
    elif len(facts.sticks) == 1:
        offer("ram_pair", ram_score(size, kind, speed), kind)
    system = next((drive for drive in facts.drives if drive.system), None)
    if system and (scores["disk"] or 100) < 78:
        offer("disk", KINDS[NVME])
    if facts.screens and not facts.board.laptop:
        main = facts.screens[0]
        fast = max(main.best, main.hertz)
        if place >= 35 and main.width * main.height < 3_600_000:
            offer("screen_big", screen_score(2560, 1440, max(165, fast)), "2560×1440", max(165, fast))
        elif fast < 120:
            offer("screen_fast", screen_score(main.width, main.height, 144), "", 144)
    return sorted(found, key=lambda one: -one.gain)[:4]


# Что нужно, чтобы шло легко, нормально и впритык. Места как в chart, память в гигабайтах
NEEDS = {
    "light": ({"gpu": 12, "cpu": 40}, {"gpu": 5, "cpu": 25}, {"gpu": 2}),
    "rp": ({"ram": 32, "cpu": 64, "gpu": 25, "vram": 8}, {"ram": 24, "cpu": 45, "gpu": 14, "vram": 6}, {"ram": 12, "gpu": 6}),
    "fresh": ({"gpu": 40, "vram": 12, "cpu": 55, "ram": 16, "rays": 1}, {"rays": 1, "gpu": 23, "vram": 8, "cpu": 42, "ram": 16},
              {"gpu": 14, "cpu": 35, "ram": 16}),
    "wide": ({"gpu": 57, "vram": 12, "cpu": 55}, {"gpu": 35, "vram": 8}, {"gpu": 25}),
    "huge": ({"gpu": 76, "vram": 16}, {"gpu": 57, "vram": 12}, {"gpu": 43}),
    "rays": ({"rays": 1, "gpu": 69}, {"rays": 1, "gpu": 40, "vram": 12}, {"rays": 1, "gpu": 20}),
    "stream": ({"cores": 8, "cpu": 64, "ram": 32}, {"cpu": 44, "ram": 16}, {"cores": 4}),
}
EASY = ("easy", "fine", "hard", "no")


def _can(facts: Facts, place: float, chip: float) -> list[tuple[str, str, str]]:
    """Что потянет, словами. Кадры не обещаем: их даёт только сама игра."""
    card = main_card(facts)
    if not card or not chip:
        return []
    memory = max(facts.memory / GB, sum(stick.size for stick in facts.sticks) / 1024)
    # размер памяти всегда чуть меньше круглого числа: часть занята самим железом
    have = {"gpu": place, "cpu": chip, "ram": memory + 0.7, "vram": card.memory / GB + 0.5, "rays": chart.rays(card.name),
            "cores": facts.cores}
    found = []
    for key, steps in NEEDS.items():
        lacks = [[what for what, least in step.items() if have[what] < least] for step in steps]
        level = next((number for number, lack in enumerate(lacks) if not lack), len(steps))
        found.append((key, EASY[level], lacks[level - 1][0] if level else ""))
    return found


def judge(facts: Facts, bench: dict, games: Iterable[str] = (), hottest: float = 0, today: date | None = None) -> Report:
    """games: буквы дисков, где лежат игры. hottest: до скольких градусов видеокарта грелась в играх."""
    today = today or date.today()
    parts = {part.key: part for part in (
        _gpu(facts, today), _cpu(facts, bench), _ram(facts, bench), _disk(facts, bench, games), _screen(facts),
        _board(facts, today), _cool(facts, bench, hottest), _system(facts, today), _net(facts))}
    scores = {key: part.score for key, part in parts.items()}
    overall, held = total(scores)
    card = main_card(facts)
    place = chart.gpu(card.name, card.memory)[0] if card else 0.0
    chip = cpu_place(facts, bench)[0]
    known = {key: value for key, value in scores.items() if value is not None and key in ("gpu", "cpu", "ram", "disk", "screen")}
    balance = ""
    if card and chip and not chart.inner(card.name):
        balance = "cpu" if place > chip + 12 else ("gpu" if chip > place * 2.4 + 20 else "")
    return Report(parts, overall, total(scores, TOWER)[0], min(known, key=known.get, default=""), held, balance,
                  _advice(facts, parts, place, chip), _can(facts, place, chip))
