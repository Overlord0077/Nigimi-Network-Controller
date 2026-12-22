from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal, Slot

from ...core import log

LOG = log.get("jobs")


class Jobs(QObject):
    """Запускает работу в фоне и возвращает результат в главный поток."""

    _ready = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="job")
        self._closed = False
        self._ready.connect(self._run, Qt.ConnectionType.QueuedConnection)

    @Slot(object)
    def _run(self, func: Callable[[], Any]) -> None:
        if not self._closed:
            func()

    def ui(self, func: Callable[[], Any]) -> None:
        """Выполнит func в главном потоке, когда до неё дойдёт очередь."""
        if not self._closed:
            self._ready.emit(func)

    def run(self, job: Callable[[], Any], done: Callable[[Any], Any] | None = None,
            fail: Callable[[Exception], Any] | None = None) -> None:
        def work() -> None:
            try:
                result = job()
            except Exception as exc:  # noqa: BLE001
                LOG.exception("Фоновая работа не удалась")
                if fail:
                    self.ui(lambda exc=exc: fail(exc))
                return
            if done:
                self.ui(lambda: done(result))

        if not self._closed:
            self._pool.submit(work)

    def close(self) -> None:
        self._closed = True
        self._pool.shutdown(wait=True, cancel_futures=True)


def short(error: Exception | str) -> str:
    """Первая строка ошибки: длинные простыни человеку ни к чему."""
    text = str(error).strip().splitlines()
    return (text[0] if text else "?")[:220]
