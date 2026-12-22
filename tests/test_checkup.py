"""Проверка компьютера, железо и полоска поверх игры: только расчёты, без Windows."""

import struct
import types
from datetime import date, timedelta

import pytest

from nigimi.net import adapter
from nigimi.system import checkup, games, hardware, screen, winapi
from nigimi.system.checkup import BAD, GOOD, TIP, WARN, Context
from nigimi.system.hardware import Stick
from nigimi.system.screen import Mode, Monitor
from nigimi.ui.bridge.overlay import SPOTS, next_spot

GB = 1024 ** 3


def one(found):
    assert len(found) == 1
    return found[0].key, found[0].level


# --- таблица материнской платы --------------------------------------------------------------------------------------

def board(size=8192, kind=0x1A, rated=3200, speed=2400, length=0x28) -> bytes:
    body = bytearray(length)
    body[0:2] = 17, length
    struct.pack_into("<H", body, 0x0C, size if size < 0x7FFF else 0x7FFF)
    body[0x12] = kind
    struct.pack_into("<H", body, 0x15, rated)
    if length >= 0x22:
        struct.pack_into("<I", body, 0x1C, size if size >= 0x7FFF else 0)
        struct.pack_into("<H", body, 0x20, speed)
    return bytes(body) + b"DIMM 1\0Kingston\0\0"


def test_sticks_from_the_board():
    other = bytes([4, 6, 0, 0, 0, 0]) + b"CPU\0\0"
    bare = bytes([13, 4, 0, 0]) + b"\0\0"  # запись совсем без строк
    end = bytes([127, 4, 0, 0]) + b"\0\0"
    table = other + bare + board() + board(size=0) + board(size=65536, kind=0x22, rated=6000, speed=0) + end
    assert hardware.parse_sticks(table) == [Stick(8192, "DDR4", 3200, 2400), Stick(65536, "DDR5", 6000, 6000)]
    assert hardware.parse_sticks(b"") == [] and hardware.parse_sticks(b"\x11\x02") == []


@pytest.mark.parametrize("sticks,expected", [
    ([Stick(8192, "DDR4", 3200, 3200)] * 2, [("sticks_ok", GOOD)]),
    ([Stick(8192, "", 0, 0)] * 2, [("sticks_bare_ok", GOOD)]),
    ([Stick(16384, "DDR4", 3200, 3200)], [("one_stick", WARN)]),
    ([Stick(8192, "DDR4", 3200, 2400)] * 2, [("slow_ram", WARN)]),
    ([Stick(8192, "DDR4", 2400, 2400)], [("one_stick", WARN), ("little_ram", TIP)]),
    ([Stick(16384, "LPDDR5", 6400, 6400)], [("sticks_ok", GOOD)]),  # распаянная память числится одной планкой
    ([], [])])
def test_memory_advice(monkeypatch, sticks, expected):
    monkeypatch.setattr(hardware, "sticks", lambda: sticks)
    assert [(f.key, f.level) for f in checkup.memory_sticks(Context())] == expected


# --- остальные проверки ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("now,modes,expected", [
    (60, [60, 120, 165], ("hertz", BAD)), (165, [60, 165], ("hertz_ok", GOOD)), (60, [60, 59], ("hertz_ok", GOOD))])
def test_monitor_below_its_rate(monkeypatch, now, modes, expected):
    monkeypatch.setattr(screen, "monitors", lambda: [Monitor("one", 0, 0, 1920, 1080, now)])
    monkeypatch.setattr(screen, "current", lambda _d: Mode(1920, 1080, now))
    monkeypatch.setattr(screen, "modes", lambda _d: [Mode(1920, 1080, h) for h in modes] + [Mode(1280, 720, 240)])
    assert one(checkup.screen_rate(Context())) == expected


