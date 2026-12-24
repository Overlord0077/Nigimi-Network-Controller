"""Оценка компьютера: разбор табличек железа, баллы и то, что из них следует. Все компьютеры тут выдуманные."""

import json
import struct
from datetime import date

import pytest

from nigimi.net.adapter import Adapter
from nigimi.pc import bench, chart, facts, score, store, tables
from nigimi.pc.facts import Card, Drive, Facts, Screen
from nigimi.system.hardware import Stick

GB = 1024 ** 3
TODAY = date(2026, 12, 24)


# --- таблички железа ----------------------------------------------------------------------------------------

def record(kind: int, body: bytes, *texts: str) -> bytes:
    return bytes([kind, len(body) + 4, 0, 0]) + body + b"\0".join(text.encode("latin-1") for text in texts) + b"\0\0"


def smbios(case: int = 3) -> bytes:
    stick = bytearray(0x18)
    struct.pack_into("<H", stick, 0x08, 8192)
    stick[0x0C], stick[0x0D] = 1, 2
    empty = bytearray(0x18)
    empty[0x0C], empty[0x0D] = 1, 2
    return (record(0, bytes([1, 2, 0, 0, 3, 0, 0, 0]), "American Megatrends Inc.", "2803", "04/27/2023")
            + record(1, bytes([1, 2, 0, 0]), "System manufacturer", "System Product Name")
            + record(2, bytes([1, 2, 0, 0]), "ASUSTeK COMPUTER INC.", "PRIME B550M-A")
            + record(3, bytes([1, case, 0, 0]), "Default string")
            + record(17, bytes(stick), "DIMM_A2", "BANK 1") + record(17, bytes(empty), "DIMM_B2", "BANK 3") + record(127, b"", ""))


def test_board_tells_about_itself():
    board = tables.parse_board(smbios())
    assert (board.maker, board.model, board.bios, board.made) == ("ASUS", "PRIME B550M-A", "2803", (2023, 4))
    assert not board.laptop and board.system == ""  # «System Product Name» это заглушка, а не название
    assert board.slots == 2 and board.channels == ("BANK 1 DIMM_A2",)
    assert tables.parse_board(smbios(case=10)).laptop


@pytest.mark.parametrize("cut", [0, 3, 10, 60, 120, 200])
def test_torn_board_table_is_not_a_crash(cut):
    assert isinstance(tables.parse_board(smbios()[:cut]), tables.Board)


@pytest.mark.parametrize("text,name", [("Micro-Star International Co., Ltd.", "MSI"), ("Gigabyte Technology Co., Ltd.", "Gigabyte"),
                                       ("To be filled by O.E.M.", ""), ("Default string", ""), ("ACME Corp.", "ACME")])
def test_maker_names_are_short(text, name):
    assert tables.maker(text) == name


def edid(name: bytes = b"ULTRAGEAR", hdr: bool = True) -> bytes:
    raw = bytearray(128)
    raw[:8] = b"\0\xff\xff\xff\xff\xff\xff\0"
    struct.pack_into(">H", raw, 8, (7 << 10) | (19 << 5) | 13)  # GSM
    raw[17], raw[19], raw[20], raw[21], raw[22] = 31, 4, 0x80 | 3 << 4, 53, 30
    raw[54:72] = bytes([1, 1, 1920 & 255, 0, (1920 >> 8) << 4, 1080 & 255, 0, (1080 >> 8) << 4, 0, 0, 0, 0,
                        527 & 255, 296 & 255, (527 >> 8) << 4 | 296 >> 8, 0, 0, 0])
    raw[72:90] = bytes([0, 0, 0, 0xFC, 0]) + (name + b"\n").ljust(13)
    more = bytearray(128)
    more[0], more[2] = 2, 4 + 4
    more[4:8] = bytes([7 << 5 | 3, 6, 0b0100 if hdr else 0, 1])
    return bytes(raw + more)


def test_monitor_tells_about_itself():
    panel = tables.parse_panel(edid())
    assert (panel.name, panel.inches, panel.year, panel.width, panel.height, panel.bits, panel.hdr) == (
        "LG ULTRAGEAR", 23.8, 2021, 1920, 1080, 10, True)
    assert not tables.parse_panel(edid(hdr=False)).hdr
    assert tables.parse_panel(edid(b"LG IPS")).name == "LG IPS"  # марка второй раз не нужна
    assert tables.parse_panel(b"") is None and tables.parse_panel(bytes(128)) is None


