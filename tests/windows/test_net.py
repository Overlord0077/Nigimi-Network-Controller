"""Глушилка и лимит на настоящей Windows: качаем файл отдельной программой и мерим скорость."""

import ctypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil
import pytest

from nigimi.core import paths
from nigimi.net import divert, etw, peers, route, wfp
from nigimi.net.client import EngineClient
from nigimi.net.ping import Pinger
from nigimi.system import services, winapi

BIG = "https://github.com/astral-sh/ruff/releases/download/0.6.9/ruff-x86_64-pc-windows-msvc.zip"
SOURCES = (
    "https://builds.dotnet.microsoft.com/dotnet/Sdk/9.0.100/dotnet-sdk-9.0.100-win-x64.zip",
    "https://proof.ovh.net/files/1Gb.dat",
    "https://releases.ubuntu.com/24.04/ubuntu-24.04.3-live-server-amd64.iso",
    "https://speed.cloudflare.com/__down?bytes=90000000",
)
UP = "https://speed.cloudflare.com/__up"
SMALL = "https://www.gstatic.com/generate_204"
KB = 1024


@pytest.fixture(scope="module")
def curls(tmp_path_factory):
    """Две копии curl под разными именами: одну ограничиваем, вторая остаётся свободной."""
    folder = tmp_path_factory.mktemp("Мои программы")  # путь с кириллицей и пробелом
    out = []
    for name in ("limited.exe", "free.exe"):
        target = folder / name
        shutil.copy(winapi.system_exe("curl.exe"), target)
        out.append(str(target))
    return out


@pytest.fixture(scope="module")
def down(curls, report):
    """Быстрый источник большого файла: первый, который отдаёт больше 6 МБ/с."""
    for url in SOURCES:
        speed, _, code = fetch(curls[1], url, 4, "-f")
        report(f"источник {url.split('/')[2]}: {speed / 1e6:.1f} МБ/с, код {code}")
        if speed > 6e6:
            return url
    pytest.fail("нет быстрого источника для проверки")


@pytest.fixture()
def client():
    events = []
    engine = EngineClient(events.append)
    engine.events = events
    yield engine
    engine.close()
    journal = paths.user_dir() / "logs" / "engine.log"
    text = journal.read_text(encoding="utf-8") if journal.exists() else ""
    assert " ERROR " not in text and " CRITICAL " not in text, text


def fetch(exe, url, seconds, *extra):
    """Средняя скорость загрузки, байт в секунду, и код выхода curl."""
    done = subprocess.run(
        [exe, "-s", "-L", "-o", "NUL", "--max-time", str(seconds), "-w", "%{size_download} %{size_upload} %{time_total}",
         *extra, url], capture_output=True, text=True)
    down, up, spent = (float(x) for x in done.stdout.split())
    return down / max(spent, 0.001), up / max(spent, 0.001), done.returncode


def reachable(exe):
    return fetch(exe, SMALL, 6)[2] == 0


def test_struct_sizes():
    assert ctypes.sizeof(winapi.GUID) == 16
    assert ctypes.sizeof(wfp.SESSION) == 72
    assert ctypes.sizeof(wfp.SUBLAYER) == 72
    assert ctypes.sizeof(wfp.FILTER) == 200
    assert ctypes.sizeof(divert.ADDRESS) == 80
    assert ctypes.sizeof(etw.WNODE) == 48
    assert etw.PROPERTIES.LoggerName.offset == 120
    assert ctypes.sizeof(etw.LOGFILE) == 448


def test_program_id_with_cyrillic(curls, report):
    muter = wfp.Muter()
    ours, theirs = wfp.native_id(curls[0]), muter.windows_id(curls[0])
    report(f"имя для фильтра: своё {ours.decode('utf-16-le')!r}")
    report(f"имя для фильтра: Windows {theirs.decode('utf-16-le')!r}")
    plain = winapi.system_exe("curl.exe")
    assert wfp.native_id(plain) == muter.windows_id(plain)


def test_helper_answers(client):
    data = client.hello()
    assert data["admin"] is True
    assert data["pid"] != os.getpid()


def test_mute_and_release(client, curls):
    limited, free = curls
    assert reachable(limited)
    result = client.apply([{"path": limited, "mute": True}])
    assert result["errors"] == {}
    assert result["driver"] is False  # глушилке драйвер не нужен
    assert not reachable(limited)
    assert reachable(free)
    client.apply([])
    assert reachable(limited)


