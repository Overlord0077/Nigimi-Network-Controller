from __future__ import annotations

import time

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ... import __version__
from ...core import log
from ...core.config import Config
from ...core.i18n import explain, tr
from ...net import peers
from ...system import memory, procs, winapi
from ...system.blackbox import GB, Event, History, Reason, Session
from ..models import DictListModel
from .base import Jobs

LOG = log.get("lag")
ICONS = {"commit": "memory-stick", "memory": "memory-stick", "vram": "layers", "disk": "hard-drive", "heat": "flame",
         "cpu": "cpu", "core": "cpu", "gpu": "gpu", "router": "router", "loss": "wifi-off", "jump": "activity",
         "traffic": "arrow-down", "game": "server"}
BAD, SOSO, FINE = "#ff2f8e", "#ffc24b", "#35ffa4"
TIGHT = 90  # память занята настолько, что об этом стоит сказать в начале игры
SETTLED = 45_000  # через столько после запуска игра уже заняла почти всё, что ей нужно
SELDOM = 60  # чаще искать виноватого не стоит: сам поиск тоже занимает процессор
HOT, HOT_FOR, HOT_AGAIN = 87, 20, 900  # градусы, сколько секунд подряд и как часто напоминать
SAFE = 60_000  # как скоро после подвисания записать игру на диск
SEEN = (("cpu", "strip_item_cpu", "%"), ("core", "lag_seen_core", "%"), ("gpu", "strip_item_gpu", "%"),
        ("vram", "strip_item_vram", "%"), ("ram", "strip_item_ram", "%"), ("disk", "lag_seen_disk", "%"),
        ("temp", "lag_seen_temp", "°"), ("ping", "strip_item_ping", ""), ("loss", "lag_seen_loss", "%"))
GTA = {"gta5.exe", "gta5_enhanced.exe"}


def size(amount: float) -> str:
    """Память человеческими словами."""
    big = amount >= GB
    number = f"{amount / GB:.1f}" if big else str(round(amount / 1024 ** 2))
    return f"{number.replace('.', tr('decimal_point'))} {tr('u_gb') if big else tr('u_mb')}"


def speed(amount: float) -> str:
    big = amount >= 1024 ** 2
    number = f"{amount / 1024 ** 2:.1f}" if big else str(round(amount / 1024))
    return f"{number.replace('.', tr('decimal_point'))} {tr('u_mb') if big else tr('u_kb')}{tr('u_per_s')}"


