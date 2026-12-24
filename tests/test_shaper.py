import random
from collections import deque

import pytest

from nigimi.net import shaper
from nigimi.net.shaper import DROP, SEND, WAIT, Lane


def simulate(rate, offered, seconds, size=1400, step=0.001, **more):
    """Подаёт пакеты с заданной скоростью и считает, сколько прошло за секунду."""
    lane = Lane(rate)
    now, owed, out = 100.0, 0.0, 0
    end = now + seconds
    while now < end:
        owed += offered * step
        while owed >= size:
            owed -= size
            if lane.offer(now, size, size, **more) == SEND:
                out += size
        out += sum(lane.due(now))
        now += step
    return out / seconds, lane


@pytest.mark.parametrize("rate", [50_000, 500_000, 5_000_000])
def test_rate_is_kept(rate):
    got, lane = simulate(rate, offered=rate * 4, seconds=12)
    assert got == pytest.approx(rate, rel=0.06)
    assert lane.queued <= lane.room


def test_stubborn_sender_does_not_wait_long():
    # голос и игра по UDP сами не сбавляют: лишнее выбрасываем, чтобы не копить задержку
    got, lane = simulate(500_000, offered=2_000_000, seconds=12, patient=False)
    assert got == pytest.approx(500_000, rel=0.06)
    assert lane.dropped > 0
    assert lane.queued <= 0.61 * 500_000


def test_slow_program_is_not_touched():
    got, lane = simulate(1_000_000, offered=300_000, seconds=5)
    assert got == pytest.approx(300_000, rel=0.03)
    assert lane.dropped == 0
    assert lane.queued == 0


def test_coarse_timer_does_not_lower_speed():
    # таймер Windows просыпается раз в 15,6 мс: средняя скорость от этого не должна падать
    lane = Lane(800_000)
    now, out, owed = 10.0, 0, 0.0
    for _ in range(640):
        owed += 2_000_000 * 0.0156
        while owed >= 1400:
            owed -= 1400
            if lane.offer(now, 1400, 1400) == SEND:
                out += 1400
        now += 0.0156
        out += sum(lane.due(now))
    assert out / (640 * 0.0156) == pytest.approx(800_000, rel=0.06)


def test_big_packet_passes_even_at_tiny_rate():
    lane = Lane(1_000)
    assert lane.offer(0.0, 60_000, "a") == SEND
    assert lane.offer(0.0, 100, "b") == WAIT
    assert lane.due(1.0) == []
    assert lane.due(61.0) == ["b"]


def test_order_is_kept():
    lane = Lane(100_000)
    sent = []
    for i in range(30):
        if lane.offer(5.0, 1000, i) == SEND:
            sent.append(i)
    for i in range(40):
        sent += lane.due(5.0 + i / 100)
    assert sent == list(range(30))


def test_flush_returns_everything():
    lane = Lane(10_000)
    for i in range(10):
        lane.offer(0.0, 1000, i)
    waiting = lane.flush()
    assert waiting == sorted(waiting)
    assert lane.queued == 0 and lane.next_time() is None


def test_download_does_not_hold_other_connections():
    lane = Lane(100_000)
    for i in range(200):
        lane.offer(0.0, 1400, ("файл", i), key="файл")
    lane.offer(0.0, 500, ("страница", 0), key="страница")
    lane.offer(0.0, 500, ("страница", 1), key="страница")
    first = lane.due(0.1)
    assert ("страница", 0) in first and ("страница", 1) in first
    rest = [i for name, i in first + lane.due(9.0) if name == "файл"]
    assert rest == sorted(rest)


def test_connections_share_the_rate():
    lane = Lane(300_000)
    got = {"а": 0, "б": 0, "в": 0}
    for i in range(3000):
        now = 5 + i / 1000
        for name, size in (("а", 1400), ("б", 700), ("в", 1400)):
            if lane.offer(now, size, (name, size), key=name) == SEND:
                got[name] += size
        for name, size in lane.due(now):
            got[name] += size
    assert sum(got.values()) / 3 == pytest.approx(300_000, rel=0.06)
    assert max(got.values()) < 1.15 * min(got.values())


