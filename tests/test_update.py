"""Обновление одной кнопкой: какую сборку предложить, как скачать с плохой связью и не принять чужой файл."""

import hashlib
import http.server
import json
import ssl
import threading

import pytest
from PySide6.QtCore import QObject, Signal

from nigimi.system import update
from nigimi.ui.bridge import app as page

BODY = bytes(range(256)) * 3000


class Shelf(http.server.BaseHTTPRequestHandler):
    """Сервер, который обрывает связь: отдаёт не больше step байт за раз."""

    step = len(BODY)
    ranges = True
    asked: list = []

    def do_GET(self):
        start = self.headers.get("Range", "")
        self.asked.append(start)
        begin = int(start[6:-1]) if start and self.ranges else 0
        self.send_response(206 if begin else 200)
        self.send_header("Content-Length", str(len(BODY) - begin))
        self.end_headers()
        self.wfile.write(BODY[begin:begin + self.step])

    def log_message(self, *_args):
        pass


@pytest.fixture
def shelf(monkeypatch):
    monkeypatch.setattr(update.time, "sleep", lambda _seconds: None)
    kind = type("Own", (Shelf,), {"asked": []})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), kind)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    kind.release = update.Release("9.9.9", "", f"http://127.0.0.1:{server.server_port}/setup", len(BODY),
                                  hashlib.sha256(BODY).hexdigest())
    yield kind
    server.shutdown()
    server.server_close()


def test_download_is_whole_and_shows_progress(shelf):
    told = []
    setup = update.fetch(shelf.release, told.append)
    assert setup.name == "Nigimi_Setup.exe" and setup.read_bytes() == BODY
    assert told[-1] == 100 and told == sorted(set(told))
    update.tidy()
    assert not setup.exists()


def test_broken_line_goes_on_from_the_same_place(shelf):
    shelf.step = 200_000
    assert update.fetch(shelf.release, lambda _part: None).read_bytes() == BODY
    assert shelf.asked == ["", "bytes=200000-", "bytes=400000-", "bytes=600000-"]


def test_server_without_ranges_starts_over(shelf):
    shelf.ranges, shelf.step = False, 200_000
    with pytest.raises(ConnectionError):  # каждый раз сначала, до конца так не дойти
        update.fetch(shelf.release, lambda _part: None)
    shelf.step = len(BODY)
    assert update.fetch(shelf.release, lambda _part: None).read_bytes() == BODY


def test_foreign_file_is_thrown_away(shelf):
    for wrong in (dict(digest="0" * 64), dict(size=len(BODY) - 1)):
        fake = update.Release(**{**vars(shelf.release), **wrong})
        with pytest.raises(ValueError):
            update.fetch(fake, lambda _part: None)
        assert not (update.folder() / update.SETUP).exists()


class Side(QObject):
    """Соседние части программы, которым окно только рассказывает о себе."""

    changed = Signal()
    ruleCount = muteCount = 0
    active, gameName = False, ""

    def __init__(self, current=None):
        super().__init__()
        self.current = current


class Jobs:
    def ui(self, func):
        func()


@pytest.mark.parametrize("game", [None, (4242, "D:\\Games\\GTA5.exe", "GTA V")])
def test_button_never_waits_for_the_game(monkeypatch, shelf, game):
    """Меняются файлы самой Нигими, а не игры, поэтому ждать её конца незачем. Но и окон поверх неё быть не должно."""
    installed = []
    monkeypatch.setattr(update, "install", lambda setup, quiet: installed.append((setup.read_bytes(), quiet)) or 5)
    window = page.App(Jobs(), Side(game), Side(), None)
    said, steps = [], []
    window.toast.connect(lambda kind, _text: said.append(kind))
    window.changed.connect(lambda: steps.append(window.updateText))
    window._get(shelf.release)
    assert installed == [(BODY, game is not None)]
    assert any("100" in step for step in steps)
    assert said == ["bad"] and not window.updating  # установщик вернул ошибку, кнопку можно нажать снова


@pytest.mark.parametrize("quiet, key", [(False, "/SILENT"), (True, "/VERYSILENT")])
def test_installer_is_silent_over_the_game(monkeypatch, tmp_path, quiet, key):
    ran = []

    class Setup:
        def __init__(self, line, **_more):
            ran.extend(line)

        def wait(self):
            return 0

    monkeypatch.setattr(update.subprocess, "Popen", Setup)
    monkeypatch.setattr(update.autostart, "enabled", lambda: True)
    assert update.install(tmp_path / update.SETUP, quiet) == 0
    assert ran[1] == key and "/RELAUNCH=1" in ran


def item(tag, prerelease=True, **more):
    asset = {"name": "Nigimi_Setup.exe", "size": 5, "digest": "sha256:" + "a" * 64,
             "browser_download_url": f"https://github.com/x/{tag}/Nigimi_Setup.exe"}
    return {"tag_name": tag, "prerelease": prerelease, "html_url": f"https://github.com/x/{tag}", "assets": [asset]} | more


