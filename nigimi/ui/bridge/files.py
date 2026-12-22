from __future__ import annotations

import os
import subprocess
import threading
import time

from PySide6.QtCore import Property, QObject, Signal, Slot

from ...core import log
from ...core.i18n import explain, tr
from ...system import files, winapi
from ..models import DictListModel
from .base import Jobs

LOG = log.get("files")
SHOWN = 80


class Files(QObject):
    """Место на диске: что его занимает, большие файлы и размеры игр."""

    changed = Signal()
    toast = Signal(str, str)

    def __init__(self, jobs: Jobs, game, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._game = game
        self._map: files.Map | None = None
        self._busy = False
        self._share = 0.0
        self._drive = ""
        self._path = ""
        self._view = "folders"
        self._stop = threading.Event()
        self._drives = DictListModel({"letter": "", "label": "", "total": 0.0, "free": 0.0}, "letter", self)
        self._rows = DictListModel({"path": "", "name": "", "size": 0.0, "share": 0.0, "kind": "", "where": "",
                                    "locked": "", "busy": False}, "path", self)
        self._games = DictListModel({"key": "", "name": "", "path": "", "source": "", "size": 0.0, "disk": "",
                                     "number": "", "folder": ""}, "key", self)
        game.changed.connect(self._on_game)

    # --- диски и обход ------------------------------------------------------------------------------

    @Slot()
    def refresh(self) -> None:
        def took(found: list[files.Drive]) -> None:
            self._drives.reset([{"letter": d.letter, "label": d.label, "total": float(d.total), "free": float(d.free)}
                                for d in found])
            if not self._drive and found:
                self._drive = found[0].letter
            self.changed.emit()

        self._jobs.run(files.drives, took)
        self._fill_games()

    def _on_game(self) -> None:
        if self._game.current and self._busy:  # во время игры диск нужен ей
            self._stop.set()
        self._fill_games()

    def _playing(self) -> str:
        now = self._game.current
        if not now:
            return ""
        own = next((g.folder for g in self._game.library if g.folder and now[1].lower().startswith(g.folder + "\\")), "")
        return own or now[1].rpartition("\\")[0]

    @Slot(str)
    def scan(self, letter: str) -> None:
        if self._busy:
            return
        if self._game.current:
            self.toast.emit("info", tr("files_in_game"))
            return
        self._stop.clear()
        self._busy, self._share, self._drive = True, 0.0, letter
        self._map, self._path = None, f"{letter}:\\"
        self._rows.reset([])
        self.changed.emit()
        row = self._drives.find(letter) or {"total": 0, "free": 0}
        used = max(1.0, row["total"] - row["free"])
        chart = files.Map(f"{letter}:\\", [self._playing()])
        told = [0.0]

        def progress() -> None:
            if time.monotonic() - told[0] > 0.2:
                told[0] = time.monotonic()
                share = min(0.99, chart.seen / used)
                self._jobs.ui(lambda: self._step(share))

        def finish(whole: bool) -> None:
            self._busy = False
            self._map = chart if whole else None
            self._show()

        def fail(error: Exception) -> None:
            self._busy = False
            self.toast.emit("bad", explain(error))
            self.changed.emit()

        self._jobs.run(lambda: chart.build(self._stop.is_set, progress), finish, fail)

    def _step(self, share: float) -> None:
        self._share = share
        self.changed.emit()

    @Slot()
    def cancel(self) -> None:
        self._stop.set()

    # --- что показать ---------------------------------------------------------------------------------

    def _locked(self, path: str) -> str:
        return files.guard(path, [g.folder for g in self._game.library] + [self._playing()], os.environ.get("USERPROFILE", ""))

    def _show(self) -> None:
        if self._map is None:
            self._rows.reset([])
        elif self._view == "big":
            rows = self._map.big()[:SHOWN]
            top = rows[0][0] if rows else 1
            self._rows.reset([{"path": path, "name": path.rpartition("\\")[2], "size": float(size), "share": size / top,
                               "kind": "file", "where": path.rpartition("\\")[0], "locked": self._locked(path)}
                              for size, path in rows])
        else:
            folder = self._map.find(self._path)
            if folder is None:
                self._path = self._map.root
                folder = self._map.tree
            top = max(1, folder.size)
            base = self._path.rstrip("\\")
            rows = [{"path": f"{base}\\{f.name}", "name": f.name, "size": float(f.size), "share": f.size / top,
                     "kind": "folder", "where": "", "locked": self._locked(f"{base}\\{f.name}")}
                    for f in folder.folders[:SHOWN]]
            own = [(size, path) for size, path in self._map.big(self._path) if path.rpartition("\\")[0].lower() == base.lower()]
            rows += [{"path": path, "name": path.rpartition("\\")[2], "size": float(size), "share": size / top,
                      "kind": "file", "where": "", "locked": self._locked(path)} for size, path in own]
            rows.sort(key=lambda row: -row["size"])
            rest = max(0, folder.rest - sum(size for size, _path in own))
            if rest:
                rows.append({"path": "?", "name": tr("files_rest"), "size": float(rest), "share": rest / top, "kind": "rest"})
            self._rows.reset(rows)
        self.changed.emit()

    @Slot(str)
    def enter(self, path: str) -> None:
        if self._map and self._map.find(path):
            self._path = path
            self._show()

    @Slot()
    def up(self) -> None:
        if self._map and len(self._path) > 3:
            parent = self._path.rstrip("\\").rpartition("\\")[0]
            self._path = parent + "\\" if len(parent) == 2 else parent
            self._show()

    @Slot(str)
    def setView(self, view: str) -> None:
        self._view = view
        self._show()

    # --- действия ----------------------------------------------------------------------------------------

    @Slot(str)
    def reveal(self, path: str) -> None:
        """Показывает в проводнике. Проводник запускается с обычными правами."""
        if winapi.WINDOWS and os.path.exists(path):
            subprocess.Popen(f'"{winapi.explorer_exe()}" /select,"{path}"')

    @Slot(str)
    def remove(self, path: str) -> None:
        row = self._rows.find(path)
        if not row or row["busy"] or self._locked(path) or row["kind"] == "rest":
            return
        self._rows.update(path, busy=True)

        def finish(gone: bool) -> None:
            self._rows.update(path, busy=False)
            if gone and self._map:
                self._map.forget(path)
                self.toast.emit("ok", tr("files_removed", name=row["name"]))
                self.refresh()
                self._show()

        def fail(error: Exception) -> None:
            self._rows.update(path, busy=False)
            self.toast.emit("bad", tr("files_remove_fail", name=row["name"], error=explain(error)))

        self._jobs.run(lambda: files.recycle(path), finish, fail)

    # --- игры -------------------------------------------------------------------------------------------------

    def _fill_games(self) -> None:
        rows = [{"key": g.folder or g.exe, "name": g.name, "path": g.art or g.exe, "source": g.source,
                 "size": float(g.size), "disk": (g.folder or g.exe)[:1].upper(), "number": g.number, "folder": g.folder}
                for g in self._game.library]
        self._games.reset(sorted(rows, key=lambda row: (-row["size"], row["name"].lower())))
        self.changed.emit()

    @Slot(str)
    def uninstall(self, number: str) -> None:
        """Удаляет сам Steam, со своим вопросом: так не останется мусора в реестре."""
        if number.isdigit() and winapi.WINDOWS:
            subprocess.Popen([winapi.explorer_exe(), f"steam://uninstall/{number}"])

    def relabel(self) -> None:
        self._show()

    def close(self) -> None:
        self._stop.set()

    drives = Property(QObject, lambda self: self._drives, constant=True)
    rows = Property(QObject, lambda self: self._rows, constant=True)
    games = Property(QObject, lambda self: self._games, constant=True)
    gamesSize = Property(float, lambda self: sum(row["size"] for row in self._games.rows()), notify=changed)
    busy = Property(bool, lambda self: self._busy, notify=changed)
    ready = Property(bool, lambda self: self._map is not None, notify=changed)
    progress = Property(float, lambda self: self._share, notify=changed)
    drive = Property(str, lambda self: self._drive, notify=changed)
    path = Property(str, lambda self: self._path, notify=changed)
    view = Property(str, lambda self: self._view, notify=changed)
    skipped = Property(bool, lambda self: bool(self._map and self._map.skipped), notify=changed)