def test_mute_cuts_running_download(client, curls, down):
    limited, _ = curls
    box = {}
    thread = threading.Thread(target=lambda: box.update(r=fetch(limited, down, 20, "--limit-rate", "1M")))
    thread.start()
    time.sleep(3)
    started = time.monotonic()
    client.apply([{"path": limited, "mute": True}])
    thread.join(20)
    assert time.monotonic() - started < 8, "загрузка продолжилась после глушилки"
    assert box["r"][2] != 0


def test_mute_vanishes_when_helper_dies(client, curls):
    limited, _ = curls
    client.apply([{"path": limited, "mute": True}])
    assert not reachable(limited)
    subprocess.run(["taskkill", "/F", "/PID", str(client.pid)], check=True, capture_output=True)
    time.sleep(1)
    assert reachable(limited)
    assert {"ev": "lost"} in client.events
    client.restore()
    assert not reachable(limited)


@pytest.mark.parametrize("rate", [300 * KB, 2048 * KB])
def test_download_limit(client, curls, report, down, rate):
    limited, free = curls
    base = fetch(limited, down, 6)[0]
    result = client.apply([{"path": limited, "down": rate}])
    assert result["errors"] == {} and result["driver"] is True
    got = fetch(limited, down, 14)[0]
    other = fetch(free, down, 5)[0]
    early = max(0.0, got - rate) * 14 / base * 1000  # сколько миллисекунд полной скорости укладывается в лишнее
    report(f"загрузка: без лимита {base / KB:.0f} КБ/с, лимит {rate / KB:.0f} КБ/с, вышло {got / KB:.0f} КБ/с, "
           f"соседняя программа {other / KB:.0f} КБ/с, лишнего на {early:.0f} мс полной скорости")
    assert base > rate * 2, "канал слишком медленный, проверка ничего не покажет"
    # первые миллисекунды, пока лимит не увидел соединение, на гигабитном канале уже мегабайты
    assert rate * 0.6 < got < rate * 1.15 + base * 0.012 / 14
    assert other > rate * 2
    client.apply([])
    assert fetch(limited, down, 5)[0] > rate * 2


def test_limit_applies_to_running_download(client, curls, report, down):
    limited, _ = curls
    rate = 500 * KB
    client.watch(True)
    thread = threading.Thread(target=fetch, args=(limited, down, 20, "--limit-rate", "8M"))
    thread.start()
    time.sleep(5)
    client.apply([{"path": limited, "down": rate}])
    time.sleep(6)
    client.events.clear()
    time.sleep(6)
    speeds = [app["down"] for event in client.events if event.get("ev") == "rates"
              for app in event["apps"] if app["path"].lower() == limited.lower()]
    thread.join()
    rates = [event for event in client.events if event.get("ev") == "rates"]
    report(f"сообщений {len(rates)}, событий {[r['events'] for r in rates]}, скорости {speeds}")
    mean = sum(speeds) / len(speeds)
    report(f"лимит на ходу: {rate / KB:.0f} КБ/с, счётчик Windows показал {mean / KB:.0f} КБ/с")
    assert rate * 0.85 < mean < rate * 1.15
    assert min(speeds) > rate * 0.2, "загрузка замирала"


def test_upload_limit(client, curls, report, tmp_path):
    limited, _ = curls
    rate = 400 * KB
    blob = tmp_path / "blob.bin"
    blob.write_bytes(os.urandom(1 << 20) * 60)
    args = ("-X", "POST", "-H", "Content-Type: application/octet-stream", "--data-binary", f"@{blob}")
    base = fetch(limited, UP, 6, *args)[1]
    client.apply([{"path": limited, "up": rate}])
    got = fetch(limited, UP, 14, *args)[1]
    report(f"отдача: без лимита {base / KB:.0f} КБ/с, лимит {rate / KB:.0f} КБ/с, вышло {got / KB:.0f} КБ/с")
    assert base > rate * 2
    assert rate * 0.5 < got < rate * 1.35


