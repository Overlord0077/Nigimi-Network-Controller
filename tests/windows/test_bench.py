"""Оценка компьютера на настоящей Windows: железо узнаётся, замеры идут и ничего после себя не оставляют."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

import pytest

from nigimi.pc import bench, facts, score


@pytest.fixture(scope="module")
def found() -> facts.Facts:
    steps = []
    answer = facts.collect(steps.append)
    print("\n", answer)
    assert steps == ["cpu", "gpu", "ram", "board", "disk", "screen", "system", "net"]
    return answer


def leftovers() -> list[Path]:
    return [file for folder in (tempfile.gettempdir(), "C:\\", "D:\\") for file in Path(folder).glob("nigimi-*.tmp")]


def test_knows_the_computer(found):
    assert found.cpu and found.threads >= found.cores >= 1
    assert found.memory > 2 * facts.GB
    assert found.cards and found.cards[0].name
    system = [drive for drive in found.drives if drive.system]
    assert len(system) == 1 and "C" in system[0].letters and system[0].total > system[0].free > 0
    assert found.screens and found.screens[0].main and found.screens[0].width >= 800
    assert found.windows in (10, 11) and found.build
    assert found.secure is not None
    assert found.board.maker or found.board.system


def test_measures_and_judges(found):
    shares = []
    start = time.monotonic()
    speed = bench.run(found, shares.append, lambda: False)
    print("\n", round(time.monotonic() - start, 1), "с", speed)
    report = score.judge(found, speed)
    print(report)
    assert speed["done"] == 1
    assert speed["single"] > 1000 and speed["cache"] >= 2
    assert len(speed["seconds"]) == 20 and max(speed["seconds"]) > speed["single"]
    assert 2 < speed["read"] < 1000 and 20 < speed["delay"] < 400
    assert set(speed["drives"]) == set(bench.folders(found))
    assert all(load > 10 and random > 0.1 and write > 10 for load, random, write in speed["drives"].values())
    assert shares == sorted(shares) and shares[-1] == 1
    assert time.monotonic() - start < 90
    assert not leftovers()
    assert 1 <= report.overall <= 100 and report.parts["cpu"].score and report.parts["disk"].score


def test_stop_leaves_nothing(found):
    shares: list[float] = []
    with pytest.raises(bench.Stopped):
        bench.run(found, shares.append, lambda: bool(shares) and shares[-1] >= 0.7)  # уже пишет на диск
    time.sleep(1)
    assert not leftovers()
