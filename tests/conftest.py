import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def own_data(tmp_path, monkeypatch):
    """Каждый тест пишет в свою папку, а не в настоящие настройки."""
    monkeypatch.setenv("NIGIMI_DATA", str(tmp_path / "data"))