def test_drives_are_put_together():
    answer = {"d": [{"DeviceId": "1", "FriendlyName": "BIG HDD ", "MediaType": 3, "BusType": 11, "Size": 2 * 10 ** 12, "HealthStatus": 0},
                    {"DeviceId": "2", "FriendlyName": "STICK", "MediaType": 0, "BusType": 7, "Size": 64 * 10 ** 9, "HealthStatus": 0},
                    {"DeviceId": "0", "FriendlyName": "FAST SSD", "MediaType": 4, "BusType": 17, "Size": 10 ** 12, "HealthStatus": 1}],
              "p": [{"d": 0, "l": "C"}, {"d": 0, "l": "\0"}, {"d": 1, "l": "E"}, {"d": 1, "l": "D"}, {"d": 2, "l": "F"}],
              "w": [{"d": "0", "w": 7}, {"d": "1", "w": None}]}
    found = facts.parse_drives(answer, "C", lambda _letter: (100, 40))
    assert [(d.name, d.kind, d.letters, d.worn, d.healthy, d.system, d.outside) for d in found] == [
        ("FAST SSD", "nvme", ("C",), 7, False, True, False), ("BIG HDD", "hdd", ("D", "E"), -1, True, False, False),
        ("STICK", "", ("F",), -1, True, False, True)]
    assert (found[1].total, found[1].free) == (200, 80)
    assert list(bench.folders(Facts(drives=found))) == ["C", "D"]  # флешку замерами не мучаем


# --- места в таблицах ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name,memory,key", [
    ("NVIDIA GeForce RTX 3060", 12, "RTX 3060"), ("NVIDIA GeForce RTX 3060", 8, "RTX 3060 8"),
    ("NVIDIA GeForce GTX 1660 SUPER", 6, "GTX 1660 SUPER"), ("NVIDIA GeForce GTX 1060 3GB", 3, "GTX 1060 3"),
    ("NVIDIA GeForce RTX 4060 Laptop GPU", 8, "RTX 4060 LAPTOP"), ("NVIDIA GeForce RTX 5060 Ti", 16, "RTX 5060 TI 16"),
    ("AMD Radeon RX 6600", 8, "RX 6600"), ("AMD Radeon RX 9070 XT", 16, "RX 9070 XT"), ("Radeon RX 580 Series", 8, "RX 580"),
    ("Intel(R) UHD Graphics 730", 0, "UHD 730"), ("Intel(R) Arc(TM) B580 Graphics", 12, "ARC B580"),
    ("AMD Radeon(TM) Graphics", 0, "RADEON"), ("GeForce NEVER 9999", 8, "")])
def test_card_is_found_by_name(name, memory, key):
    assert chart.gpu_key(name, memory * GB) == key


@pytest.mark.parametrize("name,key", [
    ("12th Gen Intel(R) Core(TM) i5-12400F", "12400"), ("Intel(R) Core(TM) i7-14700KF", "14700K"), ("AMD Ryzen 5 5600 6-Core Processor", "R 5600"),
    ("AMD Ryzen 7 9800X3D 8-Core Processor", "R 9800X3D"), ("Intel(R) Core(TM) Ultra 7 265K", "ULTRA 265K"), ("Mystery Chip 3000", "")])
def test_processor_is_found_by_name(name, key):
    assert chart.cpu_key(name) == key


def test_steam_shares_make_a_whole():
    for place in (1, 16.8, 25, 60, 100):
        assert sum(chart.card_share(place)) == 100
    assert chart.card_share(100)[2] == 0 and chart.card_share(1)[0] < 5


# --- баллы -----------------------------------------------------------------------------------------------------------

def drive(kind="nvme", letters=("C",), **more) -> Drive:
    return Drive(**{"name": "Disk", "kind": kind, "size": 10 ** 12, "letters": letters, "free": 300 * GB, "total": 931 * GB,
                    "system": "C" in letters, **more})


def computer(cpu="AMD Ryzen 5 5600", cores=6, card="NVIDIA GeForce RTX 3060", vram=12, sticks=2, size=8, kind="DDR4", speed=3200,
             screen=(1920, 1080, 144), **more) -> Facts:
    return Facts(**{"cpu": cpu, "cores": cores, "threads": 2 * cores, "cards": (Card(card, vram * GB, date(2026, 11, 1)),),
                    "sticks": (Stick(size * 1024, kind, speed, speed),) * sticks, "memory": sticks * size * GB,
                    "board": tables.Board("ASUS", "PRIME", "1", (2025, 6), slots=4), "drives": (drive(),),
                    "screens": (Screen("Monitor", *screen, screen[2], 24, 2023),), "windows": 11, "edition": "Pro", "secure": True,
                    "net": Adapter("cable", "Ethernet", 1000), **more})


BENCH = {"single": 5000.0, "seconds": [30000.0] * 20, "cache": 32.0, "read": 40.0, "delay": 80.0, "drives": {"C": (3300.0, 45.0, 2500.0)}}
OLD = computer("Intel(R) Core(TM) i5-7400 CPU @ 3.00GHz", 4, "NVIDIA GeForce GTX 1050 Ti", 4, 1, 8, "DDR4", 2400, (1920, 1080, 60),
               drives=(drive("hdd"),), windows=10)
