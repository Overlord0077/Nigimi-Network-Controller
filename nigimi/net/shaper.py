"""Ограничение скорости: чистая логика без Windows, поэтому её можно проверить тестами.

Скорость у программы одна, а очередь у каждого соединения своя. Соединения отдают пакеты
по кругу, поэтому большая загрузка не держит страницы и голос той же программы.

Лимит часто включают посреди загрузки, когда сервер шлёт в разы быстрее. Если лишнее
выбросить, загрузка замирает на секунды и скорость проваливается. Поэтому лишнее ждёт
в очереди. Но и очередь на много секунд вредна: повтор потерянного по дороге пакета встаёт
в её конец, и всё это время программа не получает ничего. Поэтому серверу TCP мы сообщаем,
что места у нас на полсекунды загрузки: в своих ответах уменьшаем окно. Где так нельзя
(QUIC и соединения, о которых Windows не рассказала), иногда теряем один пакет: это намёк
сбавить.
"""

from __future__ import annotations

from collections import deque
from typing import Any

SEND, WAIT, DROP = "send", "wait", "drop"
TURN = 3000  # столько байт соединение отдаёт за один круг
FEW = 24_000  # когда в очереди меньше, терять пакеты нельзя: связь замрёт до повтора
LONG = 0.5  # в очереди длиннее, секунд, намёк вреден: повтор встанет в её конец, и загрузка замрёт
AHEAD = 0.5  # на столько секунд загрузки вперёд сервер может прислать. Меньше нельзя: дальние серверы не успеют
LEAST = 6000  # самое маленькое окно: четыре пакета


class _Line:
    """Очередь одного соединения."""

    __slots__ = ("key", "queue", "size", "turn", "calm", "tame")

    def __init__(self, key: Any) -> None:
        self.key = key
        self.queue: deque[tuple[float, int, Any]] = deque()  # когда пришёл, размер, пакет
        self.size = 0
        self.turn = TURN
        self.calm = 0.0  # раньше этого времени намёк не нужен
        self.tame = False  # окно уже уменьшено, намёки не нужны совсем


class Lane:
    """Одно направление одной программы."""

    __slots__ = ("rate", "patience", "credit", "room", "queued", "passed", "dropped", "_next", "_lines", "_order")

    def __init__(self, rate: float, patience: float = 0.2, credit: float = 0.04, room: int = 24 << 20):
        if rate <= 0:
            raise ValueError("скорость должна быть больше нуля")
        self.rate = float(rate)
        self.patience = patience  # очередь короче этого, секунд, никому не мешает
        self.credit = credit
        self.room = room
        self.queued = 0
        self.passed = 0
        self.dropped = 0
        self._next = 0.0  # когда уходит следующий пакет
        self._lines: dict[Any, _Line] = {}
        self._order: deque[_Line] = deque()

    def offer(self, now: float, size: int, item: Any, key: Any = None, patient: bool = True, tame: bool = False) -> str:
        """key: соединение, patient: умеет ли отправитель сбавлять сам, tame: лишнего он и так не пришлёт."""
        if not self.queued:
            free = max(self._next, now - self.credit)
            if free <= now:
                self._next = free + size / self.rate
                self.passed += size
                return SEND
        line = self._lines.get(key)
        if line is None:
            line = self._lines[key] = _Line(key)
            self._order.appendleft(line)  # новое соединение вперёд: чаще всего это что-то короткое
        if self.queued + size > self.room or (not patient and line.size > max(FEW, 0.6 * self.rate)):
            self.dropped += size
            return DROP
        line.tame = tame
        line.queue.append((now, size, item))
        line.size += size
        self.queued += size
        return WAIT

    def due(self, now: float) -> list[Any]:
        """Пакеты, которым пора уходить."""
        out = []
        while self.queued and self._next <= now:
            line = self._turn()
            came, size, item = line.queue.popleft()
            line.size -= size
            self.queued -= size
            wait = now - came
            long = max(LONG * self.rate / len(self._order), 3 * FEW)
            if not line.tame and wait > self.patience and FEW <= line.size <= long and now >= line.calm:
                line.calm = now + wait + 0.1  # до следующего намёка сервер должен успеть ответить на этот
                self.dropped += size
                continue
            line.turn -= size
            self._next += size / self.rate
            self.passed += size
            out.append(item)
        return out

    def _turn(self) -> _Line:
        """Соединение, чья очередь отдавать пакет. Зовём, только когда очередь не пустая."""
        order = self._order
        while True:
            line = order[0]
            if not line.size:
                order.popleft()
                del self._lines[line.key]
            elif line.turn <= 0:
                line.turn += TURN
                order.rotate(-1)
            else:
                return line

    def window(self) -> int:
        """Сколько байт одному соединению стоит держать в пути. Остальное только удлинит очередь."""
        return max(LEAST, int(AHEAD * self.rate / max(1, len(self._order))))

    def next_time(self) -> float | None:
        return self._next if self.queued else None

    def flush(self) -> list[Any]:
        """Отдаёт всю очередь: лимит сняли, задерживать больше незачем."""
        out = [item for line in self._order for _, _, item in line.queue]
        self.passed += self.queued
        self._lines.clear()
        self._order.clear()
        self.queued = 0
        self._next = 0.0
        return out

    def set_rate(self, rate: float) -> None:
        if rate <= 0:
            raise ValueError("скорость должна быть больше нуля")
        self.rate = float(rate)


