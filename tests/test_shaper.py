import random

import pytest

from nigimi.net import shaper
from nigimi.net.shaper import DROP, SEND, WAIT, Lane


def simulate(rate, offered, seconds, size=1400, step=0.001, max_delay=0.6):
    """Подаёт пакеты с заданной скоростью и считает, сколько прошло за секунду."""
    lane = Lane(rate, max_delay=max_delay, seed=1)
    now, owed, out = 100.0, 0.0, 0
    end = now + seconds
    while now < end:
        owed += offered * step
        while owed >= size:
            owed -= size
            if lane.offer(now, size, size) == SEND:
                out += size
        out += sum(lane.due(now))
        now += step
    return out / seconds, lane


@pytest.mark.parametrize("rate", [50_000, 500_000, 5_000_000])
def test_rate_is_kept(rate):
    got, lane = simulate(rate, offered=rate * 4, seconds=12)
    assert got == pytest.approx(rate, rel=0.06)
    assert lane.dropped > 0


def test_slow_program_is_not_touched():
    got, lane = simulate(1_000_000, offered=300_000, seconds=5)
    assert got == pytest.approx(300_000, rel=0.03)
    assert lane.dropped == 0
    assert lane.queued == 0


def test_coarse_timer_does_not_lower_speed():
    # таймер Windows просыпается раз в 15,6 мс: средняя скорость от этого не должна падать
    lane = Lane(800_000, seed=2)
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
    sent += lane.due(6.0)
    assert sent == list(range(30))


def test_flush_returns_everything():
    lane = Lane(10_000)
    for i in range(10):
        lane.offer(0.0, 1000, i)
    waiting = lane.flush()
    assert waiting == sorted(waiting)
    assert lane.queued == 0 and lane.next_time() is None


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


def test_local_port():
    assert shaper.local_port(ipv4(6, 1000, 443), 0, True) == ("tcp", 1000)
    assert shaper.local_port(ipv4(6, 443, 1000), 0, False) == ("tcp", 1000)
    assert shaper.local_port(ipv6(17, 5, 6), 0, True) == ("udp", 5)
    assert shaper.local_port(ipv6(17, 5, 6, ext=True), 0, False) == ("udp", 6)
    assert shaper.local_port(ipv4(1, 5, 6), 0, True) is None


def test_garbage_does_not_loop():
    rnd = random.Random(7)
    for _ in range(300):
        blob = bytes(rnd.randrange(256) for _ in range(60))
        n = shaper.packet_length(blob, 0, len(blob))
        assert 0 <= n <= len(blob)


def test_drop_is_reported():
    lane = Lane(10_000, max_delay=0.2, min_queue=0, seed=3)
    results = {lane.offer(0.0, 1000, i) for i in range(20)}
    assert DROP in results
