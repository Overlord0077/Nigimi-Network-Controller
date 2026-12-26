"""Твики, очистка, утилиты, DNS и откат."""

from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ...core import log
from ...core.config import Config
from ...core.i18n import explain, tr
from ...net import dns, doh
from ...sound import cable, com, wiring
from ...system import cleanup, power, profiles, startup, tools, tweaks, winapi
from ..models import DictListModel
from .base import Jobs

LOG = log.get("system")


class Tweaks(QObject):
    changed = Signal()
    toast = Signal(str, str)

    def __init__(self, jobs: Jobs, journal, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._journal = journal
        self._box = tweaks.TweakBox(journal)
        self._loaded = False
        self._items = DictListModel({"key": "", "group": "", "icon": "", "mode": "off", "busy": False,
                                     "recommended": False, "reboot": False, "relogin": False, "ours": False, "note": ""},
                                    "key", self)

    @Slot()
    def refresh(self) -> None:
        def look() -> list[dict]:
            rows = []
            for tweak in tweaks.fitting():
                try:
                    state = tweak.state()
                except OSError:
                    LOG.exception("Состояние %s не прочиталось", tweak.key)
                    continue
                ours = self._journal.active("tweak", tweak.key) is not None
                if tweak.group == tweaks.REPAIR and state == tweaks.ON and not ours:
                    continue  # не сломано, чинить нечего
                details = tweak.details()
                rows.append({"key": tweak.key, "group": tweak.group, "icon": tweak.icon, "mode": state,
                             "recommended": tweak.recommended, "reboot": tweak.reboot, "relogin": tweak.relogin,
                             "ours": ours, "note": tr("tw_off_now", names=details) if details else ""})
            return rows

        self._jobs.run(look, self._took)

    def _took(self, rows: list[dict]) -> None:
        busy = {row["key"] for row in self._items.rows() if row["busy"]}
        self._items.reset([{**row, "busy": row["key"] in busy} for row in rows])
        self._loaded = True
        self.changed.emit()

    @Slot(str, bool)
    def set(self, key: str, on: bool) -> None:
        self._items.update(key, busy=True)

        def finish(state: str) -> None:
            self._items.update(key, busy=False, mode=state, ours=self._journal.active("tweak", key) is not None)
            row = self._items.find(key) or {}
            text = tr("tweak_done_on" if on else "tweak_done_off", name=tr(f"tw_{key}"))
            if row.get("reboot"):
                text += ". " + tr("need_reboot")
            elif row.get("relogin"):
                text += ". " + tr("need_relogin")
            self.toast.emit("ok", text)
            self.changed.emit()

        def fail(error: Exception) -> None:
            self._items.update(key, busy=False)
            self.toast.emit("bad", tr("tweak_fail", name=tr(f"tw_{key}"), error=explain(error)))
            self.refresh()

        self._jobs.run(lambda: self._box.set(key, on), finish, fail)

    @Slot()
    def applyRecommended(self) -> None:
        """Включает советуемые твики по очереди, каждый со своей проверкой."""
        wanted = [row["key"] for row in self._items.rows() if row["recommended"] and row["mode"] != "on"]
        if not wanted:
            self.toast.emit("info", tr("tweak_all_done"))
            return
        for key in wanted:
            self._items.update(key, busy=True)

        def work() -> list[str]:
            failed = []
            for key in wanted:
                try:
                    self._box.set(key, True)
                except Exception:  # noqa: BLE001
                    LOG.exception("Твик %s не включился", key)
                    failed.append(key)
            return failed

        def finish(failed: list[str]) -> None:
            for key in wanted:
                self._items.update(key, busy=False)
            self.toast.emit("warn" if failed else "ok",
                            tr("tweak_batch", done=len(wanted) - len(failed), all=len(wanted)))
            self.refresh()

        self._jobs.run(work, finish)

    items = Property(QObject, lambda self: self._items, constant=True)
    loaded = Property(bool, lambda self: self._loaded, notify=changed)
    onCount = Property(int, lambda self: sum(row["mode"] == "on" for row in self._items.rows()), notify=changed)
    todoCount = Property(int, lambda self: sum(row["recommended"] and row["mode"] != "on"
                                               for row in self._items.rows()), notify=changed)
    hasRepairs = Property(bool, lambda self: any(row["group"] == tweaks.REPAIR for row in self._items.rows()), notify=changed)
    # чужая сборка выключила оптимизацию полного экрана: такие игры выходят на видео чёрными
    oldScreen = Property(bool, lambda self: (self._items.find("fix_fullscreen") or {}).get("mode", "on") != "on", notify=changed)


class Cleanup(QObject):
    changed = Signal()
    toast = Signal(str, str)

    def __init__(self, jobs: Jobs, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._busy = ""
        self._scanned = False
        self._known = {item.key: item for item in cleanup.items()}
        self._items = DictListModel({"key": "", "icon": "", "size": 0.0, "files": 0, "checked": True, "mode": "",
                                     "confirm": False, "busy": False}, "key", self)
        self._items.reset([{"key": item.key, "icon": item.icon, "checked": item.checked, "confirm": item.confirm}
                           for item in self._known.values()])

    def _rows(self) -> list[dict]:
        return self._items.rows()

    @Slot()
    def scan(self) -> None:
        if self._busy:
            return
        self._busy = "scan"
        for row in self._rows():
            self._items.update(row["key"], mode="scan")
        self.changed.emit()
        left = set(self._known)

        def took(key: str, size: int, files: int) -> None:
            self._items.update(key, size=float(size), files=files, mode="")
            left.discard(key)
            if not left:
                self._busy, self._scanned = "", True
            self.changed.emit()

        running = {name for name, _parent in winapi.processes().values()}
        for key, item in self._known.items():
            self._items.update(key, busy=cleanup.in_use(item, running))
            self._jobs.run(lambda item=item: cleanup.scan(item), lambda r, key=key: took(key, *r),
                           lambda _e, key=key: took(key, 0, 0))

    @Slot(str)
    def toggle(self, key: str) -> None:
        row = self._items.find(key)
        if row:
            self._items.update(key, checked=not row["checked"])
            self.changed.emit()

    @Slot()
    def clean(self) -> None:
        wanted = [row["key"] for row in self._rows() if row["checked"] and row["files"] and not row["busy"]]
        if self._busy or not wanted:
            return
        self._busy = "clean"
        for key in wanted:
            self._items.update(key, mode="clean")
        self.changed.emit()

        def work() -> tuple[int, int]:
            total = held = 0
            for key in wanted:
                freed, _done, busy = cleanup.clean(self._known[key])
                total += freed
                held += busy
                self._jobs.ui(lambda key=key: self._items.update(key, mode="done"))
            return total, held

        def finish(result: tuple[int, int]) -> None:
            self._busy = ""
            total, held = result
            text = tr("clean_done", size=human(total))
            self.toast.emit("ok", text + (". " + tr("clean_held", n=held) if held else ""))
            self.scan()

        def fail(error: Exception) -> None:
            self._busy = ""
            self.toast.emit("bad", explain(error))
            self.scan()

        self._jobs.run(work, finish, fail)

    items = Property(QObject, lambda self: self._items, constant=True)
    busy = Property(str, lambda self: self._busy, notify=changed)
    scanned = Property(bool, lambda self: self._scanned, notify=changed)
    total = Property(float, lambda self: sum(row["size"] for row in self._rows() if row["checked"] and not row["busy"]),
                     notify=changed)
    binChecked = Property(bool, lambda self: any(row["confirm"] and row["checked"] and row["files"]
                                                 for row in self._rows()), notify=changed)


def human(size: float) -> str:
    for unit, step in (("u_gb", 1024 ** 3), ("u_mb", 1024 ** 2), ("u_kb", 1024)):
        if size >= step:
            value = size / step
            return f"{value:.1f}".replace(".", tr("decimal_point")) + " " + tr(unit)
    return f"{int(size)} {tr('u_b')}"


class Tools(QObject):
    changed = Signal()
    toast = Signal(str, str)

    def __init__(self, jobs: Jobs, journal, mode, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._journal = journal
        self._mode = mode
        self._items = DictListModel({"key": "", "icon": "", "danger": False, "busy": False}, "key", self)
        self._items.reset([{"key": tool.key, "icon": tool.icon, "danger": tool.danger} for tool in tools.TOOLS])
        self._plans = DictListModel({"key": "", "name": "", "current": False}, "key", self)
        self._has_max = True  # пока не узнали планы, кнопку «максимум» не показываем
        self._planning = False

    @Slot(str)
    def run(self, key: str) -> None:
        row = self._items.find(key)
        if not row or row["busy"]:
            return
        self._mark(key, True)

        def finish(text: str) -> None:
            self._mark(key, False)
            self.toast.emit("ok", text)

        def fail(error: Exception) -> None:
            self._mark(key, False)
            self.toast.emit("bad", explain(error))

        self._jobs.run(tools.BY_KEY[key].job, finish, fail)

    def _mark(self, key: str, busy: bool) -> None:
        self._items.update(key, busy=busy)
        self.changed.emit()

    @Slot()
    def refreshPlans(self) -> None:
        def look() -> list[dict]:
            now = power.active()
            return [{"key": scheme, "name": power.name(scheme), "current": scheme == now} for scheme in power.schemes()]

        def took(rows: list[dict]) -> None:
            self._plans.reset(power.fold(rows))
            self._has_max = any(row["key"] in (power.ULTIMATE, power.OURS) for row in rows)
            self.changed.emit()

        self._jobs.run(look, took)

    @Slot(str)
    def setPlan(self, key: str) -> None:
        if self._planning:
            return  # второй щелчок мог бы обогнать первый
        self._planning = True

        def work() -> None:
            # во время игры нынешний план временный, а вернуть надо тот, что был до неё
            before = self._mode.original_power()
            fresh = self._journal.active("power", "plan") is None
            ident = self._journal.open("power", "plan", before)
            try:
                power.boost() if key == "max" else power.activate(key)
            except Exception:
                if fresh:
                    self._journal.drop(ident)
                raise
            self._mode.keep_power()
            self._journal.open("power", "plan", before, name=power.name(power.active()))

        def finish(_result) -> None:
            self._planning = False
            self.refreshPlans()
            self.toast.emit("ok", tr("plan_done"))

        def fail(error: Exception) -> None:
            self._planning = False
            self.toast.emit("bad", explain(error))

        self._jobs.run(work, finish, fail)

    items = Property(QObject, lambda self: self._items, constant=True)
    plans = Property(QObject, lambda self: self._plans, constant=True)
    pointBusy = Property(bool, lambda self: self._items.find("restore_point")["busy"], notify=changed)
    hasMax = Property(bool, lambda self: self._has_max, notify=changed)


class Dns(QObject):
    changed = Signal()
    toast = Signal(str, str)

    def __init__(self, config: Config, jobs: Jobs, journal, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._jobs = jobs
        self._journal = journal
        self._busy = ""
        self._card = ""
        self._now: list[str] = []
        self._given: list[str] = []
        self._manual = False
        self._locked = False  # нынешний сервер Windows спрашивает зашифрованно
        self._stolen = False  # обычные вопросы перехватывает провайдер
        self._note: tuple[str, str, dict] = ("", "", {})  # чем кончилось последнее дело: вид, строка, что в неё подставить
        self._servers = DictListModel({"key": "", "name": "", "address": "", "ms": -1.0, "loss": 0.0, "secure": False,
                                       "measured": False, "current": False, "best": False}, "key", self)
        self._fill()

    def _fill(self) -> None:
        known = {row["key"]: row for row in self._servers.rows()}
        rows = [{"key": "auto", "name": tr("dns_auto"), "address": tr("dns_auto_text")}]
        rows += [{"key": s.key, "name": s.name, "address": ", ".join(s.v4)} for s in dns.SERVERS]
        custom = self._config["dns_custom"]
        if custom:
            rows.append({"key": "custom", "name": tr("dns_custom"), "address": custom})
        for row in rows:
            old = known.get(row["key"], {})
            row.update({k: old[k] for k in ("ms", "loss", "secure", "measured", "best") if k in old})
            row["current"] = row["key"] == self._current_key()
        self._servers.reset(rows)

    def relabel(self) -> None:
        self._fill()
        self.changed.emit()

    def _current_key(self) -> str:
        if not self._manual:
            return "auto"
        for server in dns.SERVERS:
            if self._now and self._now[0] in server.v4:
                return server.key
        return "custom" if self._config["dns_custom"] else ""

    def _say(self, kind: str = "", key: str = "", **args) -> None:
        """Итог остаётся на странице, пока не начнётся новое дело: всплывающую надпись легко пропустить."""
        self._note = kind, key, args
        self.changed.emit()

    @Slot()
    def refresh(self) -> None:
        def look() -> tuple[str, list[str], list[str], dict]:
            card = dns.adapter()
            return card, dns.current(card), dns.given(card), dns.manual(card)

        self._jobs.run(look, self._took, lambda e: self.toast.emit("warn", explain(e)))

    def _took(self, result: tuple[str, list[str], list[str], dict]) -> None:
        self._card, self._now, self._given, manual = result
        self._manual, self._locked = bool(manual["v4"]), bool(manual.get("doh"))
        self._fill()
        self.changed.emit()

    # --- замер ------------------------------------------------------------------------------------

    @Slot()
    def measure(self) -> None:
        if self._busy:
            return
        self._busy = "measure"
        self._say("info", "dns_say_asking")
        targets = {server.key: list(server.v4) for server in dns.SERVERS}
        if self._config["dns_custom"]:
            targets["custom"] = [a for a in dns.valid(self._config["dns_custom"]) if ":" not in a]
        if self._given:
            targets["auto"] = self._given[:1]
        heard: dict[str, dict[str, dns.Reply]] = {key: {} for key in targets}
        for key in targets:
            self._servers.update(key, measured=False, best=False)

        def took(key: str, way: str, reply: dns.Reply) -> None:
            heard[key][way] = reply
            if self._chosen(key, heard[key]) or len(heard[key]) == len(dns.ways(targets[key])):
                self._show(key, heard[key])

        def finish(stolen: bool) -> None:
            self._busy, self._stolen = "", stolen
            for key, replies in heard.items():
                self._show(key, replies)
            self._sum_up(heard)

        def fail(error: Exception) -> None:
            self._busy = ""
            self._say("bad", "dns_fail", error=explain(error))

        self._jobs.run(lambda: dns.measure_all(targets, lambda *one: self._jobs.ui(lambda: took(*one))), finish, fail)

    def _chosen(self, key: str, replies: dict[str, dns.Reply]) -> str:
        """Каким способом спрашивать сервер, если судить по его ответам. Пусто: никаким."""
        shy = key != "auto" and (self._stolen or self._config["dns_secure"]) and doh.CAN
        order = (dns.SECURE, dns.PLAIN) if shy else (dns.PLAIN, dns.SECURE)
        return next((way for way in order if way in replies and replies[way].good), "")

    def _show(self, key: str, replies: dict[str, dns.Reply]) -> None:
        way = self._chosen(key, replies)
        reply = replies[way or dns.PLAIN]
        self._servers.update(key, ms=reply.ms, loss=reply.loss, secure=way == dns.SECURE, measured=True)

    def _sum_up(self, heard: dict[str, dict[str, dns.Reply]]) -> None:
        """Одной строкой: что вышло из замера и что с этим делать."""
        good = {key: replies[way].ms for key, replies in heard.items() if (way := self._chosen(key, replies))}
        best = min(good, key=good.get) if good else ""
        for key in heard:
            self._servers.update(key, best=key == best)
        others = {key: replies for key, replies in heard.items() if key != "auto"}
        if not others.keys() & good.keys():
            self._say("warn", "dns_say_silent" if doh.CAN else "dns_say_silent_old")
        elif self._stolen:
            self._say("info", "dns_say_stolen" if doh.CAN else "dns_say_stolen_old")
        elif not any(replies[dns.PLAIN].good for replies in others.values()):
            self._say("info", "dns_say_blocked")
        elif best == "auto":
            self._say("ok", "dns_say_own", ms=round(good[best]))
        else:
            self._say("ok", "dns_say_best", n=len(good), all=len(heard), name=self._servers.find(best)["name"], ms=round(good[best]))

    # --- смена ------------------------------------------------------------------------------------

    @Slot(str)
    def apply(self, key: str) -> None:
        row = self._servers.find(key)
        if self._busy or row is None:
            return
        server = next((s for s in dns.SERVERS if s.key == key), None)
        name, secure = row["name"], self._config["dns_secure"]
        self._busy = key
        self._say("info", "dns_say_returning" if key == "auto" else "dns_say_checking", name=name)

        def work() -> str:
            card = dns.adapter()
            if key == "auto":
                entry = self._journal.active("dns", card)
                dns.restore(card, {"v4": [], "v6": []})
                if entry and not entry["before"].get("v4"):
                    self._journal.close(entry["id"])
                return ""
            address = dns.valid(row["address"])
            v4 = [a for a in address if ":" not in a]
            v6 = list(server.v6) if server else [a for a in address if ":" in a]
            fresh = self._journal.active("dns", card) is None
            ident = self._journal.open("dns", card, dns.manual(card), name=name)
            try:
                return dns.apply(card, v4, v6, secure,
                                 lambda: self._jobs.ui(lambda: self._say("info", "dns_say_setting", name=name)))
            except Exception:
                if fresh:
                    self._journal.drop(ident)
                raise

        def finish(way: str) -> None:
            self._busy = ""
            self._say("ok", {"": "dns_say_auto", dns.PLAIN: "dns_say_done", dns.SECURE: "dns_say_locked"}[way], name=name)
            self.refresh()

        def fail(error: Exception) -> None:
            self._busy = ""
            if isinstance(error, dns.Silent):
                self._say("bad", "dns_say_dead", name=name)
            elif isinstance(error, dns.Broken):
                self._say("bad", "dns_say_back", name=name)
            else:
                self._say("bad", "dns_fail", error=explain(error))
            self.refresh()

        self._jobs.run(work, finish, fail)

    @Slot(str, result=bool)
    def setCustom(self, text: str) -> bool:
        try:
            address = dns.valid(text)
        except ValueError:
            return False
        if not any(":" not in a for a in address):
            return False
        self._config["dns_custom"] = ", ".join(address)
        self._servers.update("custom", measured=False, best=False)
        self._fill()
        self.changed.emit()
        return True

    @Slot(bool)
    def setSecure(self, on: bool) -> None:
        """Шифровать всегда или только там, где иначе не выходит. Уже стоящий сервер переставляем сразу."""
        self._config["dns_secure"] = on
        self.changed.emit()
        if self._manual and self._locked != on and (key := self._current_key()):
            self.apply(key)

    servers = Property(QObject, lambda self: self._servers, constant=True)
    busy = Property(str, lambda self: self._busy, notify=changed)
    now = Property(str, lambda self: ", ".join(self._now), notify=changed)
    noteKind = Property(str, lambda self: self._note[0], notify=changed)
    note = Property(str, lambda self: tr(self._note[1], **self._note[2]) if self._note[1] else "", notify=changed)
    secure = Property(bool, lambda self: self._config["dns_secure"], notify=changed)
    canSecure = Property(bool, lambda self: doh.CAN, constant=True)
    locked = Property(bool, lambda self: self._locked, notify=changed)


class Rollback(QObject):
    """Страница «Откат»: что изменено и как это вернуть."""

    changed = Signal()
    reverted = Signal()
    toast = Signal(str, str)

    def __init__(self, jobs: Jobs, journal, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs = jobs
        self._journal = journal
        self._busy = False
        self._items = DictListModel({"id_": "", "kind": "", "icon": "", "title": "", "detail": "", "when": "",
                                     "active_": False, "busy": False}, "id_", self)
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(60)
        self._delay.timeout.connect(self._fill)
        journal.listen(lambda: jobs.ui(self._delay.start))
        self._fill()

    @staticmethod
    def _describe(entry: dict) -> tuple[str, str, str]:
        kind, key = entry["kind"], entry["key"]
        if kind == "tweak":
            tweak = tweaks.BY_KEY.get(key)
            return (tweak.icon if tweak else "sliders-horizontal"), tr(f"tw_{key}"), tr("rb_tweak")
        if kind == "dns":
            before = ", ".join(entry["before"].get("v4", [])) or tr("dns_auto")
            return "waypoints", f"DNS: {entry.get('name', '')}", tr("rb_was", value=before)
        if kind == "power":
            return "zap", tr("rb_plan"), entry.get("name", "")
        if kind == "profile":
            return "gamepad-2", profiles.BY_KEY[entry["game"]].name, tr("rb_profile", n=len(entry.get("after", {})))
        if kind == "startup":
            return "rocket", entry.get("name", ""), tr("rb_startup")
        if kind == "sound":
            return "mic", tr("nav_sounds"), tr("rb_sound")
        if kind == "cable":
            return "cable", "VB-CABLE", tr("rb_cable")
        return "zap", tr("nav_game"), tr("rb_session")

    def _fill(self) -> None:
        rows = []
        for entry in self._journal.entries()[:60]:
            icon, title, detail = self._describe(entry)
            moment = datetime.fromtimestamp(entry.get("time", time.time()))
            today = moment.date() == datetime.now().date()
            rows.append({"id_": entry["id"], "kind": entry["kind"], "icon": icon, "title": title, "detail": detail,
                         "when": moment.strftime("%H:%M") if today else moment.strftime("%d.%m %H:%M"),
                         "active_": entry["active"]})
        rows.sort(key=lambda row: not row["active_"])
        self._items.reset(rows)
        self.changed.emit()

    def relabel(self) -> None:
        self._delay.start()

    @Slot(str)
    def revert(self, ident: str) -> None:
        entry = next((e for e in self._journal.entries(only_active=True) if e["id"] == ident), None)
        if entry is None:
            return
        self._items.update(ident, busy=True)

        def finish(_result) -> None:
            self.toast.emit("ok", tr("rb_done"))
            self.reverted.emit()

        def fail(error: Exception) -> None:
            self._items.update(ident, busy=False)
            self.toast.emit("bad", tr("rb_fail", error=explain(error)))

        self._jobs.run(lambda: undo_entry(self._journal, entry), finish, fail)

    @Slot()
    def revertAll(self) -> None:
        self._busy = True
        self.changed.emit()

        def work() -> int:
            return undo_everything(self._journal, undo_entry)

        def finish(failed: int) -> None:
            self._busy = False
            self.toast.emit("warn" if failed else "ok", tr("rb_part", n=failed) if failed else tr("rb_all"))
            self.changed.emit()
            self.reverted.emit()

        self._jobs.run(work, finish)

    items = Property(QObject, lambda self: self._items, constant=True)
    activeCount = Property(int, lambda self: sum(r["active_"] and r["kind"] != "session" for r in self._items.rows()),
                           notify=changed)
    busy = Property(bool, lambda self: self._busy, notify=changed)


def undo_entry(journal, entry: dict) -> None:
    """Возвращает одно изменение и закрывает запись."""
    kind = entry["kind"]
    if kind == "tweak":
        tweaks.TweakBox(journal).undo(entry)
        return
    if kind == "dns":
        dns.restore(entry["key"], entry["before"])
    elif kind == "power":
        power.restore(entry["before"])
    elif kind == "profile":
        profiles.undo(entry)
    elif kind == "startup":
        startup.undo(entry)
    elif kind == "sound":
        with com.apartment():
            wiring.disconnect(entry)
    elif kind == "cable":
        with com.apartment():
            cable.remove()
    else:
        raise ValueError(f"не знаю, как вернуть {kind}")
    journal.close(entry["id"])


def undo_everything(journal, undo) -> int:
    """Возвращает все изменения. Сколько не вышло."""
    failed = 0
    for entry in journal.entries(only_active=True):
        if entry["kind"] == "session":
            continue
        try:
            undo(journal, entry)
        except Exception:  # noqa: BLE001
            LOG.exception("Не вернулось: %s %s", entry["kind"], entry["key"])
            failed += 1
    try:
        power.remove_ours()
    except OSError:
        LOG.exception("План питания не удалился")
    return failed