# --- фильтр для драйвера -------------------------------------------------------------

Span = tuple[str, str, int, int]  # направление, протокол, первый порт, последний порт


def spans(direction: str, proto: str, ports: set[int]) -> list[Span]:
    """Сжимает порты в диапазоны: подряд идущие занимают в фильтре два условия вместо многих."""
    out: list[Span] = []
    for port in sorted(ports):
        if out and out[-1][3] == port - 1:
            out[-1] = (direction, proto, out[-1][2], port)
        else:
            out.append((direction, proto, port, port))
    return out


def cost(span: Span) -> int:
    return 1 if span[2] == span[3] else 2


def chunks(items: list[Span], budget: int = 200) -> list[list[Span]]:
    """Делит условия на части: в один фильтр WinDivert помещается не больше 256."""
    out: list[list[Span]] = []
    current: list[Span] = []
    used = 0
    for item in items:
        price = cost(item)
        if current and used + price > budget:
            out.append(current)
            current, used = [], 0
        current.append(item)
        used += price
    if current:
        out.append(current)
    return out


def filter_text(items: list[Span]) -> str:
    """Собирает строку фильтра: захватываем только порты ограниченных программ, игру не трогаем."""
    groups: dict[tuple[str, str], list[str]] = {}
    for direction, proto, lo, hi in items:
        field = f"{proto}.{'DstPort' if direction == 'in' else 'SrcPort'}"
        test = f"{field} == {lo}" if lo == hi else f"({field} >= {lo} and {field} <= {hi})"
        groups.setdefault((direction, proto), []).append(test)
    parts = []
    for (direction, proto), tests in groups.items():
        side = "inbound" if direction == "in" else "outbound"
        parts.append(f"({side} and {proto} and ({' or '.join(tests)}))")
    if not parts:
        return "false"
    return f"!loopback and ({' or '.join(parts)})"


# --- разбор пакетов ------------------------------------------------------------------

SYN = 0x02  # знакомство: окно в нём ещё без сдвига
QUIC = (443).to_bytes(2, "big")  # на этом порту работают браузеры и видео


def packet_length(buf, offset: int, end: int) -> int:
    """Длина IP-пакета, который начинается с offset. 0, если там не IP."""
    version = buf[offset] >> 4
    if version == 4 and end - offset >= 20:
        size = (buf[offset + 2] << 8) | buf[offset + 3]
    elif version == 6 and end - offset >= 40:
        size = 40 + ((buf[offset + 4] << 8) | buf[offset + 5])
    else:
        return 0
    return size if 0 < size <= end - offset else 0


def about(buf, offset: int, outbound: bool) -> tuple[tuple[str, int], bytes, bool, int] | None:
    """Что за пакет: (протокол, локальный порт), соединение, умеет ли отправитель сбавлять, где заголовок TCP или UDP.

    Соединение в обе стороны называется одинаково: наш адрес, чужой, наш порт, чужой.

    None для всего, что не TCP и не UDP.
    """
    version = buf[offset] >> 4
    if version == 4:
        proto = buf[offset + 9]
        head = (buf[offset] & 0x0F) * 4
        first, second = bytes(buf[offset + 12:offset + 16]), bytes(buf[offset + 16:offset + 20])
    elif version == 6:
        proto = buf[offset + 6]
        head = 40
        first, second = bytes(buf[offset + 8:offset + 24]), bytes(buf[offset + 24:offset + 40])
        hops = 0
        while proto in (0, 43, 44, 60) and hops < 6:  # расширения IPv6
            nxt = buf[offset + head]
            head += 8 if proto == 44 else (buf[offset + head + 1] + 1) * 8
            proto = nxt
            hops += 1
    else:
        return None
    if proto not in (6, 17):
        return None
    at = offset + head
    source, target = bytes(buf[at:at + 2]), bytes(buf[at + 2:at + 4])
    if not outbound:
        first, second, source, target = second, first, target, source
    key, mine = first + second + source + target, int.from_bytes(source, "big")
    if proto == 6:
        return ("tcp", mine), key, True, head
    return ("udp", mine), key, target == QUIC, head


def narrow(packet: bytes, head: int, scale: int, room: int) -> bytes | None:
    """Наш пакет TCP, в котором окно не больше room байт. None, если менять нечего.

    scale: на сколько разрядов сдвинуто окно, об этом стороны договорились, когда знакомились.
    """
    at = head + 14
    fits = max(1, room >> scale)
    if packet[head + 13] & SYN or int.from_bytes(packet[at:at + 2], "big") <= fits:
        return None
    return packet[:at] + fits.to_bytes(2, "big") + packet[at + 2:]
