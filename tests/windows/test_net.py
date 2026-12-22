"""Глушилка и лимит на настоящей Windows: качаем файл отдельной программой и мерим скорость."""

import ctypes
import os
import shutil
import subprocess
import threading
import time

import pytest

from nigimi.core import paths
from nigimi.net import divert, etw, wfp
from nigimi.net.client import EngineClient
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
    report(f"загрузка: без лимита {base / KB:.0f} КБ/с, лимит {rate / KB:.0f} КБ/с, вышло {got / KB:.0f} КБ/с, "
           f"соседняя программа {other / KB:.0f} КБ/с")
    assert base > rate * 2, "канал слишком медленный, проверка ничего не покажет"
    assert rate * 0.6 < got < rate * 1.15
    assert other > rate * 2
    client.apply([])
    assert fetch(limited, down, 5)[0] > rate * 2


def test_limit_applies_to_running_download(client, curls, report, down):
    limited, _ = curls
    rate = 500 * KB
    client.watch(True)
    thread = threading.Thread(target=fetch, args=(limited, down, 22))
    thread.start()
    time.sleep(5)
    client.apply([{"path": limited, "down": rate}])
    time.sleep(6)
    client.events.clear()
    time.sleep(6)
    speeds = [app["down"] for event in client.events if event.get("ev") == "rates"
              for app in event["apps"] if app["path"].lower() == limited.lower()]
    thread.join()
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
    raw = {}
    trace = etw.NetTrace()
    original = trace._on_event

    def spy(record):
        head = ctypes.string_at(record, 112)
        number = head[40] | head[41] << 8
        raw[number] = raw.get(number, 0) + 1
        if number in (10, 11) and "body" not in raw:
            raw["body"] = ctypes.string_at(int.from_bytes(head[96:104], "little"), 28).hex(), os.getpid()
        original(record)

    trace._on_event = spy
    trace.start()
    fetch(limited, BIG, 30)
    time.sleep(2.5)
    report(f"сырые события: {raw}, поток жив: {trace.running}, накоплено: {trace.take()}")
    trace.stop()
    from nigimi.net.limiter import PidPaths
    second = etw.NetTrace(PidPaths().full)
    second.start()
    for _ in range(4):
        fetch(limited, BIG, 30)
        time.sleep(1)
        report(f"второй счётчик: событий {second.seen}, накоплено {second.take()}")
    second.stop()
    client.watch(True)
    time.sleep(1.5)
    got = fetch(limited, BIG, 30)[0]
    time.sleep(2)
    seen = sum(app["down"] for event in client.events if event.get("ev") == "rates"
               for app in event["apps"] if app["path"].lower() == limited.lower())
    rates = [event for event in client.events if event.get("ev") == "rates"]
    for event in rates:
        busy = [app for app in event["apps"] if app["down"] or app["up"] or "limited" in app["name"]]
        report(f"в сообщении: {busy}, событий {event['events']}")
    journal = paths.user_dir() / "logs" / "engine.log"
    report("журнал: " + (journal.read_text(encoding="utf-8") if journal.exists() else "пусто"))
    done = subprocess.run([curls[1], "-s", "-L", "-o", "NUL", "-w", "%{size_download}", BIG], capture_output=True, text=True)
    size = float(done.stdout)
    report(f"счётчик скорости: файл {size / 1e6:.1f} МБ, насчитано {seen / 1e6:.1f} МБ, скорость {got / 1e6:.1f} МБ/с")
    assert size * 0.9 < seen < size * 1.25
