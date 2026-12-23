"""Пинг и потери: верим только тому, что видно с нескольких сторон."""

import random

import pytest

from nigimi.net import ping
from nigimi.net.ping import PingWatch, line_loss


def line(lost, count=20, took=30.0, seed=1):
    """Замеры, из которых потерялась ровно такая доля процентов."""
    samples = [-1.0] * round(count * lost / 100) + [took] * (count - round(count * lost / 100))
    random.Random(seed).shuffle(samples)
    return samples


@pytest.mark.parametrize("lines, wanted", [
    ([line(0), line(0), line(0), line(0)], 0),
    ([line(35), line(0), line(0), line(0)], 0),  # один адрес бережёт силы
    ([line(35), line(0), line(100), line(0)], 0),  # ещё один замолчал, а два отвечают на всё
    ([line(35, seed=1), line(30, seed=2), line(40, seed=3), line(35, seed=4)], 35),  # теряет сама линия
    ([line(100), line(100), line(0), line(0)], 0),
])
def test_one_silent_address_is_not_a_loss(lines, wanted):
    assert line_loss(lines) == wanted


def test_closed_addresses_are_not_counted():
    """В сети открыты только два адреса из четырёх: судим по ним, а закрытые потерей не считаем."""
    closed = [-1.0] * 20
    assert line_loss([closed, closed, line(0), line(0)]) == 0
    assert line_loss([closed, closed, line(20), line(25)]) == 20


def test_one_witness_is_not_enough():
    assert line_loss([]) == line_loss([line(30)]) == line_loss([line(30), [-1.0] * 20]) == -1
    assert line_loss([line(0, count=3), line(0, count=3)]) == -1  # только начали мерить


def test_dead_internet_is_a_full_loss():
    gone = [30.0] * 40 + [-1.0] * 20
    assert line_loss([gone] * 4) == 100


def watch(anchors=0, server=None, ttl=0, frank=False):
    made = PingWatch()
    for number, samples in enumerate(made.lines.values()):
        samples.extend(line(anchors, seed=number))
    if server is not None:
        made.aim("185.71.66.20", ttl)
        made.server.extend(server)
        made._frank = frank
    return made


def test_silent_server_does_not_invent_losses():
    """Сервер на пинг не отвечает, узел перед ним отвечает через раз: раньше это показывали как потери."""
    assert watch(server=line(45), ttl=9).loss() == 0
    assert watch(anchors=20, server=line(45), ttl=9).loss() == 20


def test_server_is_believed_after_it_answered_everything():
    assert watch(server=line(35)).loss() == 0
    assert watch(server=line(15), frank=True).loss() == 15
    assert watch(anchors=30, server=line(0), frank=True).loss() == 30


class Wire:
    """Вместо Windows: какие адреса и когда отвечают."""

    def __init__(self, answers):
        self.answers = answers

    def ping(self, address, _timeout=900, _ttl=0):
        return self.answers[address].pop(0) if self.answers[address] else 25.0


def test_frank_server_is_noticed():
    made, stop = PingWatch(), ping.threading.Event()
    made.aim("185.71.66.20")
    wire = Wire({"185.71.66.20": [25.0, -1.0] + [25.0] * 19})
    for _ in range(21):
        made._watch_server(stop, wire)
    assert not made._frank
    made._watch_server(stop, wire)
    assert made._frank
    made.aim("185.71.66.21")  # другой сервер: доверие начинается заново
    assert not made._frank and not made.server


def test_shown_address_changes_only_when_it_falls_silent():
    made, stop = PingWatch(), ping.threading.Event()
    wire = Wire({a: [] for a in ping.TARGETS})
    wire.answers["8.8.8.8"] = [12.0] * 3 + [-1.0] * 6
    assert made.internet == []

    def second():
        for address in ping.TARGETS:
            made._watch_line(stop, wire, address)

    second()
    assert made.target == ""
    second()
    assert made.target == "8.8.8.8" and made.internet == [12.0, 12.0]
    for _ in range(6):
        second()
    assert made.target == "8.8.8.8"  # пять промахов ещё терпим
    second()
    second()
    assert made.target != "8.8.8.8" and made.internet[-1] == 25.0


def test_no_internet_shows_nothing():
    made, stop = PingWatch(), ping.threading.Event()
    wire = Wire({a: [-1.0] * 50 for a in ping.TARGETS})
    for _ in range(10):
        for address in ping.TARGETS:
            made._watch_line(stop, wire, address)
    assert made.internet == [] and made.loss() == -1
