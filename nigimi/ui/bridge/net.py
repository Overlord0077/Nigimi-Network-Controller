from __future__ import annotations

import math
import threading

from PySide6.QtCore import Property, QObject, QSortFilterProxyModel, QUrl, Signal, Slot

from ...core import log
from ...core.config import Config
from ...core.i18n import explain, tr
from ...net.client import EngineClient
from ...system import procs, winapi
from ..models import DictListModel
from .base import Jobs

LOG = log.get("net")
EMPTY = {"muted": [], "limited": [], "driver": False, "errors": {}}


class ProgramFilter(QSortFilterProxyModel):
    """Поиск по названию и имени файла."""

    def __init__(self, source: DictListModel, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._text = ""
        self.setSourceModel(source)

    def search(self, text: str) -> None:
        self.beginFilterChange()
        self._text = text.strip().lower()
        self.endFilterChange()

    def filterAcceptsRow(self, row: int, _parent) -> bool:
        data = self.sourceModel().get(row)
        return self._text in f"{data['name']} {data['path']}".lower()


class Net(QObject):
    """Глушилка, лимиты и живая скорость программ."""

    changed = Signal()
    toast = Signal(str, str)

    def __init__(self, config: Config, jobs: Jobs, client: EngineClient | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._jobs = jobs
        self.client = client or EngineClient(self._from_engine)
        self._lock = threading.RLock()
        self._sending = threading.Lock()
        self._sent = self._answered = 0
        self._mine: dict[str, dict] = {}
        self._session: list[dict] = []
        self._driver = False
        self._busy = 0
        self._watching = False
        self._smooth: dict[str, float] = {}
        self._titles: dict[str, str] = {}
        fields = {"path": "", "name": "", "exe": "", "down": 0, "up": 0, "links": 0, "mute": False, "limitDown": 0,
                  "limitUp": 0, "locked": False, "error": "", "inGame": False}
        self._programs = DictListModel(fields, "path", self)
        self._shown = ProgramFilter(self._programs, self)
        self._rules = DictListModel(fields, "path", self)
        if config["keep_rules"]:
            for rule in config["rules"]:
                if isinstance(rule, dict) and rule.get("path"):
                    self._mine[rule["path"].lower()] = self._clean(rule)

    @staticmethod
    def _clean(rule: dict) -> dict:
        return {"path": str(rule["path"]), "mute": bool(rule.get("mute")),
                "down": max(0, int(rule.get("down") or 0)), "up": max(0, int(rule.get("up") or 0))}

    def start(self) -> None:
        self._refresh_rules()
        if self._mine:
            self._push()

    # --- правила -------------------------------------------------------------------------

    def _merged(self) -> list[dict]:
        """Правила человека важнее правил игрового режима."""
        with self._lock:
            out = {rule["path"].lower(): rule for rule in self._session}
            out.update(self._mine)
            return [dict(rule) for rule in out.values()]

    def _send(self) -> dict:
        """Отправляет правила помощнику. Строго по одной и всегда самый свежий список:
        при быстрых щелчках старый список не должен прийти последним."""
        with self._sending:
            self._sent += 1
            return {**self.client.apply(self._merged()), "number": self._sent}

    def _revive(self) -> dict:
        with self._sending:
            return self.client.restore()

    def session_rules(self, rules: list[dict] | None) -> dict:
        """Зовёт игровой режим из своего потока. None снимает его правила."""
        with self._lock:
            before, self._session = self._session, [self._clean(rule) for rule in rules or []]
            if not before and not self._session:
                return dict(EMPTY)
        result = self._send()
        self._jobs.ui(lambda: self._applied(result))
        return result

    def _push(self, done: str = "") -> None:
        self._busy += 1
        self.changed.emit()

        def finish(result: dict) -> None:
            self._busy -= 1
            self._applied(result)
            if done and not result["errors"]:
                self.toast.emit("ok", done)

        def fail(error: Exception) -> None:
            self._busy -= 1
            self.changed.emit()
            self.toast.emit("bad", tr("net_fail", error=explain(error)))

        self._jobs.run(self._send, finish, fail)

    def _applied(self, result: dict) -> None:
        number = result.get("number", self._answered)
        if number < self._answered:
            return  # ответ на уже устаревший список
        self._answered = number
        self._driver = result.get("driver", False)
        errors = {path.lower(): text for path, text in result.get("errors", {}).items()}
        self._refresh_rules(errors)
        for text in set(errors.values()):
            self.toast.emit("bad", tr("net_rule_fail", error=explain(text)))

    def _title(self, path: str) -> str:
        key = path.lower()
        if key not in self._titles:
            exe = key.rsplit("\\", 1)[-1]
            known = procs.KNOWN.get(exe)
            self._titles[key] = known[0] if known else (winapi.file_title(path) or exe.removesuffix(".exe"))
        return self._titles[key]

    def _row(self, path: str, rule: dict | None, in_game: bool, error: str = "") -> dict:
        rule = rule or {}
        return {"path": path, "name": self._title(path), "exe": path.rsplit("\\", 1)[-1], "mute": rule.get("mute", False),
                "limitDown": rule.get("down", 0), "limitUp": rule.get("up", 0), "inGame": in_game, "error": error}

    def _refresh_rules(self, errors: dict[str, str] | None = None) -> None:
        errors = errors or {}
        mine = set(self._mine)
        rows = [self._row(rule["path"], rule, rule["path"].lower() not in mine, explain(errors[rule["path"].lower()])
                if rule["path"].lower() in errors else "") for rule in self._merged()]
        rows.sort(key=lambda r: (r["inGame"], not r["mute"], r["name"].lower()))
        self._rules.reset(rows)
        by_path = {row["path"].lower(): row for row in rows}
        for row in self._programs.rows():
            fresh = by_path.get(row["path"].lower()) or self._row(row["path"], None, False)
            self._programs.update(row["path"], **{k: fresh[k] for k in
                                                  ("mute", "limitDown", "limitUp", "inGame", "error")})
        self._config["rules"] = [dict(rule) for rule in self._mine.values()]
        self.changed.emit()

    def _set(self, path: str, done: str = "", **values) -> None:
        if path.lower().rsplit("\\", 1)[-1] in procs.UNTOUCHABLE:
            self.toast.emit("warn", tr("net_locked"))
            return
        with self._lock:
            key = path.lower()
            rule = self._clean({**self._mine.get(key, {"path": path}), **values})
            if rule["mute"] or rule["down"] or rule["up"]:
                self._mine[key] = rule
            else:
                self._mine.pop(key, None)
        self._refresh_rules()
        self._push(done=done)

    @Slot(str, bool)
    def setMute(self, path: str, on: bool) -> None:
        name = self._title(path)
        self._set(path, tr("net_muted", name=name) if on else tr("net_unmuted", name=name), mute=on)

    @Slot(str, float, float)
    def setLimit(self, path: str, down: float, up: float) -> None:
        """Скорость в байтах за секунду, 0 снимает лимит."""
        name = self._title(path)
        self._set(path, tr("net_limited", name=name) if down or up else tr("net_unlimited", name=name),
                  down=int(down), up=int(up), mute=False)

    @Slot(str)
    def clear(self, path: str) -> None:
        self._set(path, tr("net_cleared", name=self._title(path)), mute=False, down=0, up=0)

    @Slot()
    def clearAll(self) -> None:
        """Снимает вообще всё, включая ограничения игрового режима."""
        with self._lock:
            self._mine.clear()
            self._session = []
        self._refresh_rules()
        self._push(done=tr("net_all_cleared"))

    @Slot(QUrl, result=str)
    def addFile(self, url: QUrl) -> str:
        """Добавляет в список программу, выбранную через «Обзор»."""
        path = url.toLocalFile().replace("/", "\\")
        if not path.lower().endswith(".exe"):
            self.toast.emit("warn", tr("net_not_exe"))
            return ""
        if self._programs.find(path) is None:
            rows = self._programs.rows()
            self._programs.reset([{**self._row(path, self._mine.get(path.lower()), False)}] + rows)
        return path

    # --- скорость ----------------------------------------------------------------------------

    @Slot(bool)
    def watch(self, on: bool) -> None:
        if on == self._watching:
            return
        self._watching = on
        self._jobs.run(lambda: self.client.watch(on),
                       fail=lambda e: self.toast.emit("bad", tr("net_fail", error=explain(e))))

    def _from_engine(self, message: dict) -> None:
        """Приходит из потока чтения канала."""
        kind = message.get("ev")
        if kind == "rates":
            self._jobs.ui(lambda: self._take(message["apps"]))
        elif kind == "limiter-failed":
            self._jobs.ui(lambda: self._limiter_failed(message.get("error", "")))
        elif kind == "lost":
            self._jobs.run(self._revive, self._restored,
                           lambda e: self.toast.emit("bad", tr("net_fail", error=explain(e))))

    def _restored(self, result: dict) -> None:
        self._applied(result)
        self.toast.emit("warn", tr("net_restored"))

    def _limiter_failed(self, error: str) -> None:
        self._driver = False
        self.toast.emit("bad", tr("net_limit_fail", error=explain(error)))
        self.changed.emit()

    def _take(self, apps: list[dict]) -> None:
        if not self._watching:
            return
        merged = {rule["path"].lower(): rule for rule in self._merged()}
        rows, seen = [], set()
        for app in apps:
            path = app["path"]
            key = path.lower()
            if not path or key in seen:
                continue
            exe = key.rsplit("\\", 1)[-1]
            locked = exe in procs.UNTOUCHABLE
            if locked and not (app["down"] or app["up"]):
                continue
            seen.add(key)
            flow = app["down"] + app["up"]
            self._smooth[key] = self._smooth.get(key, 0.0) * 0.6 + flow * 0.4
            rows.append({**self._row(path, merged.get(key), key in merged and key not in self._mine),
                         "down": app["down"], "up": app["up"], "links": app["links"], "locked": locked})
        for key, rule in merged.items():  # ограниченные программы видны, даже если закрыты
            if key not in seen:
                rows.append(self._row(rule["path"], rule, key not in self._mine))
                seen.add(key)
        self._smooth = {key: value for key, value in self._smooth.items() if key in seen}

        def rank(row: dict) -> tuple:
            held = row["mute"] or row["limitDown"] or row["limitUp"]
            # скорость округляем до порядка, чтобы строки не прыгали каждую секунду
            level = int(math.log2(self._smooth.get(row["path"].lower(), 0.0) / 1024 + 1) / 2)
            return not held, -level, row["name"].lower(), row["path"]

        rows.sort(key=rank)
        self._programs.reset(rows)

    @Slot(str)
    def search(self, text: str) -> None:
        self._shown.search(text)

    def close(self) -> None:
        self.client.close()

    programs = Property(QObject, lambda self: self._shown, constant=True)
    rules = Property(QObject, lambda self: self._rules, constant=True)
    ruleCount = Property(int, lambda self: self._rules.rowCount(), notify=changed)
    muteCount = Property(int, lambda self: sum(row["mute"] for row in self._rules.rows()), notify=changed)
    driver = Property(bool, lambda self: self._driver, notify=changed)
    busy = Property(bool, lambda self: self._busy > 0, notify=changed)

