"""Настройки Windows по-настоящему: включить, проверить, вернуть."""

import ctypes
import os
import subprocess
import sys
import time

import pytest

from nigimi.core import i18n
from nigimi.core.config import Config
from nigimi.core.journal import Journal
from nigimi.system import (autostart, cleanup, fps, games, memory, metrics, power, procs, registry, services, tools,
                           tweaks, winapi)
from nigimi.system.gamemode import GameMode


def test_tweaks_apply_and_roll_back(report):
    journal = Journal()
    box = tweaks.TweakBox(journal)
    shown = tweaks.fitting()
    report(f"сборка Windows {tweaks.build()}, подходящих твиков {len(shown)}: {[t.key for t in shown]}")
    for tweak in tweaks.TWEAKS:
        if tweak.key == "nvidia" or tweak.group == tweaks.REPAIR:
            continue
        before, state = tweak.snapshot(), tweak.state()
        assert box.set(tweak.key, True) == "on", tweak.key
        assert tweak.state() == "on", tweak.key
        entry = journal.active("tweak", tweak.key)
        assert entry["before"] == [list(v) if v else None for v in before] or entry["before"] == before
        box.undo(journal.active("tweak", tweak.key))
        assert tweak.snapshot() == before, tweak.key
        assert tweak.state() == state, tweak.key
        box.set(tweak.key, True)
        assert box.set(tweak.key, False) != "on", tweak.key
        for value, old in zip(tweak.values, before):
            registry.restore(value.hive, value.path, value.name, old)
        assert tweak.snapshot() == before, tweak.key
    assert journal.entries(only_active=True) == []


def test_what_foreign_packs_broke_is_repaired_and_can_be_returned(report):
    journal = Journal()
    box = tweaks.TweakBox(journal)
    for tweak in (one for one in tweaks.TWEAKS if one.group == tweaks.REPAIR):
        before = tweak.snapshot()
        try:
            if tweak.key == "fix_timer":
                tweak._edit("/set", "{current}", "useplatformclock", "yes")
                tweak._edit("/set", "{current}", "disabledynamictick", "yes")
            for value in tweak.values:
                if tweak.key != "fix_services" or value.read() is not None:  # службы, которых здесь нет, не выдумываем
                    registry.write(value.hive, value.path, value.name, value.off, value.kind)
            broken = tweak.snapshot()
            assert tweak.state() == "off", tweak.key
            report(f"сломано {tweak.key}: {tweak.details() or broken}")
            assert box.set(tweak.key, True) == "on" and tweak.details() == ""
            assert all(value.read() in (value.on, None) for value in tweak.values), tweak.key
            assert box.set(tweak.key, False) == "off" and tweak.snapshot() == broken, tweak.key
        finally:
            tweak.restore(before)
        assert tweak.snapshot() == before, tweak.key
    assert journal.entries(only_active=True) == []


def test_filter_keys_really_change():
    """Правый Shift, который долго держат: Windows отдаёт то же, что лежит в реестре."""
    def flags():
        data = tweaks._SLOW(24)
        tweaks._spi(0x32, 24, ctypes.byref(data))
        return data.flags, data.wait

    tweak, was = tweaks.BY_KEY["sticky"], flags()
    before = tweak.snapshot()
    tweak.enable()
    assert flags() == (122, was[1])
    tweak.restore(before[:2])  # запись прошлой версии Нигими, где про эту настройку ещё не знали
    assert flags() == (126, was[1])


def test_windowed_games_keeps_foreign_settings():
    tweak = tweaks.BY_KEY["windowed"]
    value = tweak.values[0]
    before = tweak.snapshot()
    registry.write(value.hive, value.path, value.name, "VRROptimizeEnable=0;", registry.SZ)
    tweak.enable()
    assert registry.read(value.hive, value.path, value.name)[0] == "VRROptimizeEnable=0;SwapEffectUpgradeEnable=1;"
    registry.restore(value.hive, value.path, value.name, before[0])