def test_memory_before_and_during_the_game(monkeypatch):
    state = types.SimpleNamespace(percent=70, available=4 * GB, total=16 * GB)
    monkeypatch.setattr(checkup.psutil, "virtual_memory", lambda: state)
    monkeypatch.setattr(checkup.memory, "eaters", lambda _least: [])
    assert one(checkup.memory_used(Context())) == ("ram_full", WARN)
    assert one(checkup.memory_used(Context(playing="d:\\game"))) == ("ram_ok", GOOD)  # в игре 70% это нормально
    state.percent, state.available = 95, GB
    assert one(checkup.memory_used(Context(playing="d:\\game"))) == ("ram_full", BAD)


@pytest.mark.parametrize("card,expected", [
    (adapter.Adapter(adapter.CABLE, "Ethernet", 1000, -1), [("net_ok", GOOD)]),
    (adapter.Adapter(adapter.CABLE, "Ethernet", 100, -1), [("slow_cable", TIP)]),
    (adapter.Adapter(adapter.WIFI, "Wi-Fi", 300, 45), [("wifi", WARN)]), (adapter.Adapter(adapter.WIFI, "Wi-Fi", 300, 90), [("wifi", TIP)]),
    (adapter.Adapter(adapter.VPN, "WireGuard", 0, -1), [("vpn", WARN)]), (adapter.Adapter(adapter.OTHER, "?", 0, -1), []), (None, [])])
def test_connection_advice(monkeypatch, card, expected):
    monkeypatch.setattr(adapter, "current", lambda: card)
    assert [(f.key, f.level) for f in checkup.network(Context())] == expected


def test_old_driver(monkeypatch):
    made = date.today() - timedelta(days=400)
    monkeypatch.setattr(hardware, "driver", lambda: hardware.Driver("nvidia", "GeForce", made))
    found = checkup.video_driver(Context())
    assert one(found) == ("driver", TIP) and found[0].facts["months"] == 13 and found[0].action.startswith("url:https://www.nvidia.com/")


def test_broken_check_does_not_stop_the_others(monkeypatch):
    def broken(_context):
        raise OSError("нет доступа")

    monkeypatch.setattr(checkup, "CHECKS", (broken, lambda _c: [checkup.Finding("space_ok", GOOD)],
                                            lambda _c: [checkup.Finding("battery", BAD)]))
    shares = []
    assert [f.key for f in checkup.run(Context(), shares.append)] == ["battery", "space_ok"] and shares[-1] == 1
    assert checkup.run(Context(), stopped=lambda: True) == []


# --- папки игры и полоска ------------------------------------------------------------------------------------------------

def test_rooms_of_the_running_game(monkeypatch):
    paths = {5: "D:\\Games\\ragemp_v.exe", 6: "C:\\Steam\\steam.exe"}
    monkeypatch.setattr(winapi, "process_path", lambda pid: paths.get(pid, ""))
    library = [games.Game("GTA V", "d:\\steam\\common\\gta v", "steam")]
    monkeypatch.setattr(winapi, "processes", lambda: {9: ("gta5.exe", 5), 8: ("cs2.exe", 6)})
    assert games.rooms((9, "D:\\Steam\\common\\GTA V\\GTA5.exe", "GTA V"), library) == ["d:\\steam\\common\\gta v", "d:\\games"]
    assert games.rooms((8, "D:\\CS\\bin\\cs2.exe", "CS2"), library) == ["d:\\cs\\bin"]
    assert games.rooms(None, library) == []


def test_strip_goes_round_and_hides():
    spot, seen = "t", []
    for _ in range(7):
        spot = next_spot(spot)
        seen.append(spot)
    assert sorted(seen) == sorted((*SPOTS, "off")) and spot == "t" and next_spot("чушь") == SPOTS[0]


def test_strip_corners_on_the_second_monitor():
    area = Monitor("two", 1920, 0, 3840, 1080)
    assert screen.corner("tl", area, (300, 40), 8) == (1928, 8)
    assert screen.corner("br", area, (300, 40), 8) == (3532, 1032)
    assert screen.corner("t", area, (300, 40), 8) == (2730, 8)


def test_monitor_cannot_show_more_than_its_rate():
    assert screen.shown(243, 60) == 60 and screen.shown(41, 60) == 41 and screen.shown(90, 0) == 90
    assert [screen.tidy(h) for h in (0, 1, 59, 60, 143)] == [0, 0, 60, 60, 144]
