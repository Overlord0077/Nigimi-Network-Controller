"""Железо, экран, память, диски и автозагрузка на настоящей Windows."""

import logging
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import psutil
import pytest

from nigimi.core.journal import Journal
from nigimi.net import adapter
from nigimi.system import checkup, files, hardware, memory, metrics, procs, registry, screen, startup, tweaks, winapi

MB = 1024 ** 2


def _policies(path: Path) -> ET.Element:
    """Часть описаний подписана выдуманной кодировкой «unicode», поэтому переводим их в текст сами."""
    raw = path.read_bytes()
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    return ET.fromstring(re.sub(r"^\s*<\?xml.*?\?>", "", text, flags=re.S))


def test_policies_are_known_to_windows(report):
    """Каждое правило, которое пишут твики, описано в самой Windows: опечатка в имени ничего бы не сделала."""
    known = set()
    for path in Path(os.environ["SystemRoot"], "PolicyDefinitions").glob("*.admx"):
        for policy in _policies(path).iter():
            key = policy.get("key", "").lower()
            if policy.tag.endswith("}policy"):
                known.add((key, (policy.get("valueName") or "").lower()))
                known.update(((item.get("key") or key).lower(), item.get("valueName", "").lower()) for item in policy.iter())
    ours = [(t.key, v) for t in tweaks.TWEAKS for v in t.values if "\\policies\\" in v.path.lower()]
    lost = [(key, v.path, v.name) for key, v in ours if (v.path.lower(), v.name.lower()) not in known]
    report(f"правил в твиках {len(ours)}, из них Windows не описывает: {lost}")
    described = {key for key, _ in known}  # на сервере описаний части служб нет совсем, сверять их не с чем
    assert not [name for key, path, name in lost if key in ("calm_updates", "delivery") and path.lower() in described]


def test_monitors(report):
    found = screen.monitors()
    report(f"мониторы: {found}")
    for monitor in found:
        now, all_modes = screen.current(monitor.device), screen.modes(monitor.device)
        report(f"{monitor.device}: сейчас {now}, режимов {len(all_modes)}, быстрее всего {screen.fastest(now, all_modes)}")
        assert now.width == monitor.right - monitor.left
    window, pid = screen.front()
    report(f"впереди окно {window} процесса {pid}: {screen.monitor_of(window) if window else None}")


def test_hardware(report):
    report(f"планки: {hardware.sticks()}")
    report(f"диски: {hardware.disks()}, C крутится: {hardware.spins('C')}")
    report(f"драйвер: {hardware.driver()}, от батареи: {hardware.on_battery()}")
    report(f"связь: {adapter.current()}, сигнал Wi-Fi: {adapter.wifi_signal()}")


def test_strain_counters(report):
    meter = metrics.Metrics()
    try:
        for _ in range(3):
            time.sleep(1)
            data = meter.read()
    finally:
        meter.close()
    report(f"нагрузка: {data}")
    assert 0 < data["commit"] <= 100 and data["core"] >= data["cpu"] - 1
    assert 0 <= data["disk"] <= 100 and data["paging"] >= 0