class Sender:
    """Простой TCP: шлёт всё окно за круг, после потери сбавляет, если умеет."""

    def __init__(self, window, rtt=0.05, listens=True):
        self.window, self.rtt, self.listens = window, rtt, listens
        self.flying, self.heard = 0, -1.0
        self.arrive = deque()  # когда пакет дойдёт до нас
        self.acks = deque()

    def run(self, lane, seconds, began=50.0, step=0.001):
        per, now = [], began
        for tick in range(int(seconds / step)):
            now = began + tick * step
            while self.acks and self.acks[0] <= now:
                self.acks.popleft()
                self.flying -= 1400
            free = self.window * step / self.rtt  # окно размазано по кругу, как в настоящей сети
            while self.flying + 1400 <= self.window and free > 0:
                self.flying += 1400
                free -= 1400
                self.arrive.append(now + self.rtt / 2)
            passed = 0
            while self.arrive and self.arrive[0] <= now:
                self.arrive.popleft()
                before = lane.dropped
                if lane.offer(now, 1400, "пакет") == SEND:
                    passed += 1
                if lane.dropped > before:
                    self.lost(now)
            before = lane.dropped
            passed += len(lane.due(now))
            if lane.dropped > before:
                self.lost(now)
            self.acks.extend([now + self.rtt / 2] * passed)
            if tick % 1000 == 0:
                per.append(0)
            per[-1] += passed * 1400
        return per

    def lost(self, now):
        self.flying -= 1400
        if self.listens and now > self.heard + 2 * self.rtt:
            self.heard, self.window = now, max(5600, self.window * 0.7)


@pytest.mark.parametrize("listens", [True, False], ids=["сбавляет", "не слышит намёков"])
def test_limit_on_running_download_is_smooth(listens):
    # загрузка идёт 10 МБ/с, включили 500 КБ/с: ни провалов, ни лишнего
    lane = Lane(500_000)
    per = Sender(500_000, listens=listens).run(lane, 12)
    assert all(speed == pytest.approx(500_000, rel=0.08) for speed in per), per
    assert lane.dropped < 40 * 1400  # раньше выбрасывались мегабайты, и загрузка замирала


def test_short_answer_loses_nothing():
    # ответ из нескольких пакетов терять нельзя: повтор придёт только через секунду
    lane = Lane(20_000)
    for i in range(12):
        lane.offer(3.0 + i * 0.05, 1400, i)
    lane.due(9.0)
    assert lane.dropped == 0


def test_zero_rate_is_refused():
    with pytest.raises(ValueError):
        Lane(0)


def test_spans_and_chunks():
    items = shaper.spans("in", "tcp", {5, 6, 7, 9, 20, 21})
    assert items == [("in", "tcp", 5, 7), ("in", "tcp", 9, 9), ("in", "tcp", 20, 21)]
    many = shaper.spans("out", "udp", set(range(1000, 3000, 2)))
    parts = shaper.chunks(many, budget=200)
    assert sum(len(p) for p in parts) == 1000
    assert all(sum(map(shaper.cost, p)) <= 200 for p in parts)


def test_filter_text():
    text = shaper.filter_text([("in", "tcp", 80, 80), ("out", "udp", 100, 110)])
    assert text == (
        "!loopback and ((inbound and tcp and (tcp.DstPort == 80)) or "
        "(outbound and udp and ((udp.SrcPort >= 100 and udp.SrcPort <= 110))))"
    )
    assert shaper.filter_text([]) == "false"


def ipv4(proto, sport, dport, payload=20):
    total = 20 + payload
    head = bytearray(20)
    head[0] = 0x45
    head[2:4] = total.to_bytes(2, "big")
    head[9] = proto
    body = bytearray(payload)
    body[0:2] = sport.to_bytes(2, "big")
    body[2:4] = dport.to_bytes(2, "big")
    return bytes(head + body)


def ipv6(proto, sport, dport, payload=20, ext=False):
    body = bytearray(payload)
    body[0:2] = sport.to_bytes(2, "big")
    body[2:4] = dport.to_bytes(2, "big")
    extra = bytes([proto, 0] + [0] * 6) if ext else b""
    head = bytearray(40)
    head[0] = 0x60
    head[4:6] = (len(extra) + payload).to_bytes(2, "big")
    head[6] = 0 if ext else proto
    return bytes(head) + extra + bytes(body)