TOP = computer("AMD Ryzen 7 9850X3D", 8, "NVIDIA GeForce RTX 5090", 32, 2, 32, "DDR5", 6000, (3840, 2160, 240))


def judged(pc: Facts, speeds: dict = BENCH, **more) -> score.Report:
    return score.judge(pc, speeds, today=TODAY, **more)


def test_scale_runs_from_old_to_the_best():
    old, fair, top = judged(OLD, {}).overall, judged(computer()).overall, judged(TOP).overall
    assert old < 32 and 55 <= fair <= 70 and top >= 95
    assert (score.rank(old), score.rank(top)) == ("iron", "adamantite") and len(score.RANKS) == len(score.STEPS) + 1


def test_all_scores_stay_in_bounds():
    for pc in (OLD, computer(), TOP, Facts()):
        for speeds in (BENCH, {}):
            report = judged(pc, speeds)
            assert all(part.score is None or 1 <= part.score <= 100 for part in report.parts.values())
            assert 0 <= report.overall <= 100 and 0 <= report.tower <= 100


def test_unknown_parts_do_not_pull_the_score_down():
    """Не узнали монитор: его вес делят остальные, а не ставится ноль."""
    whole, blind = judged(TOP), judged(computer(cpu=TOP.cpu, cores=8, card="NVIDIA GeForce RTX 5090", vram=32, size=32, kind="DDR5",
                                                speed=6000, screens=()))
    assert blind.parts["screen"].score is None and abs(blind.overall - whole.overall) <= 3
    assert judged(Facts(), {}).overall == 0 and judged(Facts(), {}).weak == ""


def test_weak_link_holds_the_total():
    pc = computer(cpu="AMD Ryzen 7 9850X3D", cores=8, card="NVIDIA GeForce GT 1030", vram=2, size=32, kind="DDR5", speed=6000,
                  screen=(3840, 2160, 240))
    report = judged(pc)
    assert report.weak == "gpu" and report.overall <= report.parts["gpu"].score + score.LIFT and report.balance == "gpu"


def test_better_part_never_lowers_the_total():
    base = judged(computer()).overall
    for better in (computer(card="NVIDIA GeForce RTX 5070"), computer(cpu="AMD Ryzen 7 5800X3D", cores=8), computer(size=16),
                   computer(screen=(2560, 1440, 165)), computer(speed=3600)):
        assert judged(better).overall >= base


def test_unknown_processor_is_placed_by_its_own_speed():
    slow, fast = (judged(computer(cpu="Mystery Chip"), {**BENCH, "single": number}).parts["cpu"] for number in (2500.0, 7000.0))
    assert slow.score < fast.score and "measured" in {note.key for note in slow.notes}
    assert judged(computer(cpu="Mystery Chip"), {}).parts["cpu"].score is None