@pytest.mark.parametrize("current, wanted", [
    ("1.1-beta.3", "1.2"), ("1.0", "1.2"), ("1.0.1", "1.2"), ("1.2", ""), ("1.2-beta.9", "1.2"), ("1.3-beta.1", "")])
def test_newest_is_chosen(monkeypatch, tmp_path, current, wanted):
    """2.0 и 3.3.0-beta.2 вышли до 1.0: число у них больше, но это старые сборки."""
    items = [item("v1.2-beta.10"), item("v1.2", False), item("v1.2-beta.2"), item("v4.0", False, draft=True),
             item("v3.3.0-beta.2"), item("v3.0.0-beta.1"), item("2.0", False), item("заметки")]
    file = tmp_path / "releases.json"
    file.write_text(json.dumps(items), encoding="utf-8")
    monkeypatch.setattr(update, "RELEASES", file.as_uri())
    found = update.newest(current)
    assert found.version == wanted and found.ready == bool(wanted)


ENTRY = """<entry><id>tag:github.com,2008:Repository/{home}/{tag}</id><title>Nigimi</title>
<link rel="alternate" type="text/html" href="{site}/releases/tag/{tag}"/><content type="html">&lt;h2&gt;Новое&lt;/h2&gt;
&lt;p&gt;SHA-256: &lt;code class="notranslate"&gt;{digest}&lt;/code&gt;&lt;/p&gt;</content></entry>"""


class Site(http.server.BaseHTTPRequestHandler):
    """GitHub, который устал от вопросов с нашего адреса: список сборок не даёт, а лента и файлы на месте."""

    home = update.REPO_ID
    seen: list = []

    def answer(self, code, body=b"", headers=None):
        self.seen.append((self.command, self.path, code))
        self.send_response(code)
        for name, value in ({"Content-Length": str(len(body))} | (headers or {})).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api":
            return self.answer(403)
        site = f"http://127.0.0.1:{self.server.server_port}"
        entries = "".join(ENTRY.format(home=self.home, tag=tag, site=site, digest=mark * 64)
                          for tag, mark in (("v1.2-beta.1", "a"), ("v1.1", "b"), ("v3.3.0-beta.2", "c"), ("2.0", "d")))
        self.answer(200, f'<feed xmlns="http://www.w3.org/2005/Atom">{entries}</feed>'.encode())

    def do_HEAD(self):
        if self.path == "/file":
            return self.answer(200, headers={"Content-Length": "12345"})
        self.answer(302, headers={"Location": "/file"})

    def log_message(self, *_args):
        pass


@pytest.fixture
def site(monkeypatch):
    kind = type("Own", (Site,), {"seen": []})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), kind)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(update, "RELEASES", f"http://127.0.0.1:{server.server_port}/api")
    monkeypatch.setattr(update, "FEED", f"http://127.0.0.1:{server.server_port}/feed")
    yield kind
    server.shutdown()
    server.server_close()


def test_feed_helps_when_the_list_is_refused(site):
    found = update.newest("1.1-beta.3")
    assert (found.version, found.size, found.digest, found.test) == ("1.2-beta.1", 12345, "a" * 64, True)
    assert found.page.endswith("/releases/tag/v1.2-beta.1")
    assert found.url.endswith("/releases/download/v1.2-beta.1/Nigimi_Setup.exe")
    assert [step[0] for step in site.seen] == ["GET", "GET", "HEAD", "HEAD"]
    assert update.newest("1.0").version == "1.1" and update.newest("1.1").version == ""


def test_foreign_repo_under_our_name_is_ignored(site):
    site.home = 1
    assert update.newest("1.0-beta.1") == update.Release()


def test_sites_are_still_checked():
    known = update.trust()
    assert known.check_hostname and known.verify_mode == ssl.CERT_REQUIRED
    assert len(known.get_ca_certs()) > 100


def test_stable_users_are_not_offered_test_versions(monkeypatch, tmp_path):
    file = tmp_path / "releases.json"
    file.write_text(json.dumps([item("v1.3-beta.1")]), encoding="utf-8")
    monkeypatch.setattr(update, "RELEASES", file.as_uri())
    assert update.newest("1.2").version == "" and update.newest("1.2-beta.1").version == "1.3-beta.1"


def test_digest_comes_from_notes_when_github_has_none():
    asset = {"name": "Nigimi_Setup.exe", "size": 5, "browser_download_url": "https://github.com/x"}
    noted = update.read(item("v3.2.0", assets=[asset], body=f"Что нового\n\nSHA-256: `{'b' * 64}`\n"))
    assert noted.digest == "b" * 64 and noted.ready
    assert not update.read(item("v3.2.0", assets=[asset])).ready and not update.read(item("v3.2.0", assets=[])).ready
