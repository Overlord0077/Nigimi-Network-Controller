from nigimi.net import divert, limiter, shaper


def make(monkeypatch, table):
    """Лимитер без драйвера: одна программа и подставная таблица соединений Windows."""
    one = limiter.Limiter()
    one._apps["c:\\a.exe"] = limiter.App("c:\\a.exe")
    monkeypatch.setattr(one._paths, "get", lambda pid: {7: "c:\\a.exe"}.get(pid, ""))
    monkeypatch.setattr(limiter.tables, "ports_by_pid", lambda: table(one))
    return one, one._apps["c:\\a.exe"]


def connect(one, app, port, at):
    app.ports["tcp"].add(port)
    one._owner[("tcp", port)] = app
    one._seen[("tcp", port)] = at


def test_connection_opened_while_reading_table_is_kept(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(limiter.time, "monotonic", lambda: clock[0])

    def table(one):
        connect(one, one._apps["c:\\a.exe"], 5001, clock[0])  # открылось, а в прочитанной таблице его ещё нет
        return {7: {5000}}, {}

    one, app = make(monkeypatch, table)
    one._resync()
    assert app.ports["tcp"] == {5000, 5001}
    assert ("tcp", 5001) in one._owner


def test_closed_connection_is_forgotten(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(limiter.time, "monotonic", lambda: clock[0])
    one, app = make(monkeypatch, lambda _one: ({7: {5000}}, {}))
    connect(one, app, 5001, 100.0)
    clock[0] += limiter.YOUNG * 2
    one._resync()
    assert app.ports["tcp"] == {5000}
    assert ("tcp", 5001) not in one._owner and not one._seen


HOME, SITE = b"\x0a\x00\x00\x02", b"\x01\x02\x03\x04"
LINE = HOME + SITE + (5000).to_bytes(2, "big") + (443).to_bytes(2, "big")


def answer(window):
    """Наш ответ серверу: «получила, места ещё столько»."""
    packet = bytearray(40)
    packet[0], packet[2:4], packet[9] = 0x45, (40).to_bytes(2, "big"), 6
    packet[12:20], packet[20:24] = LINE[:8], LINE[8:]
    packet[33], packet[34:36] = 0x10, window.to_bytes(2, "big")
    return bytes(packet)


def through(one, packet):
    """Проводит пакет через лимитер и возвращает то, что ушло в сеть."""
    sent, addr = [], bytearray(divert.ADDRESS_SIZE)
    addr[divert.FLAGS_OFFSET] = divert.OUTBOUND_BIT | divert.TCP_SUM_BIT
    one._send = sent.extend
    one._sort(bytearray(packet), len(packet), addr, 1)
    (out, where), = sent
    return int.from_bytes(out[34:36], "big"), bool(where[divert.FLAGS_OFFSET] & divert.TCP_SUM_BIT)


def test_server_is_told_there_is_little_room(monkeypatch):
    one, app = make(monkeypatch, lambda _one: ({7: {5000}}, {}))
    app.down = shaper.Lane(512_000)
    one._resync()
    monkeypatch.setattr(limiter.tables, "window_scales", lambda ports, known: {LINE: 8} if ports == {5000} else {})
    one._dirty.clear()
    assert through(one, answer(16384)) == (16384, True)  # сдвиг ещё не известен: ничего не трогаем, но спрашиваем
    assert one._dirty.is_set() and LINE in one._asked
    one._learn()
    assert through(one, answer(16384)) == (1000, False) and not one._asked  # сумму пересчитает драйвер
    assert through(one, answer(700)) == (700, True)


def test_unknown_scale_is_left_alone(monkeypatch):
    one, app = make(monkeypatch, lambda _one: ({7: {5000}}, {}))
    app.down = shaper.Lane(512_000)
    one._resync()
    monkeypatch.setattr(limiter.tables, "window_scales", lambda ports, known: {LINE: None})
    one._learn()
    one._dirty.clear()
    assert through(one, answer(16384)) == (16384, True)
    assert not one._dirty.is_set()  # Windows уже ответила, что не знает


def test_closed_connection_forgets_its_scale(monkeypatch):
    table = {7: {5000}}
    one, app = make(monkeypatch, lambda _one: (table, {}))
    app.down = shaper.Lane(512_000)
    one._resync()
    one._scales[LINE] = 8
    table[7] = {5001}
    one._resync()
    assert not one._scales
