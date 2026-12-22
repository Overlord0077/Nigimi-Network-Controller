from nigimi.net import limiter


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
