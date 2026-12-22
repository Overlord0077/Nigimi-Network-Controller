"""Глушилка и лимит на настоящей Windows: качаем файл отдельной программой и мерим скорость."""

import ctypes
import os
import shutil
import subprocess
import sys
import threading
import time

import pytest

from nigimi.core import paths
from nigimi.net import divert, etw, peers, route, wfp
from nigimi.net.client import EngineClient
from nigimi.net.ping import Pinger
from nigimi.system import winapi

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
    assert rate * 0.6 < mean < rate * 1.2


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


# --- обновления Windows без интернета -------------------------------------------------------------------------

@pytest.fixture()
def probe(tmp_path):
    """Служба на минуту: у её процесса такой же паспорт, как у служб обновления."""
    name, out = "NigimiProbe", tmp_path / "ответ.txt"
    script = tmp_path / "probe.cmd"

    def ask() -> str:
        """Код ответа сайта, 000: соединиться не вышло."""
        out.unlink(missing_ok=True)
        subprocess.run(["sc.exe", "start", name], capture_output=True)  # это не настоящая служба, поэтому ошибка 1053
        for _ in range(80):
            if out.exists() and (text := out.read_text().strip()):
                return text
            time.sleep(0.25)
        return "нет ответа"

    script.write_text(f'@start "" /b "{winapi.system_exe("curl.exe")}" -s -o NUL --max-time 8 -w "%%{{http_code}}" {SMALL} > "{out}"\r\n',
                      encoding="mbcs")
    subprocess.run(["sc.exe", "create", name, "binPath=", f'{winapi.system_exe("cmd.exe")} /c "{script}"', "start=", "demand"],
                   check=True, capture_output=True)
    subprocess.run(["sc.exe", "sidtype", name, "unrestricted"], check=True, capture_output=True)
    yield name, ask
    subprocess.run(["sc.exe", "delete", name], capture_output=True)


def test_service_without_internet(probe, curls, report):
    name, ask = probe
    assert ask() == "204"
    muter = wfp.Muter()
    try:
        assert muter.add_service(name)
        during = ask()
        report(f"служба под фильтром ответила {during}, остальные программы в сети: {reachable(curls[1])}")
        assert during == "000" and reachable(curls[1])
    finally:
        muter.close()
    assert ask() == "204"


def _bits(folder, seconds=20):
    """Настоящая фоновая передача Windows: состояние и сколько байт пришло."""
    script = (f"$j = Start-BitsTransfer -Source '{BIG}' -Destination '{folder}' -Asynchronous -Priority Foreground;"
              f"$end = (Get-Date).AddSeconds({seconds});"
              "while ((Get-Date) -lt $end -and $j.JobState -in 'Queued','Connecting','Transferring') {"
              " Start-Sleep -Milliseconds 300; $j = Get-BitsTransfer -JobId $j.JobId };"
              "\"$($j.JobState) $($j.BytesTransferred)\"; Remove-BitsTransfer $j")
    done = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True)
    return (done.stdout.strip() or done.stderr.strip()[-300:])


def test_background_transfer_stops(tmp_path, report):
    """BITS вживую. В журнал, без строгих требований: на сервере он капризничает и сам по себе."""
    before = _bits(tmp_path)
    muter = wfp.Muter()
    try:
        for name in ("BITS", "DoSvc", "wuauserv", "UsoSvc", "InstallService", "WaaSMedicSvc"):
            assert muter.add_service(name), name
        during = _bits(tmp_path, 12)
    finally:
        muter.close()
    report(f"фоновая передача: обычно «{before}», во время игры «{during}»")
    if before.startswith("Transferred"):
        assert not during.startswith("Transferred")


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
