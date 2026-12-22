"""Список словарей для QML. Обновляет только то, что изменилось, поэтому строки не мигают."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from PySide6.QtCore import Property, QAbstractListModel, QByteArray, QModelIndex, Qt, Signal, Slot


class DictListModel(QAbstractListModel):
    countChanged = Signal()

    def __init__(self, fields: Mapping[str, Any], key: str, parent=None) -> None:
        """fields: имя поля -> значение по умолчанию. key: поле, по которому узнаём строку."""
        super().__init__(parent)
        self._fields = dict(fields)
        self._names = list(fields)
        self._key = key
        self._rows: list[dict] = []
        self._roles = {Qt.ItemDataRole.UserRole + 1 + i: name for i, name in enumerate(self._names)}

    def roleNames(self) -> dict[int, QByteArray]:
        return {role: QByteArray(name.encode()) for role, name in self._roles.items()}

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        name = self._roles.get(role)
        return self._rows[index.row()][name] if name else None

    def _get_count(self) -> int:
        return len(self._rows)

    count = Property(int, _get_count, notify=countChanged)

    @Slot(int, result="QVariantMap")
    def get(self, row: int) -> dict:
        return dict(self._rows[row]) if 0 <= row < len(self._rows) else {}

    def rows(self) -> list[dict]:
        return [dict(row) for row in self._rows]

    def find(self, key: Any) -> dict | None:
        return next((dict(row) for row in self._rows if row[self._key] == key), None)

    def update(self, key: Any, **values: Any) -> bool:
        """Меняет поля одной строки."""
        for i, row in enumerate(self._rows):
            if row[self._key] == key:
                self._write(i, values)
                return True
        return False

    def _write(self, row: int, values: Mapping[str, Any]) -> None:
        current = self._rows[row]
        changed = [name for name, value in values.items() if name in self._fields and current[name] != value]
        if not changed:
            return
        for name in changed:
            current[name] = values[name]
        numbers = {name: role for role, name in self._roles.items()}
        spot = self.index(row, 0)
        self.dataChanged.emit(spot, spot, [int(numbers[name]) for name in changed])

    def reset(self, rows: Iterable[Mapping[str, Any]]) -> None:
        """Приводит список к новому виду: лишнее убирает, недостающее вставляет, остальное двигает."""
        wanted = [{name: row.get(name, default) for name, default in self._fields.items()} for row in rows]
        keys = [row[self._key] for row in wanted]
        if len(set(keys)) != len(keys):
            raise ValueError(f"повторяются ключи {self._key}")
        before = len(self._rows)
        alive = set(keys)
        for i in range(len(self._rows) - 1, -1, -1):
            if self._rows[i][self._key] not in alive:
                self.beginRemoveRows(QModelIndex(), i, i)
                del self._rows[i]
                self.endRemoveRows()
        for i, row in enumerate(wanted):
            at = next((j for j in range(i, len(self._rows)) if self._rows[j][self._key] == row[self._key]), -1)
            if at < 0:
                self.beginInsertRows(QModelIndex(), i, i)
                self._rows.insert(i, row)
                self.endInsertRows()
                continue
            if at != i:
                self.beginMoveRows(QModelIndex(), at, at, QModelIndex(), i)
                self._rows.insert(i, self._rows.pop(at))
                self.endMoveRows()
            self._write(i, row)
        if len(self._rows) != before:
            self.countChanged.emit()
