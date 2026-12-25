"""DNS и звонок между копиями программы на настоящей Windows."""

import subprocess
import threading
import time

import pytest

from nigimi.net import dns, doh
from nigimi.system import single

encrypted = pytest.mark.skipif(not doh.CAN, reason="шифровать умеет только Windows 11")


@pytest.fixture
def closed():
    """Провайдер, который не выпускает обычные вопросы к чужим DNS: порт 53 закрыт для всех, и для самой Windows."""
    def rule(what, *rest):
        for kind in ("UDP", "TCP"):
            subprocess.run(["netsh", "advfirewall", "firewall", what, "rule", f"name=nigimi-53-{kind}", *rest,
                            *(["protocol=" + kind, "remoteport=53"] if rest else [])], check=True, capture_output=True)

    rule("add", "dir=out", "action=block")
    yield
    rule("delete")


def test_all_servers_are_measured_both_ways(report):
    heard = {}
    began = time.monotonic()
    stolen = dns.measure_all({one.key: list(one.v4) for one in dns.SERVERS} | {"nobody": [dns.NOBODY]},
                             lambda key, way, reply: heard.update({(key, way): reply}))
    report(f"замер DNS занял {time.monotonic() - began:.1f} с, перехватывают: {stolen}, "
           + ", ".join(f"{key} {way} {reply.ms:.0f} мс" for (key, way), reply in sorted(heard.items())))
    assert not stolen and not heard["nobody", dns.PLAIN].good
    for way in dns.ways(["1.1.1.1"]):
        assert sum(heard[one.key, way].good for one in dns.SERVERS) >= 5  # кто-то один может и прилечь


def test_dns_applies_and_comes_back(report):
    card = dns.adapter()
    before, acting = dns.manual(card), dns.current(card)
    try:
        assert dns.apply(card, ["1.1.1.1", "1.0.0.1"], ["2606:4700:4700::1111"]) == dns.PLAIN
        assert dns.manual(card)["v4"] == ["1.1.1.1", "1.0.0.1"]
        assert dns.works()
    finally:
        dns.restore(card, before)
    assert dns.manual(card) == before
    assert dns.current(card) == acting
    assert dns.works()
    report(f"DNS был {acting}, ставили 1.1.1.1, вернулся {dns.current(card)}")


@encrypted
def test_encrypted_dns_goes_where_the_usual_one_is_closed(closed, report):
    card = dns.adapter()
    before = dns.manual(card)
    dns.flush()
    assert not dns.works(4)
    try:
        for one in dns.SERVERS:
            began = time.monotonic()
            assert dns.apply(card, list(one.v4), list(one.v6)) == dns.SECURE, one.name
            stands = dns.manual(card)
            assert stands["v4"] == list(one.v4) and stands["doh"][one.v4[0]] == [one.doh, doh.ENABLE | doh.FALLBACK]
            report(f"порт 53 закрыт, {one.name} встал зашифрованным за {time.monotonic() - began:.1f} с")
        # откат возвращает и сервер, и шифрование
        dns.restore(card, before)
        assert dns.manual(card) == before
        dns.restore(card, stands)
        assert dns.manual(card) == stands and dns.works()
    finally:
        dns.restore(card, before)
    assert dns.manual(card) == before


@encrypted
def test_encryption_is_wiped_with_the_server():
    card = dns.adapter()
    before = dns.manual(card)
    try:
        assert dns.apply(card, ["9.9.9.9"], [], secure=True) == dns.SECURE and dns.manual(card)["doh"]
        assert dns.apply(card, ["9.9.9.9"], []) == dns.PLAIN and "doh" not in dns.manual(card)
    finally:
        dns.restore(card, before)


def test_silent_dns_changes_nothing(monkeypatch):
    touched = []
    monkeypatch.setattr(dns, "_set", lambda *args: touched.append(args))
    with pytest.raises(dns.Silent):
        dns.apply(dns.adapter(), [dns.NOBODY], [])
    assert not touched and dns.works()


def test_dns_that_opens_nothing_is_undone(monkeypatch):
    card = dns.adapter()
    before = dns.manual(card)
    monkeypatch.setattr(dns, "reach", lambda _addresses: {dns.PLAIN: [dns.NOBODY], dns.SECURE: []})
    with pytest.raises(dns.Broken):
        dns.apply(card, [dns.NOBODY], [])
    assert dns.manual(card) == before
    assert dns.works()


def test_second_copy_calls_the_first(report):
    shown, closed = threading.Event(), threading.Event()
    assert not single.ring(single.SHOW)
    bell = single.Doorbell({single.SHOW: shown.set, single.QUIT: closed.set})
    try:
        assert single.exists(single.SHOW)
        assert single.ring(single.SHOW) and shown.wait(3)
        assert not closed.is_set()
        assert single.ring(single.QUIT) and closed.wait(3)
    finally:
        bell.close()
    assert not single.exists(single.SHOW)
