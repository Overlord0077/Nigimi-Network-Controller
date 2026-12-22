"""DNS и звонок между копиями программы на настоящей Windows."""

import threading

import pytest

from nigimi.net import dns
from nigimi.system import single


def test_dns_applies_and_comes_back(report):
    card = dns.adapter()
    before, acting = dns.manual(card), dns.current(card)
    try:
        dns.apply(card, ["1.1.1.1", "1.0.0.1"], ["2606:4700:4700::1111"])
        assert dns.manual(card)["v4"] == ["1.1.1.1", "1.0.0.1"]
        assert dns.works()
    finally:
        dns.restore(card, before)
    assert dns.manual(card) == before
    assert dns.current(card) == acting
    assert dns.works()
    report(f"DNS был {acting}, ставили 1.1.1.1, вернулся {dns.current(card)}")


def test_dead_dns_is_undone(report):
    card = dns.adapter()
    before = dns.manual(card)
    with pytest.raises(OSError):
        dns.apply(card, ["192.0.2.1"], [])  # адрес для документации, на нём никто не отвечает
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
