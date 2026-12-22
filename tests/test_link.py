"""Связь: кто виноват в потерях, что считать домом и какой адрес сервером игры."""

import pytest

from nigimi.net import peers, route
from nigimi.net.ping import is_private
from nigimi.net.route import Hop


def hop(number, address, lost=0, ping=20.0, jump=0.0, final=False):
    """Узел с заданной долей потерь из 25 замеров."""
    good = [ping + (jump if n % 2 else 0) for n in range(25 - lost)]
    return Hop(number, address, good + [-1.0] * lost, final)


def test_losses_begin_at_home():
    way = [hop(1, "192.168.1.1", 5, 2), hop(2, "100.64.0.1", 6), hop(3, "188.1.1.1", 5), hop(4, "8.8.8.8", 5, final=True)]
    assert route.judge(way).where == route.HOME


def test_losses_begin_at_the_provider():
    way = [hop(1, "192.168.1.1", 0, 1), hop(2, "100.64.0.1", 5), hop(3, "188.1.1.1", 6), hop(4, "8.8.8.8", 5, final=True)]
    verdict = route.judge(way)
    assert (verdict.where, verdict.hop) == (route.PROVIDER, 2) and round(verdict.loss) == 20


def test_losses_begin_far_away():
    way = [hop(1, "192.168.1.1")] + [hop(n, f"80.1.1.{n}") for n in range(2, 8)] + [hop(8, "9.9.9.9", 5, final=True)]
    assert route.judge(way).where == route.FAR


def test_lazy_router_is_not_blamed():
    """Узел посередине отвечает через раз, но дальше всё доходит: это не потери."""
    way = [hop(1, "192.168.1.1", ping=1), hop(2, "80.1.1.2", 15), Hop(3), hop(4, "80.1.1.4"), hop(5, "9.9.9.9", final=True)]
    assert route.judge(way).where == route.GOOD
    assert route.real_loss(way) == [0, 0, 0, 0, 0]


def test_jumpy_wifi_without_losses():
    way = [hop(1, "192.168.1.1", 0, 5, 40), hop(2, "80.1.1.2"), hop(3, "9.9.9.9", final=True)]
    assert route.judge(way).where == route.HOME


def test_silence_is_not_a_verdict():
    assert route.judge([]).where == route.SILENT
    assert route.judge([Hop(1, "192.168.1.1", [-1.0] * 25)]).where == route.SILENT


@pytest.mark.parametrize("address,private", [("192.168.0.1", True), ("10.0.0.1", True), ("172.20.1.1", True),
                                             ("172.40.1.1", False), ("100.64.0.1", True), ("8.8.8.8", False)])
def test_inner_addresses(address, private):
    """Домашняя сеть и внутренняя сеть провайдера: игровых серверов там не бывает."""
    assert is_private(address) == private


def test_game_server_speaks_udp():
    """Картинки по TCP весят больше, но сервер игры тот, с кем она говорит по UDP."""
    look = peers.Peek({}, {7: [("104.16.1.1", False, 900_000), ("185.71.66.20", True, 40_000), ("192.168.1.5", True, 90_000)],
                           8: [("1.2.3.4", False, 5_000)], 9: [("1.2.3.4", True, 90)]})
    assert [look.server(pid) for pid in (7, 8, 9, 10)] == ["185.71.66.20", "1.2.3.4", "", ""]


def test_far_address_is_the_one_that_is_not_ours():
    """У приёма и отдачи адреса стоят в разном порядке."""
    ours, server = bytes([192, 168, 1, 5]), bytes([185, 71, 66, 20])
    seen = {(7, True, server, ours): 1000, (7, True, ours, server): 500, (7, True, ours, ours): 70}
    assert peers.sort_out(seen, {"192.168.1.5"}) == {7: [("185.71.66.20", True, 1500)]}