def span(seconds: int) -> str:
    minutes = round(seconds / 60)
    return tr("span_min", m=max(1, minutes)) if minutes < 60 else tr("span_hour", h=minutes // 60, m=minutes % 60)


def facts(reason: Reason) -> dict:
    ready = dict(reason.facts)
    if "free" in ready:
        ready["free"] = size(max(0, ready["free"]))
    for way in ("down", "up"):
        if way in ready:
            ready[way] = speed(ready[way])
    return ready


class Lag(QObject):
    """«Почему лагает»: ответ по последним секундам, список подвисаний и итоги прошлых игр."""

    changed = Signal()
    toast = Signal(str, str)
    say = Signal(str, str, str)  # надпись поверх игры: иконка, текст, цвет

    def __init__(self, config: Config, jobs: Jobs, stats, game, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._jobs = jobs
        self._stats = stats
        self._game = game
        self._playing: tuple[int, str] | None = None
        self._busy = False
        self._blamed = 0.0
        self._chosen = 0.0  # начало прошлой игры, которую человек открыл. 0: идущая или самая свежая
        self._burning, self._warned = 0, -HOT_AGAIN
        self.history = History()
        self._events = DictListModel({"key": "", "at": 0.0, "asked": False, "icon_": "", "tone": "", "title": "",
                                      "text": "", "more": "", "blame": "", "fps": -1.0, "worst": 0.0}, "key", self)
        self._sessions = DictListModel({"key": "", "name": "", "at": 0.0, "seconds": 0, "fps": 0.0, "low": 0.0,
                                        "freezes": 0, "why": "", "open": False}, "key", self)
        stats.froze.connect(self._froze)
        stats.changed.connect(self._feel_heat)
        game.changed.connect(self.on_game)
        self._later = QTimer(self)
        self._later.setSingleShot(True)
        self._later.setInterval(SETTLED)
        self._later.timeout.connect(self._warn_memory)
        self._safe = QTimer(self)
        self._safe.setSingleShot(True)
        self._safe.setInterval(SAFE)
        self._safe.timeout.connect(self._save_now)
        self._show()

    # --- игра началась и закончилась --------------------------------------------------------------

    def on_game(self) -> None:
        now = self._game.current
        playing = (now[0], now[2]) if now else None
        if playing == self._playing:
            return
        before, self._playing = self._playing, playing
        self._stats.follow(playing[0] if playing else 0)
        if playing and before and playing[1] == before[1]:
            return  # та же игра перезапустилась
        if before:
            self._finish()
        if playing and self._config["box"]:
            self._stats.box.begin(playing[1], now[1].lower().rsplit("\\", 1)[-1])
            self._chosen = 0.0
            self._later.start()
        self._stats.watch("box", bool(playing) and self._config["box"])
        self._show()

    def _save_now(self) -> None:
        """Игра ещё идёт, но подвисания уже есть: пишем их на диск, вдруг компьютер выключится."""
        game = self._stats.box.copy()
        if game:
            self._jobs.run(lambda: self.history.add(game))

    def _finish(self) -> None:
        self._later.stop()
        self._safe.stop()
        done = self._stats.box.end()
        if done is None:
            return
        self.history.add(done)
        self._show()
        if not done.fps:
            return
        text = tr("lag_session", name=done.name, fps=round(done.fps), low=round(done.low), n=done.freezes)
        if done.freezes >= 3 and done.reason:
            text += " " + tr("lag_session_why", why=tr(f"lag_{done.reason}_short"))
        self.toast.emit("info", text)

    def set_on(self) -> None:
        """Человек включил или выключил запись."""
        self._playing = None
        self._finish()
        self.on_game()
        if not self._config["box"]:
            self._stats.watch("box", False)

    def _warn_memory(self) -> None:
        """Память почти кончилась уже на старте: говорим, кто её занял, пока игра не начала дёргаться."""
        now = self._stats.box.latest()
        if now is None or now.ram < TIGHT:
            return

        def done(blame: dict) -> None:
            if blame.get("memory"):
                name, amount = blame["memory"][0]
                self.say.emit("memory-stick", tr("lag_tight", share=round(now.ram), name=name, size=size(amount)), SOSO)

        self._jobs.run(self._blame_memory, done)

    def _feel_heat(self) -> None:
        """Видеокарта перегревается уже давно: говорим об этом прямо в игре, пока можно спокойно остановиться."""
        now = self._stats.box.latest() if self._stats.box.session else None
        self._burning = self._burning + 1 if now and (now.hot or now.temp >= HOT) else 0
        if self._burning == HOT_FOR and time.monotonic() - self._warned >= HOT_AGAIN:
            self._warned = time.monotonic()
            self.say.emit(ICONS["heat"], tr("lag_heat", temp=round(now.temp)), BAD)

    # --- события -------------------------------------------------------------------------------------

    def _froze(self, event: Event) -> None:
        self._noted()
        if event.reasons and event.reasons[0].key in ("commit", "memory") and time.monotonic() - self._blamed > SELDOM:
            self._blamed = time.monotonic()
            self._jobs.run(self._blame_memory, lambda blame: self._know(event, blame))

    @Slot()
    def ask(self) -> None:
        """Горячая клавиша или кнопка. Ответ сразу, а кто качал и кто занял память, чуть позже."""
        if self._busy:
            return
        if self._stats.box.session is None:
            self.toast.emit("warn", tr("lag_no_game"))
            self.say.emit("gamepad-2", tr("lag_no_game"), SOSO)
            return
        event = self._stats.box.ask()
        self._chosen = 0.0
        self._noted()
        row = self._row(event, self._stats.box.session.exe)
        self.say.emit(row["icon_"], row["title"], row["tone"])
        self._busy = True
        self.changed.emit()

        def look() -> dict:
            blame = self._blame_memory()
            try:
                blame["traffic"] = self._blame_traffic(peers.peek(3.0))
            except OSError as exc:
                LOG.warning("Кто качает, узнать не вышло: %s", explain(exc))
            return blame

        def done(blame: dict) -> None:
            self._busy = False
            self._know(event, blame)

        def fail(_error: Exception) -> None:
            self._busy = False
            self.changed.emit()

        self._jobs.run(look, done, fail)

    def _know(self, event: Event, blame: dict) -> None:
        event.blame.update(blame)
        self._noted()

    def _blame_memory(self) -> dict:
        """Кто, кроме самой игры и Windows, занял больше всего."""
        own = self._playing[0] if self._playing else 0
        rows = [e for e in memory.eaters(200 * 1024 ** 2) if own not in e.pids and memory.can_close(e.exe)]
        return {"memory": [(procs.title(e.exe, winapi.process_path(e.pids[0])), e.size) for e in rows[:3]]}

    def _blame_traffic(self, seen: peers.Peek) -> list[tuple[str, float, float]]:
        names: dict[str, list[float]] = {}
        running = winapi.processes()
        own = self._playing[0] if self._playing else 0
        for pid, (down, up) in seen.speed.items():
            exe = running.get(pid, ("?", 0))[0]
            # пустое имя: качает сама игра
            title = "" if pid == own else tr("net_system") if exe == "svchost.exe" else procs.title(
                exe, winapi.process_path(pid))
            both = names.setdefault(title, [0.0, 0.0])
            both[0] += down
            both[1] += up
        rows = sorted(((name, down, up) for name, (down, up) in names.items()), key=lambda r: -(r[1] + r[2]))
        return [row for row in rows if row[1] + row[2] >= 20 * 1024][:3]

    # --- слова ------------------------------------------------------------------------------------------

    def _row(self, event: Event, exe: str) -> dict:
        reasons = event.reasons or [Reason("game", 0)]
        first = reasons[0]
        told = facts(first)
        lines = []
        if event.blame.get("memory") and first.key in ("commit", "memory"):
            lines.append(tr("lag_who_memory", who=", ".join(f"{name} {size(amount)}" for name, amount in
                                                            event.blame["memory"])))
        if event.blame.get("traffic"):
            lines.append(tr("lag_who_traffic", who=", ".join(f"{name or tr('lag_itself')} {speed(down + up)}"
                                                             for name, down, up in event.blame["traffic"])))
        if exe in GTA and first.key in ("game", "traffic"):
            lines.append(tr("lag_gta_ground"))
        text = tr(f"lag_{first.key}_text", **told)
        if first.key == "traffic" and event.blame.get("traffic") and not event.blame["traffic"][0][0]:
            text = tr("lag_traffic_itself")
        return {"key": f"{event.at:.3f}{event.asked}", "at": event.at * 1000, "asked": event.asked,
                "icon_": ICONS[first.key], "tone": FINE if not event.reasons else BAD if first.weight >= 70 else SOSO,
                "title": tr(f"lag_{first.key}", **told), "text": text,
                "more": "\n".join(tr(f"lag_{r.key}", **facts(r)) for r in reasons[1:4]), "blame": "\n".join(lines),
                "fps": event.fps, "worst": event.worst}

    def _noted(self) -> None:
        if not self._safe.isActive():
            self._safe.start()
        self._show()

    def _past(self) -> list[Session]:
        """Прошлые игры. Идущая тоже бывает на диске, но здесь ей ещё рано."""
        now = self._stats.box.session
        return [game for game in list(self.history.rows) if now is None or game.started != now.started]

    def _shown(self) -> Session | None:
        """Чьи подвисания на экране: выбранной игры, идущей или самой свежей."""
        past = self._past()
        chosen = next((game for game in past if game.started == self._chosen), None)
        return chosen or self._stats.box.session or next(iter(past), None)

    def _show(self) -> None:
        shown = self._shown()
        self._events.reset([self._row(event, shown.exe) for event in list(shown.events)] if shown else [])
        self._sessions.reset([{**self._words(game), "open": game is shown} for game in self._past()])
        self.changed.emit()

    @staticmethod
    def _words(game: Session) -> dict:
        return {"key": str(game.started), "name": game.name, "at": game.started * 1000, "seconds": game.seconds,
                "fps": game.fps, "low": game.low, "freezes": game.freezes,
                "why": tr(f"lag_{game.reason}_short") if game.reason in ICONS else ""}

    def _get_shown(self) -> dict:
        """Чьи подвисания в списке. now: игра ещё идёт."""
        shown = self._shown()
        return {**self._words(shown), "now": shown is self._stats.box.session} if shown else {}

    def _last(self) -> dict:
        """Самая свежая из прошлых игр."""
        return next((self._words(game) for game in self._past()), {})

    def relabel(self) -> None:
        self._show()

    @Slot(str)
    def pick(self, key: str) -> None:
        """Открывает прошлую игру. Пустой ключ возвращает к идущей."""
        self._chosen = float(key or 0)
        self._show()

    @Slot(result=str)
    def report(self) -> str:
        """Всё о выбранной игре одним текстом: его можно вставить в чат тому, кто поможет разобраться."""
        game = self._shown()
        if game is None:
            return ""
        lines = [f"Nigimi {__version__}: {tr('game_tab_lag')}",
                 f"{game.name}, {time.strftime('%d.%m.%Y %H:%M', time.localtime(game.started))}, {span(game.seconds)}",
                 f"{round(game.fps) or '–'} FPS, 1%: {round(game.low) or '–'}, " + tr("lag_count", n=game.freezes),
                 ", ".join(part for part in (self._stats.cpuName, self._stats.gpuName,
                                             size(self._stats.ramTotal * GB) if self._stats.ramTotal else "") if part)]
        for event in game.events:
            row = self._row(event, game.exe)
            lines += ["", f"{time.strftime('%H:%M:%S', time.localtime(event.at))}  {row['title']}"]
            if event.worst > 0:
                lines.append("  " + tr("lag_froze", ms=round(event.worst)))
            if row["more"]:
                lines.append(f"  {tr('lag_also')} " + "; ".join(row["more"].split("\n")))
            lines += [f"  {line}" for line in row["blame"].split("\n") if line and line != tr("lag_gta_ground")]
            lines.append("  " + ", ".join(f"{tr(name)} {event.seen[key]}{unit}" for key, name, unit in SEEN
                                           if key in event.seen))
        return "\n".join(line.rstrip() for line in lines).strip()

    @Slot()
    def clearHistory(self) -> None:
        self.history.clear()
        self._show()

    def close(self) -> None:
        """Программа закрывается посреди игры: итог всё равно сохраняем."""
        self._later.stop()
        self._safe.stop()
        done = self._stats.box.end()
        if done:
            self.history.add(done)

    busy = Property(bool, lambda self: self._busy, notify=changed)
    playing = Property(bool, lambda self: self._stats.box.session is not None, notify=changed)
    events = Property(QObject, lambda self: self._events, constant=True)
    sessions = Property(QObject, lambda self: self._sessions, constant=True)
    shown = Property("QVariantMap", _get_shown, notify=changed)
    last = Property("QVariantMap", _last, notify=changed)
