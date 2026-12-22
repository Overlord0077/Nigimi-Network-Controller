import pytest

from nigimi.net import dns, ping
from nigimi.system import fps
from nigimi.system.hotkeys import parse


def test_ping_summary():
    result = ping.summary([10, 12, -1, 11])
    assert result["ping"] == pytest.approx(11)
    assert result["jitter"] == pytest.approx(1.5)
    assert result["loss"] == pytest.approx(25)
    assert ping.summary([]) == {"ping": -1.0, "jitter": -1.0, "loss": -1.0}
    assert ping.summary([-1, -1]) == {"ping": -1.0, "jitter": -1.0, "loss": 100.0}


def test_dns_question_and_addresses():
    packet = dns.question("steampowered.com", 0x1234)
    assert packet[:2] == b"\x12\x34" and b"\x0csteampowered\x03com\x00" in packet
    assert dns.valid("1.1.1.1, 2606:4700:4700::1111") == ["1.1.1.1", "2606:4700:4700::1111"]
    for bad in ("1.1.1", "0.0.0.0", "привет"):
        with pytest.raises(ValueError):
            dns.valid(bad)


def test_fps_summary():
    assert fps.summarize([]).fps == 0
    steady = fps.summarize([10.0] * 200)
    assert steady.fps == pytest.approx(100) and steady.low == pytest.approx(100)
    stutter = fps.summarize([10.0] * 198 + [50.0, 50.0])
    assert stutter.low == pytest.approx(20)


def test_fps_takes_main_window():
    head = "Application,ProcessID,SwapChainAddress,msBetweenPresents\n"
    body = "".join("game.exe,1,0xAA,8.0\n" for _ in range(50)) + "game.exe,1,0xBB,99\n" + "мусор\n"
    assert fps.parse(head + body) == [8.0] * 50


def test_hotkey_parsing():
    assert parse("Ctrl+Alt+N") == (0x3, 0x4E)
    assert parse("ctrl + shift + F5") == (0x6, 0x74)
    assert parse("F8") == (0, 0x77)
    for bad in ("", "N", "Ctrl+", "Ctrl+Щ", "Foo+N"):
        with pytest.raises(ValueError):
            parse(bad)
