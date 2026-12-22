from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from ...core.i18n import explain, tr
from ...system import startup
from ..models import DictListModel
from .base import Jobs


class Startup(QObject):
    """Автозагрузка: что стартует вместе с Windows."""

    changed = Signal()
    toast = Signal(str, str)

    def __init__(self, jobs: Jobs, journal, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._box = startup.StartupBox(journal)
        self._items = DictListModel({"key": "", "name": "", "path": "", "on": True, "busy": False}, "key", self)

    @Slot()
    def refresh(self) -> None:
        def took(found: list[startup.Entry]) -> None:
            self._items.reset([{"key": e.key, "name": e.name, "path": e.path, "on": e.on} for e in found])
            self.changed.emit()

        self._jobs.run(startup.entries, took, lambda e: self.toast.emit("warn", explain(e)))

    @Slot(str, bool)
    def set(self, key: str, on: bool) -> None:
        row = self._items.find(key)
        if not row or row["busy"]:
            return
        self._items.update(key, busy=True)

        def finish(_result) -> None:
            self._items.update(key, busy=False, on=on)
            self.toast.emit("ok", tr("start_on" if on else "start_off", name=row["name"]))
            self.changed.emit()

        def fail(error: Exception) -> None:
            self._items.update(key, busy=False)
            self.toast.emit("bad", explain(error))

        self._jobs.run(lambda: self._box.set(key, row["name"], on), finish, fail)

    items = Property(QObject, lambda self: self._items, constant=True)
    onCount = Property(int, lambda self: sum(row["on"] for row in self._items.rows()), notify=changed)