def test_many_connections_share_one_limit(client, curls, report, down):
    limited, _ = curls
    rate = 1024 * KB
    client.apply([{"path": limited, "down": rate}])
    results = []
    threads = [threading.Thread(target=lambda: results.append(fetch(limited, down, 14)[0])) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    report(f"6 загрузок сразу: лимит {rate / KB:.0f} КБ/с, вместе вышло {sum(results) / KB:.0f} КБ/с")
    assert rate * 0.5 < sum(results) < rate * 1.2


def test_driver_leaves_with_limit(client, curls):
    client.apply([{"path": curls[0], "down": 100 * KB}])
    assert divert.driver_running()
    client.apply([])
    time.sleep(1)
    assert not divert.driver_running()


def test_speed_counter(client, curls, report):
    limited, _ = curls
    client.watch(True)
    time.sleep(1.2)
    done = subprocess.run([limited, "-s", "-L", "-o", "NUL", "--limit-rate", "3M", "-w", "%{size_download}", BIG],
                          capture_output=True, text=True)
    size = float(done.stdout)
    time.sleep(2)
    speeds = [app["down"] for event in client.events if event.get("ev") == "rates"
              for app in event["apps"] if app["path"].lower() == limited.lower()]
    report(f"счётчик скорости: файл {size / 1e6:.1f} МБ, насчитано {sum(speeds) / 1e6:.1f} МБ, по секундам {speeds}")
    assert size * 0.85 < sum(speeds) < size * 1.15


# --- обновления Windows ждут конца игры -------------------------------------------------------------------------

class Feed:
    """Неторопливый сайт на этом же компьютере: видит, сколько байт у него забрали и кто."""

    SIZE, RATE = 400 * KB * KB, 8 * KB * KB

    def __init__(self) -> None:
        feed, self.taken, self.guests = self, 0, set()

        class Page(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args) -> None:
                pass

            def _head(self, first: int, last: int) -> None:
                part = bool(self.headers.get("Range"))
                self.send_response(206 if part else 200)
                for name, value in (("Content-Length", last - first + 1), ("Accept-Ranges", "bytes"), ("ETag", '"1"'),
                                    ("Last-Modified", "Tue, 01 Dec 2026 00:00:00 GMT"), ("Content-Type", "application/zip")):
                    self.send_header(name, str(value))
                if part:
                    self.send_header("Content-Range", f"bytes {first}-{last}/{feed.SIZE}")
                self.end_headers()

            def do_HEAD(self) -> None:
                self._head(0, feed.SIZE - 1)

            def do_GET(self) -> None:
                feed.guests.update(c.pid for c in psutil.net_connections("tcp") if c.laddr and c.laddr.port == self.client_address[1])
                found = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
                first, last = (int(found[1]), int(found[2] or feed.SIZE - 1)) if found else (0, feed.SIZE - 1)
                self._head(first, last)
                try:
                    for _ in range((last - first + 1) // 65536 + 1):
                        self.wfile.write(b"z" * min(65536, last - first + 1))
                        feed.taken += 65536
                        time.sleep(65536 / feed.RATE)
                except OSError:
                    pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 80), Page)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def take(self, job) -> tuple[float, str]:
        """Сколько мегабайт ушло за время работы и что ответила сама работа."""
        self.taken = 0
        answer = job(f"http://127.0.0.1/{time.monotonic_ns()}.zip")  # новое имя: оптимизация доставки помнит старые файлы
        return round(self.taken / KB / KB, 1), " ".join(answer.split())[:120]

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture(scope="module")
def feed():
    """Обновления Windows качает с 80-го порта. На сервере GitHub он занят сайтом-заглушкой."""
    subprocess.run(["net", "stop", "W3SVC", "/y"], capture_output=True)
    site = Feed()
    yield site
    site.close()
    subprocess.run(["net", "start", "W3SVC"], capture_output=True)


@pytest.fixture()
def fence():
    """Те же правила, что ставит игровой режим."""
    muter = wfp.Muter()
    yield muter
    muter.close()


@pytest.fixture()
def probe():
    """Служба на минуту: curl, у которого такой же паспорт, как у служб Windows."""
    name = "NigimiProbe"
    subprocess.run(["sc.exe", "create", name, "start=", "demand",
                    "binPath=", f"{winapi.system_exe('curl.exe')} -s -o NUL --max-time 3 http://127.0.0.1/probe.zip"],
                   check=True, capture_output=True)
    subprocess.run(["sc.exe", "sidtype", name, "unrestricted"], check=True, capture_output=True)
    yield name
    subprocess.run(["sc.exe", "delete", name], capture_output=True)


def test_service_without_internet(feed, probe, fence, curls, report):
    def start(_url: str) -> str:
        """Настоящей службой curl не станет, и Windows ответит ошибкой 1053. Но скачать он успеет."""
        return subprocess.run(["sc.exe", "start", probe], capture_output=True, text=True).stdout

    before = feed.take(start)
    assert fence.add_service(probe)
    during, others = feed.take(start), reachable(curls[1])
    fence.close()
    after = feed.take(start)
    report(f"служба со своим именем: обычно {before[0]} МБ, под фильтром {during[0]}, потом {after[0]}, остальные в сети: {others}")
    assert during[0] == 0 and others
    assert before[0] > 5 and after[0] > 5