def test_power_plan(report):
    before = power.snapshot()
    report(f"планы питания: {[power.name(s) for s in power.schemes()]}, режим {before}")
    chosen = power.boost()
    report(f"включила: {power.name(chosen)}")
    if chosen != power.OVERLAY_BEST:
        assert power.active() == chosen
    power.restore(before)
    assert power.active() == before["scheme"]
    power.remove_ours()
    assert power.OURS not in power.schemes()


def test_service_stop_and_start(report):
    for name in ("DoSvc", "BITS", "wuauserv"):
        was = services.running(name)
        services.start(name)
        assert services.running(name)
        try:
            report(f"служба {name}: остановилась {services.stop(name)}")
        except OSError as exc:
            report(f"служба {name}: {exc}")
        if was:
            services.start(name)


def test_calm_and_wake(usual):
    child = subprocess.Popen([winapi.system_exe("ping.exe"), "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL,
                             creationflags=subprocess.NORMAL_PRIORITY_CLASS)
    try:
        usual(child.pid)
        before = procs.priority(child.pid)
        was = procs.calm(child.pid)
        assert was == before | procs.DISK_TOO
        assert procs.priority(child.pid) == procs.BELOW and procs.disk_rank(child.pid) == procs.DISK_LOW
        assert procs.eco(child.pid) is True
        assert procs.wake(child.pid, was)
        assert procs.priority(child.pid) == before and procs.disk_rank(child.pid) == procs.DISK_USUAL
        assert procs.eco(child.pid) is False
    finally:
        child.kill()


def test_game_mode_round_trip(usual, report):
    i18n.use("ru")
    config, journal = Config(), Journal()
    child = subprocess.Popen([winapi.system_exe("ping.exe"), "-n", "120", "127.0.0.1"], stdout=subprocess.DEVNULL,
                             creationflags=subprocess.NORMAL_PRIORITY_CLASS)
    config["background"] = {"ping.exe": {"eco": True, "net": procs.MUTE, "name": "Пинг"}}
    asked = []

    def net(rules):
        asked.append(rules)
        return {"muted": [r["path"] for r in rules or []], "limited": [], "errors": {}}

    steps = {}
    mode = GameMode(config, journal, net, lambda key, state, detail: steps.__setitem__(key, (state, detail)))
    try:
        usual(child.pid)
        before = (power.snapshot(), {n: services.running(n) for n in ("DoSvc", "BITS", "wuauserv")},
                  registry.read("HKCU", r"Software\Microsoft\GameBar", "AutoGameModeEnabled"))
        mode.start()
        report(f"игровой режим: {steps}")
        assert steps["power"][0] == "ok" and steps["windows"][0] == "ok" and steps["eco"][0] == "ok"
        assert steps["net"][0] == "ok" and asked[0][0]["path"].lower().endswith("ping.exe")
        assert steps["memory"][0] == "ok" and memory.importance(child.pid) == memory.VERY_LOW
        assert steps["updates"] == ("ok", i18n.tr("step_updates_fenced"))
        assert procs.priority(child.pid) == procs.BELOW
        mode.keep()
        report(f"обновления просыпались во время игры: {mode.woken}")
        assert child.pid in [pid for pid, *_ in Journal().active("session", "game")["before"]["calmed"]]
        assert mode.stop() == []
        assert asked[-1] is None
        assert procs.priority(child.pid) == procs.NORMAL and memory.importance(child.pid) == memory.USUAL
        after = (power.snapshot(), {n: services.running(n) for n in ("DoSvc", "BITS", "wuauserv")},
                 registry.read("HKCU", r"Software\Microsoft\GameBar", "AutoGameModeEnabled"))
        assert after == before
        assert Journal().active("session", "game") is None

        # сбой посреди игры: новая копия программы возвращает всё сама
        mode.start()
        fresh = GameMode(config, Journal(), net, lambda *_: None)
        assert fresh.recover()
        assert (power.snapshot(), procs.priority(child.pid)) == (before[0], procs.NORMAL)
        assert memory.importance(child.pid) == memory.USUAL and procs.disk_rank(child.pid) == procs.DISK_USUAL
    finally:
        child.kill()
        power.remove_ours()


def test_cleanup_is_careful(tmp_path):
    root, foreign = tmp_path / "корзина", tmp_path / "чужое"
    (root / "a" / "b").mkdir(parents=True)
    foreign.mkdir()
    (foreign / "важное.txt").write_text("не трогать")
    old, fresh = root / "a" / "b" / "old.tmp", root / "fresh.tmp"
    old.write_bytes(b"x" * 5000)
    fresh.write_bytes(b"y" * 100)
    os.chmod(old, 0o444)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "link"), str(foreign)], check=True, capture_output=True)
    (root / "busy.tmp").write_bytes(b"z" * 10)
    busy = open(root / "busy.tmp", "ab")  # открытый файл Windows удалить не даст
    item = cleanup.Item("temp", "folder", (cleanup.Place(root, 0),))
    assert cleanup.scan(item) == (5110, 3)
    freed, done, skipped = cleanup.clean(item)
    busy.close()
    assert (freed, done, skipped) == (5100, 2, 1)
    assert (foreign / "важное.txt").exists(), "очистка ушла по ссылке в чужую папку"
    assert not (root / "a").exists() and root.exists()
    young = cleanup.Item("temp", "folder", (cleanup.Place(root, 3600),))
    assert cleanup.scan(young) == (0, 0)


