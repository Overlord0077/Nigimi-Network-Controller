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


@pytest.fixture(scope="session")
def usual():
    """Серверы GitHub запускают всё в тихом режиме. Возвращает программе права, с которыми её запустил бы человек."""
    from nigimi.system import memory, procs, winapi

    def make(pid: int) -> None:
        handle = procs._open(pid)
        assert procs._set_disk_rank(handle, procs.DISK_USUAL)
        winapi.kernel32.CloseHandle(handle)
        assert memory.set_importance(pid, memory.USUAL)

    return make