def _powershell(script: str, seconds: float = 60) -> str:
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                              capture_output=True, text=True, timeout=seconds)
    except subprocess.TimeoutExpired:
        return "не дождалась"
    return done.stdout.strip() or "ошибка: " + " ".join(done.stderr.split())[:300]


def _as_system(script: str, seconds: float = 60) -> str:
    """То же самое, но просит не человек, а сама Windows."""
    # временную папку pytest видит только тот, кто её создал
    text, out = (Path(os.environ["SystemRoot"], "Temp", f"nigimi_probe.{kind}") for kind in ("ps1", "txt"))
    text.write_text(f"$r = & {{ {script} }} 2>&1 | Out-String\n[IO.File]::WriteAllText('{out}', \"$r .\")", encoding="utf-8-sig")
    out.unlink(missing_ok=True)
    run = f'powershell -NoProfile -ExecutionPolicy Bypass -File "{text}"'
    subprocess.run(["schtasks", "/create", "/f", "/tn", "NigimiProbe", "/ru", "SYSTEM", "/sc", "once", "/st", "00:00", "/tr", run],
                   check=True, capture_output=True)
    try:
        subprocess.run(["schtasks", "/run", "/tn", "NigimiProbe"], check=True, capture_output=True)
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            if out.exists() and (answer := out.read_text(encoding="utf-8")):
                return answer
            time.sleep(0.25)
        return "не дождалась"
    finally:
        subprocess.run(["schtasks", "/delete", "/f", "/tn", "NigimiProbe"], capture_output=True)
        text.unlink(missing_ok=True)
        out.unlink(missing_ok=True)


DELIVERY = r"""
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices; using System.Threading;
[StructLayout(LayoutKind.Sequential)] public struct Status { public ulong Total; public ulong Got; public int State; public int Error; public int More; }
[ComImport, Guid("FBBD7FC0-C147-4727-A38D-827EF071EE77"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IDownload {
  void Start(IntPtr ranges); void Pause(); void Abort(); void Finish(); void GetStatus(out Status status);
  void GetProperty(int id, out object value); void SetProperty(int id, ref object value);
}
[ComImport, Guid("400E2D4A-1431-4C1A-A748-39CA472CFDB1"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IManager { void Create(out IDownload download); void List(IntPtr category, out IntPtr list); }
public static class Delivery {
  [DllImport("ole32.dll")] static extern int CoSetProxyBlanket(IDownload proxy,
    uint authn, uint authz, IntPtr name, uint level, uint act, IntPtr who, uint flags);
  public static string Get(string url, string path, int seconds) {
    IManager manager = (IManager)Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("5b99fa76-721c-423c-adac-56d03c8a8007")));
    IDownload d; manager.Create(out d);
    CoSetProxyBlanket(d, 0xFFFFFFFF, 0, new IntPtr(-1), 0, 3, IntPtr.Zero, 0x20);
    object v = url; d.SetProperty(1, ref v); v = path; d.SetProperty(4, ref v); v = true; d.SetProperty(11, ref v);
    d.Start(IntPtr.Zero);
    Status s; DateTime end = DateTime.Now.AddSeconds(seconds);
    do { Thread.Sleep(300); d.GetStatus(out s); } while (DateTime.Now < end && s.State != 2 && s.State != 5);
    try { d.Abort(); } catch (Exception) { }
    return s.State + " 0x" + s.Error.ToString("x");
  }
}
'@
[Delivery]::Get("@URL", "@PATH", 6)
"""


def _delivery(url: str) -> str:
    """Загрузка через оптимизацию доставки, как у магазина и центра обновления."""
    return DELIVERY.replace("@URL", url).replace("@PATH", rf"C:\Users\Public\{url[-12:]}")


def _bits(url: str) -> str:
    """Фоновая передача, как у программ обновления браузеров."""
    return (f"$j = Start-BitsTransfer -Source '{url}' -Destination 'C:\\Users\\Public\\{url[-12:]}' -Asynchronous -Priority Foreground;"
            "Start-Sleep 6; $j.JobState; Get-BitsTransfer | Remove-BitsTransfer")


ROADS = {"оптимизация доставки": _delivery, "фоновая передача": _bits}


