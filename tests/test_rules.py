"""Быстрые щелчки по правилам сети: в Windows должно остаться последнее, что выбрал человек."""

import random
import time
from concurrent.futures import ThreadPoolExecutor

from nigimi.core.config import Config
from nigimi.ui.bridge.net import Net

STEAM = r"C:\Games\Steam\steam.exe"


class Threads:
    """Рабочие потоки, как в программе, но без окна."""

    def __init__(self) -> None:
        self.pool = ThreadPoolExecutor(4)

    def run(self, work, done=None, fail=None) -> None:
        self.pool.submit(work)

    def ui(self, job) -> None:
        pass


class Helper:
    """Помощник, который отвечает то быстро, то медленно."""

    def __init__(self) -> None:
        self.rules = None

    def apply(self, rules):
        time.sleep(random.random() * 0.002)
        self.rules = rules
        return {"muted": [], "limited": [], "driver": False, "errors": {}}


def test_last_click_wins():
    for _ in range(25):
        jobs, helper = Threads(), Helper()
        net = Net(Config(), jobs, helper)
        for i in range(12):
            net.setLimit(STEAM, (i + 1) * 1000, 0)
        jobs.pool.shutdown(wait=True)
        assert [rule["down"] for rule in helper.rules] == [12000]


def test_late_answer_is_ignored():
    net = Net(Config(), Threads(), Helper())
    answer = {"muted": [], "limited": [], "errors": {}}
    net._applied({**answer, "driver": True, "number": 2})
    net._applied({**answer, "driver": False, "number": 1})
    assert net._driver