def test_fake_screen_card_is_not_the_main_one():
    pc = computer(cards=(Card("Parsec Virtual Display Adapter", 90 * GB), Card("Intel(R) UHD Graphics 730", GB // 8),
                         Card("NVIDIA GeForce RTX 3060", 12 * GB)))
    assert score.main_card(pc).name == "NVIDIA GeForce RTX 3060"
    assert score.main_card(Facts(cards=(Card("Microsoft Basic Display Adapter"),))) is None


def test_free_fixes_come_first_in_notes():
    pc = computer(sticks=1, screens=(Screen("Monitor", 1920, 1080, 60, 165, 24, 2023),),
                  drives=(drive(free=20 * GB), drive("hdd", ("D",))))
    pc = Facts(**{**pc.__dict__, "sticks": (Stick(8192, "DDR4", 3600, 2400),)})
    report = judged(pc, games=["D", "D", "C"])
    notes = {(part.key, note.key): note for part in report.parts.values() for note in part.notes}
    assert {("ram", "slow"), ("ram", "one"), ("screen", "hertz"), ("disk", "full"), ("disk", "hdd_games")} <= set(notes)
    assert notes["ram", "slow"].free and notes["screen", "hertz"].free and not notes["ram", "one"].free


def test_hot_and_throttling_cooling():
    assert score.steady([100.0] * 20) == 1 and score.steady([1.0]) == 0
    falling = {**BENCH, "seconds": [30000.0] * 5 + [22000.0] * 15}
    assert judged(computer(), falling).parts["cool"].score < 50 < judged(computer()).parts["cool"].score
    assert judged(computer(), hottest=90).parts["cool"].score < judged(computer()).parts["cool"].score


def test_advice_is_worth_it_and_fits():
    report = judged(OLD, {})
    assert [one.gain for one in report.advice] == sorted((one.gain for one in report.advice), reverse=True)
    assert all(one.gain >= 1 for one in report.advice) and len(report.advice) <= 4
    assert "cpu_new" in {one.key for one in report.advice}  # для такой старой платы процессор вместе с платой
    assert next(one for one in judged(computer()).advice if one.part == "cpu").key == "cpu_same"
    assert not any(one.part in ("gpu", "cpu", "ram") for one in judged(TOP).advice)
    laptop = computer(board=tables.Board("Lenovo", "X", "1", (2025, 6), True, "Lenovo X", 2))
    assert not {"gpu", "cpu", "screen"} & {one.part for one in judged(laptop).advice}


def test_what_it_can_run():
    old, top = ({key: (how, lack) for key, how, lack in judged(pc).can} for pc in (OLD, TOP))
    assert all(how == "easy" and lack == "" for how, lack in top.values())
    assert old["huge"][0] == "no" and old["rays"] == ("no", "rays") and old["light"][0] == "fine"
    assert set(old) == set(score.NEEDS)


# --- замеры и память о прошлом -----------------------------------------------------------------------------------

def test_helper_answers_are_read():
    seen = []
    lines = ["at 0.05", "single 5000", "second 30000", "second 29900", "cache 32", "read 41.5", "delay 80", "мусор", "write0 2500", "load0 3300",
             "random0 45", "load1 190", "random1 0.9", "at 0.9", "done 1"]
    found = bench.parse([line + "\n" for line in lines], ["C", "D", "E"], seen.append)
    assert found["seconds"] == [30000, 29900] and found["drives"] == {"C": (3300, 45, 2500), "D": (190, 0.9, 0)}
    assert (found["single"], found["done"], seen) == (5000, 1, [0.05, 0.9])


def test_missing_helper_says_so(monkeypatch):
    def gone(*_args, **_named):
        raise FileNotFoundError("антивирус убрал файл")

    monkeypatch.setattr(bench.subprocess, "Popen", gone)
    with pytest.raises(OSError, match="nigimi_bench"):
        bench.run(Facts(), lambda _share: None, lambda: False)


def test_last_score_survives_a_restart(monkeypatch, tmp_path):
    monkeypatch.setattr(store.paths, "user_dir", lambda: tmp_path)
    first = store.Store()
    assert first.facts is None and first.past == []
    for pc in (OLD, computer()):
        first.add(pc, BENCH, {"games": ["C"], "hottest": 70.0}, judged(pc))
    again = store.Store()
    assert again.facts == computer() and again.extra == {"games": ["C"], "hottest": 70.0}
    assert judged(again.facts, again.bench).overall == judged(computer()).overall
    assert [row["overall"] for row in again.past] == [judged(computer()).overall, judged(OLD).overall]
    for broken in ("", "{", "[]", json.dumps({"past": []}), json.dumps({"past": [], "facts": {"cpu": 1}, "bench": {}, "extra": {}, "when": 1})):
        (tmp_path / "pc.json").write_text(broken, encoding="utf-8")
        assert store.Store().facts is None


def test_page_shows_every_kind_of_computer(monkeypatch, tmp_path):
    """Каждую часть каждого компьютера можно открыть, и нигде не осталось ни «{n}», ни имени строки."""
    from types import SimpleNamespace as Plain

    from nigimi.ui.bridge.rating import ICONS, Rating

    monkeypatch.setattr(store.paths, "user_dir", lambda: tmp_path)
    monkeypatch.setattr("nigimi.core.i18n._current", "ru")
    rating = Rating(Plain(), Plain(), Plain(), Plain())
    assert rating.state == "idle" and rating.detail == {}
    sick = computer(card="AMD Radeon(TM) Graphics", vram=0, windows=10, battery=True, net=Adapter("wifi", "Wi-Fi", 433, 40), secure=False,
                    drives=(drive(healthy=False, free=GB), drive("ssd", ("D",), worn=90)))
    for pc in (OLD, computer(), TOP, sick, Facts(cpu="Mystery")):
        for speeds in (BENCH, {}):
            rating._store.add(pc, speeds, {"games": [], "hottest": 88.0}, judged(pc, speeds))
            rating._judge()
            texts = [rating.summary, rating.weakest, rating.when]
            for part in ICONS:
                rating.pick(part)
                detail = rating.detail
                texts += [detail["title"], detail["about"], detail["shareText"], *(note["text"] for note in detail["notes"]),
                          *(text for line in detail["lines"] for text in line.values())]
            for row in (*rating.advice, *rating.free, *rating.can):
                texts += [str(value) for key, value in row.items() if key not in ("part", "key")]
            wrong = [text for text in texts if "{" in text or text.startswith(("pc_", "u_"))]
            assert wrong == []