@pytest.mark.parametrize("road", ROADS)
@pytest.mark.parametrize("ask", [_powershell, _as_system], ids=["человек", "система"])
def test_windows_downloads_nothing_during_a_game(feed, fence, report, road, ask):
    before = feed.take(lambda url: ask(ROADS[road](url)))
    assert fence.add_downloads()
    during = feed.take(lambda url: ask(ROADS[road](url)))
    fence.close()
    after = feed.take(lambda url: ask(ROADS[road](url)))
    names = {winapi.process_path(pid) for pid in feed.guests}
    report(f"{road}, просит {'система' if ask is _as_system else 'человек'}: обычно {before}, во время игры {during}, потом {after}, качал {names}")
    assert during[0] == 0
    assert before[0] > 5 and after[0] > 5


def test_mute_works_during_a_game(client, curls, fence):
    """Игровой режим держит загрузки Windows, а глушилка живёт в помощнике. Раньше второй не мог поставить правило."""
    assert fence.add_downloads()
    result = client.apply([{"path": curls[0], "mute": True, "down": 0, "up": 0}])
    assert result["muted"] and not result["errors"]
    assert not reachable(curls[0]) and reachable(curls[1])
    client.apply([])
    assert reachable(curls[0])


def test_filter_errors_have_words(report):
    """Коды фильтра не влезают в обычное целое. Раньше вместо самой ошибки вылетала другая, непонятная."""
    text = str(winapi.WinError("Правило не добавилось", 0x8032000C))
    report(f"ошибка фильтра: {text}")
    assert "0x8032000c" in text and len(text) > 50


def test_woken_service_stops_at_once(feed, report):
    """Порт у загрузки может быть любой, поэтому службы ещё и останавливаются. Сколько они успеют скачать."""
    got = {}
    for road, name in (("фоновая передача", "BITS"), ("оптимизация доставки", "DoSvc")):
        usual = feed.take(lambda url: _powershell(ROADS[road](url)))
        keeper = services.Keeper((name,))
        try:
            got[road] = usual, feed.take(lambda url: _powershell(ROADS[road](url), 20)), keeper.woken
        finally:
            keeper.close()
    report(f"только остановка служб, без фильтра: {got}")
    assert all(during[0] < usual[0] / 3 for usual, during, _ in got.values())


def test_windows_update_waits(fence, report):
    """Настоящий центр обновления Windows: во время игры поиск не доходит до конца, после неё работает."""
    ask = ("$s = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher(); $t = Get-Date;"
           "try { $r = $s.Search('IsInstalled=0'); \"found $($r.Updates.Count)\" } catch {"
           " $e = $_.Exception; while ($e.InnerException) { $e = $e.InnerException }; '0x{0:x}' -f $e.HResult };"
           "\"in $([int]((Get-Date) - $t).TotalSeconds) s\"")
    fence.add_downloads()
    keeper = services.Keeper(("wuauserv",))
    try:
        during = " ".join(_powershell(ask, 30).split())
    finally:
        keeper.close()
        fence.close()
    after = " ".join(_powershell(ask, 100).split())
    report(f"поиск обновлений: во время игры «{during}», потом «{after}»")
    assert "found" not in during and "found" in after


# --- с кем говорит игра ------------------------------------------------------------------------------------------

def test_peek_finds_the_game_server(report):
    """Понарошку игра: много UDP на один адрес, чуть-чуть на другой."""
    talk = ("import socket, time\ns = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(0.05)\n"
            "ask = bytes.fromhex('123401000001000000000000') + b'\\x07example\\x03com\\x00\\x00\\x01\\x00\\x01'\n"
            "for i in range(400):\n"
            "    s.sendto(ask, ('1.1.1.1' if i % 8 else '8.8.8.8', 53))\n"
            "    try: s.recv(512)\n"
            "    except OSError: pass\n"
            "    time.sleep(0.02)\n")
    child = subprocess.Popen([sys.executable, "-c", talk])
    try:
        time.sleep(1)
        look = peers.peek(3.0)
    finally:
        child.kill()
    report(f"игра говорит с {look.talks.get(child.pid)}, скорость {look.speed.get(child.pid)}")
    assert look.server(child.pid) == "1.1.1.1"
    assert min(look.speed[child.pid]) > 100


def test_way_to_the_server(report):
    """На серверах GitHub пинг наружу закрыт, поэтому тут важно только не упасть и не соврать."""
    hops = route.path("1.1.1.1")
    route.measure("1.1.1.1", hops, rounds=4, gap=0.05)
    verdict = route.judge(hops)
    report(f"дорога: узлов {len(hops)}, {[(h.number, h.address, h.ping) for h in hops]}, вывод {verdict}")
    assert hops or verdict.where == route.SILENT
    pinger = Pinger()
    code, who, took = pinger.send("127.0.0.1")
    pinger.close()
    assert who == "127.0.0.1" and took >= 0
