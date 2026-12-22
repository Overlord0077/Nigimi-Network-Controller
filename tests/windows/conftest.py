import sys

import pytest

collect_ignore_glob = [] if sys.platform == "win32" else ["test_*.py"]


@pytest.fixture(scope="session")
def report():
    """Цифры, которые нужно увидеть в журнале сборки."""
    lines = []
    yield lines.append
    print("\n--- ИЗМЕРЕНИЯ ---")
    for line in lines:
        print(line)
