"""DNS без Windows: каким способом спрашивать серверы, как ставить и что об этом сказать."""

import pytest
from PySide6.QtCore import QCoreApplication

from nigimi.core import i18n
from nigimi.core.config import Config
from nigimi.core.journal import Journal
from nigimi.net import dns
from nigimi.ui.bridge import system as page

FAST, SPARE = "1.1.1.1", "1.0.0.1"
ROUTER = "192.168.1.1"


class Net:
    """Выдуманный интернет: кто и за сколько отвечает. plain и secure: адрес -> миллисекунды."""

    def __init__(self) -> None:
        self.plain: dict[str, float] = {}
        self.secure: dict[str, float] = {}
        self.asked: list[tuple[str, str]] = []

    def ask(self, server, name, timeout=0.0):
        self.asked.append((server, name))
        return self.plain.get(server, -1.0)

    def ask_secure(self, server, template, name, timeout=0.0):
        assert template.startswith("https://")
        return self.secure.get(server, -1.0)


@pytest.fixture
def net(monkeypatch):
    one = Net()
    monkeypatch.setattr(dns, "ask", one.ask)
    monkeypatch.setattr(dns.doh, "ask", one.ask_secure)
    monkeypatch.setattr(dns.doh, "CAN", True)
    return one


@pytest.fixture
def card(monkeypatch):
    """Сетевой адаптер, который помнит, что ему прописали."""

    class Card:
        def __init__(self) -> None:
            self.v4, self.links, self.log = [], {}, []
            self.opens = lambda: True  # открываются ли сайты

        def put(self, _card, family, servers, links=None):
            if family == 4:
                self.v4, self.links = list(servers), {a: links[a] for a in servers if links and a in links}
                self.log.append((*servers, "шифр" if self.links else ""))

        def manual(self, _card):
            return {"v4": self.v4} | ({"doh": self.links} if self.links else {})

    one = Card()
    monkeypatch.setattr(dns, "_set", one.put)
    monkeypatch.setattr(dns, "manual", one.manual)
    monkeypatch.setattr(dns, "works", lambda: one.opens())
    monkeypatch.setattr(dns, "flush", lambda: True)
    monkeypatch.setattr(dns, "has_ipv6", lambda _card: False)
    monkeypatch.setattr(dns, "_stored", lambda *_args: [])
    monkeypatch.setattr(dns, "adapter", lambda: "{1}")
    monkeypatch.setattr(dns, "current", lambda _card: one.v4 or [ROUTER])
    monkeypatch.setattr(dns, "given", lambda _card: [ROUTER])
    return one


# --- замер ---------------------------------------------------------------------------------------

def test_silent_server_is_not_asked_to_the_end(net):
    assert dns.measure(FAST, dns.PLAIN) == dns.Reply() and len(net.asked) == dns.PATIENCE[dns.PLAIN]
    assert not dns.Reply().good


def test_lost_answers_are_counted(monkeypatch):
    times = iter([30.0, -1.0, 10.0, 20.0, 40.0])
    monkeypatch.setattr(dns, "ask", lambda *_args: next(times))
    reply = dns.measure(FAST, dns.PLAIN)
    assert reply == dns.Reply(30.0, 20.0) and reply.good
    assert not dns.Reply(30.0, 60.0).good


def test_spare_address_answers_for_the_main_one(net):
    net.plain = {SPARE: 25.0}
    told = {}
    stolen = dns.measure_all({"a": [FAST, SPARE], "router": [ROUTER]}, lambda key, way, reply: told.update({(key, way): reply.ms}))
    assert not stolen and told == {("a", dns.PLAIN): 25.0, ("a", dns.SECURE): -1.0, ("router", dns.PLAIN): -1.0}


def test_old_windows_asks_only_the_usual_way(net, monkeypatch):
    monkeypatch.setattr(dns.doh, "CAN", False)
    assert dns.ways([FAST]) == [dns.PLAIN]


def test_every_server_has_its_encrypted_address():
    assert all(dns.template(address) == one.doh for one in dns.SERVERS for address in (*one.v4, *one.v6))
    assert dns.template("2606:4700:4700:0::1111") == dns.template(FAST) and dns.template(ROUTER) == ""


# --- смена -----------------------------------------------------------------------------------------

def test_silent_server_changes_nothing(net, card):
    with pytest.raises(dns.Silent):
        dns.apply("{1}", [FAST, SPARE], [])
    assert not card.log


@pytest.mark.parametrize(("plain", "secure", "wish", "way"), [
    ({FAST: 9.0}, {FAST: 20.0}, False, dns.PLAIN), ({FAST: 9.0}, {FAST: 20.0}, True, dns.SECURE),
    ({}, {FAST: 20.0}, False, dns.SECURE), ({FAST: 9.0}, {}, True, dns.PLAIN),
    ({FAST: 9.0, dns.NOBODY: 3.0}, {FAST: 20.0}, False, dns.SECURE), ({FAST: 9.0, dns.NOBODY: 3.0}, {}, False, dns.PLAIN),
])
def test_the_way_that_works_is_chosen(net, card, plain, secure, wish, way):
    net.plain, net.secure = plain, secure
    assert dns.apply("{1}", [FAST], [], wish) == way
    assert card.v4 == [FAST] and card.links == ({FAST: (dns.template(FAST), 6)} if way == dns.SECURE else {})


