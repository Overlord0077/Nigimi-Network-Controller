import random

import pytest

pytest.importorskip("PySide6.QtCore")
from nigimi.ui.models import DictListModel  # noqa: E402


def make():
    return DictListModel({"key": "", "value": 0}, "key")


def test_reset_keeps_order_and_values():
    model = make()
    rnd = random.Random(3)
    for _ in range(200):
        keys = rnd.sample("abcdefghij", rnd.randrange(0, 10))
        rows = [{"key": k, "value": rnd.randrange(5)} for k in keys]
        model.reset(rows)
        assert model.rows() == rows
        assert model.rowCount() == len(rows)


def test_only_changed_fields_are_reported():
    model = make()
    model.reset([{"key": "a", "value": 1}, {"key": "b", "value": 2}])
    seen = []
    model.dataChanged.connect(lambda first, last, roles: seen.append((first.row(), len(roles))))
    model.reset([{"key": "a", "value": 1}, {"key": "b", "value": 3}])
    assert seen == [(1, 1)]
    assert model.update("a", value=1) and seen == [(1, 1)]
    assert model.update("a", value=9) and seen == [(1, 1), (0, 1)]
    assert not model.update("zzz", value=1)


def test_duplicate_keys_are_refused():
    with pytest.raises(ValueError):
        make().reset([{"key": "a"}, {"key": "a"}])