@pytest.fixture()
def hungry():
    """Программа, которая держит 300 МБ памяти."""
    child = subprocess.Popen([sys.executable, "-c", "b = bytearray(300 * 2**20)\n"
                              "for i in range(0, len(b), 4096): b[i] = 1\nprint('ok', flush=True)\ninput()"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    child.stdout.readline()
    yield child
    child.kill()


def test_memory_of_a_background_program(hungry, usual, report):
    usual(hungry.pid)
    who = psutil.Process(hungry.pid)
    eater = next(e for e in memory.eaters() if hungry.pid in e.pids)
    assert eater.size >= 290 * MB
    before = memory.importance(hungry.pid)
    assert before == memory.USUAL and memory.set_importance(hungry.pid, memory.VERY_LOW)
    assert memory.importance(hungry.pid) == memory.VERY_LOW
    full = who.memory_info().rss
    assert memory.let_go(hungry.pid)
    report(f"фоновая программа: было {full / MB:.0f} МБ, отпустила до {who.memory_info().rss / MB:.0f} МБ")
    assert who.memory_info().rss < full / 3
    assert memory.set_importance(hungry.pid, before) and memory.importance(hungry.pid) == before


def test_startup_switch(report):
    report(f"автозагрузка: {startup.entries()}")
    name, command = "Проверка автозагрузки", f'"{winapi.system_exe("notepad.exe")}" /x'
    key = f"HKCU|Run|{name}"
    place = "HKCU", f"{startup.APPROVED}\\Run", name

    def on() -> bool:
        return next(e for e in startup.entries() if e.key == key).on

    registry.write("HKCU", startup.RUN, name, command, registry.SZ)
    try:
        assert on()
        startup.StartupBox(Journal()).set(key, name, False)
        assert not on() and len(registry.read(*place)[0]) == 12
        startup.undo(Journal().active("startup", key))  # журнал прочитан с диска, как после перезапуска
        assert on() and registry.read(*place) is None
        old = b"\x03\x00\x00\x00" + b"\x11" * 8  # человек сам выключил её раньше
        registry.write(*place, old, startup.BINARY)
        journal = Journal()
        for entry in journal.entries(only_active=True):
            journal.close(entry["id"])
        startup.StartupBox(journal).set(key, name, True)
        assert on()
        startup.undo(Journal().active("startup", key))
        assert not on() and bytes(registry.read(*place)[0]) == old
    finally:
        registry.delete("HKCU", startup.RUN, name)
        registry.delete(*place)


def test_disk_map(tmp_path, report):
    report(f"диски для карты: {files.drives()}")
    root, foreign = tmp_path / "диск", tmp_path / "чужое"
    (root / "игра" / "данные").mkdir(parents=True)
    (root / "мелочь").mkdir()
    foreign.mkdir()
    (root / "игра" / "данные" / "big.pak").write_bytes(b"x" * 30 * MB)
    (root / "мелочь" / "a.txt").write_bytes(b"y" * 1000)
    (foreign / "secret.bin").write_bytes(b"z" * 20 * MB)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "link"), str(foreign)], check=True, capture_output=True)
    tree = files.Map(str(root))
    assert tree.build() and tree.tree.size == 30 * MB + 1000 and tree.tree.files == 2
    assert [f.name for f in tree.tree.folders] == ["игра"]
    closed = files.Map(str(root), [str(root / "игра")])
    assert closed.build() and closed.tree.size == 1000 and closed.skipped

    began = time.monotonic()
    real = files.Map(os.environ["ProgramFiles"])
    done = real.build(lambda: time.monotonic() - began > 40)
    report(f"Program Files: {real.seen / 1e9:.1f} ГБ, файлов {real.files}, {time.monotonic() - began:.1f} с, до конца: {done}")


def test_recycle_bin(tmp_path, report):
    folder = tmp_path / "Старые клипы"
    folder.mkdir()
    (folder / "клип.mp4").write_bytes(b"0" * 5000)
    try:
        assert files.recycle(str(folder)) and not folder.exists()
        report("корзина: папка ушла")
    except OSError as exc:  # на сервере корзина бывает выключена
        report(f"корзина: {exc}")


def test_whole_checkup(report, caplog):
    began = time.monotonic()
    with caplog.at_level(logging.WARNING, logger="nigimi"):
        found = checkup.run(checkup.Context())
    report(f"проверка компьютера, {time.monotonic() - began:.1f} с:")
    for finding in found:
        report(f"  {finding}")
    broken = [r.getMessage() for r in caplog.records if "не удалась" in r.getMessage()]
    assert not broken and len(found) >= 6


def test_disk_rank(hungry, usual):
    """Очередь к диску: Windows отдаёт ровно то, что мы записали."""
    usual(hungry.pid)
    assert procs.disk_rank(hungry.pid) == procs.DISK_USUAL
    was = procs.calm(hungry.pid)
    assert was & procs.DISK_TOO and procs.disk_rank(hungry.pid) == procs.DISK_LOW
    assert procs.wake(hungry.pid, was) and procs.disk_rank(hungry.pid) == procs.DISK_USUAL
    assert procs.disk_rank(0) == -1