def test_the_one_who_answers_goes_first(net, card):
    net.plain = {SPARE: 9.0}
    dns.apply("{1}", [FAST, SPARE], [])
    assert card.v4 == [SPARE, FAST]


def test_second_way_is_tried_before_giving_up(net, card):
    net.plain, net.secure = {FAST: 9.0}, {FAST: 20.0}
    card.opens = lambda: bool(card.links)
    assert dns.apply("{1}", [FAST], []) == dns.SECURE and card.log == [(FAST, ""), (FAST, "шифр")]


def test_previous_servers_come_back_with_their_encryption(net, card):
    net.plain = net.secure = {FAST: 9.0}
    card.put("{1}", 4, ["9.9.9.9"], {"9.9.9.9": (dns.template("9.9.9.9"), 6)})
    card.opens = lambda: False
    with pytest.raises(dns.Broken):
        dns.apply("{1}", [FAST], [])
    assert card.v4 == ["9.9.9.9"] and card.links


# --- страница --------------------------------------------------------------------------------------

class Jobs:
    def run(self, job, done=None, fail=None):
        try:
            result = job()
        except Exception as error:  # noqa: BLE001
            fail(error)
            return
        if done:
            done(result)

    def ui(self, job):
        job()


@pytest.fixture
def desk(net, card):
    QCoreApplication.instance() or QCoreApplication([])
    i18n.use("ru")
    one = page.Dns(Config(), Jobs(), Journal())
    one.refresh()
    return one


def row(desk, key):
    return desk.servers.find(key)


def test_what_measuring_tells(net, desk):
    net.plain = {ROUTER: 40.0} | {address: 30.0 - at for at, one in enumerate(dns.SERVERS) for address in one.v4}
    desk.measure()
    assert desk.busy == "" and desk.noteKind == "ok" and "Yandex" in desk.note and "25 мс" in desk.note
    assert row(desk, "yandex")["best"] and not row(desk, "auto")["best"] and row(desk, "auto")["ms"] == 40
    net.plain[ROUTER] = 5.0
    desk.measure()
    assert row(desk, "auto")["best"] and not row(desk, "yandex")["best"] and "роутера" in desk.note


def test_blocked_dns_is_explained_and_measured_encrypted(net, desk):
    net.plain, net.secure = {ROUTER: 40.0}, {one.v4[0]: 30.0 + at for at, one in enumerate(dns.SERVERS)}
    desk.measure()
    assert "не пропускает" in desk.note and desk.noteKind == "info"
    assert row(desk, "cloudflare")["best"] and row(desk, "cloudflare")["secure"] and row(desk, "google")["ms"] == 31
    assert not row(desk, "auto")["secure"]


def test_stolen_questions_are_noticed(net, desk):
    net.plain = {ROUTER: 5.0, dns.NOBODY: 5.0} | {address: 5.0 for one in dns.SERVERS for address in one.v4}
    net.secure = {FAST: 30.0}
    desk.measure()
    assert "перехватывает" in desk.note and row(desk, "cloudflare")["ms"] == 30 and row(desk, "cloudflare")["secure"]


@pytest.mark.parametrize(("can", "words"), [(True, "ни обычно, ни зашифрованно"), (False, "Windows 11")])
def test_silence_is_explained(net, desk, monkeypatch, can, words):
    monkeypatch.setattr(dns.doh, "CAN", can)
    net.plain = {ROUTER: 5.0}
    desk.measure()
    assert desk.noteKind == "warn" and words in desk.note
    assert row(desk, "google")["measured"] and row(desk, "google")["ms"] < 0


def test_setting_tells_how_it_ended(net, card, desk):
    desk.apply("cloudflare")
    assert desk.noteKind == "bad" and "не трогала" in desk.note and not card.log and not desk._journal.entries()
    net.secure = {FAST: 30.0}
    desk.apply("cloudflare")
    assert desk.noteKind == "ok" and "зашифрованы" in desk.note and desk.locked and row(desk, "cloudflare")["current"]
    assert len(desk._journal.entries(only_active=True)) == 1
    desk.apply("auto")
    assert card.v4 == [] and row(desk, "auto")["current"] and not desk.locked and "Вернула" in desk.note
    assert not desk._journal.entries(only_active=True)


def test_broken_sites_bring_the_old_server_back(net, card, desk):
    net.plain, card.opens = {FAST: 9.0}, lambda: False
    desk.apply("cloudflare")
    assert "вернула прежний" in desk.note and card.v4 == [] and row(desk, "auto")["current"]


def test_encryption_switch_resets_the_server_at_once(net, card, desk):
    net.plain, net.secure = {FAST: 9.0}, {FAST: 30.0}
    desk.setSecure(True)
    assert not card.log and desk.secure  # пока стоит DNS от роутера, шифровать нечего
    desk.apply("cloudflare")
    assert desk.locked
    desk.setSecure(False)
    assert card.v4 == [FAST, SPARE] and not card.links and not desk.locked


def test_own_address_is_checked(net, card, desk):
    assert not desk.setCustom("привет") and not desk.setCustom("2606:4700:4700::1111")
    assert desk.setCustom("45.90.28.0") and row(desk, "custom")["address"] == "45.90.28.0"
    net.plain = {"45.90.28.0": 12.0}
    desk.apply("custom")
    assert card.v4 == ["45.90.28.0"] and row(desk, "custom")["current"]