def test_packet_batch_is_split():
    packets = [ipv4(6, 1000, 443), ipv6(17, 443, 2000, 33), ipv4(17, 53, 3000, 8)]
    blob = b"\x00\x00" + b"".join(packets)
    at, sizes = 2, []
    while at < len(blob):
        n = shaper.packet_length(blob, at, len(blob))
        assert n
        sizes.append(n)
        at += n
    assert sizes == [len(p) for p in packets]


def test_about_packet():
    who, key, patient, head = shaper.about(ipv4(6, 1000, 443), 0, True)
    assert (who, patient, head) == (("tcp", 1000), True, 20)
    assert key != shaper.about(ipv4(6, 1000, 444), 0, True)[1]
    assert shaper.about(ipv4(6, 443, 1000), 0, False)[0] == ("tcp", 1000)
    assert shaper.about(ipv6(17, 5, 6), 0, True)[0] == ("udp", 5)
    assert shaper.about(ipv6(17, 5, 6, ext=True), 0, False)[0] == ("udp", 6)
    assert shaper.about(ipv4(17, 443, 6), 0, False)[2]  # QUIC сбавляет сам
    assert not shaper.about(ipv4(17, 3074, 6), 0, False)[2]
    assert shaper.about(ipv4(1, 5, 6), 0, True) is None


@pytest.mark.parametrize("make, side", [(ipv4, 4), (ipv6, 16)])
def test_connection_has_one_name_both_ways(make, side):
    def turned(packet, at):
        return packet[:at] + b"\x01" * side + b"\x02" * side + packet[at + 2 * side:]

    def back(packet, at):
        return packet[:at] + b"\x02" * side + b"\x01" * side + packet[at + 2 * side:]

    at = 12 if side == 4 else 8
    there = shaper.about(turned(make(6, 1000, 443), at), 0, True)
    here = shaper.about(back(make(6, 443, 1000), at), 0, False)
    assert there == here
    # так же соединение называет tables.window_scales
    assert there[1] == b"\x01" * side + b"\x02" * side + (1000).to_bytes(2, "big") + (443).to_bytes(2, "big")


def tcp(window, flags=0x10):
    packet = bytearray(ipv4(6, 1000, 443))
    packet[33], packet[34:36] = flags, window.to_bytes(2, "big")
    return bytes(packet)


def test_window_is_only_made_smaller():
    small = shaper.narrow(tcp(16384), 20, 8, 250_000)
    assert int.from_bytes(small[34:36], "big") == 250_000 >> 8
    assert small[:34] + small[36:] == tcp(0)[:34] + tcp(0)[36:]  # остальное не тронуто
    assert shaper.narrow(tcp(900), 20, 8, 250_000) is None
    assert shaper.narrow(tcp(0), 20, 8, 250_000) is None  # программа сама не читает: закрытое окно не открываем
    assert shaper.narrow(tcp(16384, flags=0x02), 20, 8, 250_000) is None  # знакомство: окно ещё без сдвига
    assert int.from_bytes(shaper.narrow(tcp(500), 20, 14, 6000)[34:36], "big") == 1  # закрыть его совсем нельзя


def test_window_is_shared_by_connections():
    lane = Lane(400_000)
    assert lane.window() == 200_000
    for i in range(400):
        lane.offer(0.0, 1400, i, key=i % 4)
    assert lane.window() == 50_000
    assert Lane(3_000).window() == shaper.LEAST


def test_tame_connection_gets_no_hints():
    lane = Lane(100_000)
    for i in range(60):
        lane.offer(0.0, 1400, i, tame=True)
    lane.due(9.0)
    assert lane.dropped == 0


def test_garbage_does_not_loop():
    rnd = random.Random(7)
    for _ in range(300):
        blob = bytes(rnd.randrange(256) for _ in range(60))
        n = shaper.packet_length(blob, 0, len(blob))
        assert 0 <= n <= len(blob)


def test_drop_is_reported():
    lane = Lane(10_000, room=5_000)
    results = {lane.offer(0.0, 1000, i) for i in range(20)}
    assert DROP in results