def test_cleanup_scan_real(report):
    for item in cleanup.items():
        started = time.monotonic()
        size, count = cleanup.scan(item)
        report(f"очистка {item.key}: {size / 1e6:.1f} МБ, файлов {count}, {time.monotonic() - started:.1f} с")


def test_tools(report):
    i18n.use("ru")
    for key in ("dns_flush", "standby"):
        report(f"утилита {key}: {tools.BY_KEY[key].job()}")
    services.start("Audiosrv")
    report(f"утилита audio: {tools.audio()}")
    try:
        report(f"утилита restore_point: {tools.restore_point()}")
    except OSError as exc:
        report(f"утилита restore_point: {exc}")
    try:
        report(f"утилита explorer: {tools.explorer()}")
    except OSError as exc:
        report(f"утилита explorer: {exc}")


def test_autostart():
    autostart.enable()
    assert autostart.enabled()
    done = subprocess.run(["schtasks", "/Query", "/TN", "Nigimi", "/XML"], capture_output=True)
    assert b"HighestAvailable" in done.stdout and b"--tray" in done.stdout
    autostart.disable()
    assert not autostart.enabled()
    autostart.disable()


def test_metrics(report):
    meter = metrics.Metrics()
    time.sleep(1)
    data = meter.read()
    meter.close()
    report(f"железо: {meter.cpu_name!r}, {meter.gpu_name!r}, {data}")
    assert 0 <= data["cpu"] <= 100 and 0 < data["ram"] <= 100 and data["ram_total"] > 1e9


def test_hotkeys():
    from nigimi.system.hotkeys import Hotkeys

    pressed = []
    keys = Hotkeys(pressed.append)
    assert keys.set({"show": "Ctrl+Alt+N", "game": "Ctrl+Alt+G"}) == {}
    other = Hotkeys(lambda name: None)
    assert "show" in other.set({"show": "Ctrl+Alt+N"})
    tools.press(0x11, 0x12, 0x4E)
    time.sleep(0.5)
    assert pressed == ["show"]
    assert "bad" in keys.set({"bad": "Ctrl+Нет"})
    keys.close()
    other.close()


def test_library_and_fullscreen(report):
    report(f"игры на этой машине: {games.library()}, полный экран: {games.fullscreen_pid()}")


def test_presentmon_starts(report):
    record = fps.Recorder(os.getpid(), 2)
    report(f"PresentMon без кадров: {record.finish()}, код {record._proc.returncode}")
    assert record._proc.returncode == 0


@pytest.mark.skipif(sys.platform != "win32", reason="только Windows")
def test_hags_query(report):
    report(f"аппаратное планирование: {tweaks.hags_caps()}")
