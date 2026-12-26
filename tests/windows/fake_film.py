"""Подставная игра для съёмки. По видео с ней видно, какой кадр когда был на экране и не разъехались ли картинка и звук.

Посередине двоичные часы, они идут шестьдесят раз в секунду. Под ними полоска, которая раз в две секунды вспыхивает
вместе с писком. Над ними цветные плитки, внизу мелкий текст. Сверху пусто: там Nigimi пишет свои сообщения.
Чужие горячие клавиши она Windows разбирать не даёт, как некоторые настоящие игры.
"""

import ctypes
import math
import struct
import sys
import tempfile
import time
import wave
import winsound
from pathlib import Path

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QRasterWindow

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from nigimi.system.hotkeys import _DEVICE

NO_HOTKEYS = 0x200
BITS = 20
COLORS = ("#ff0000", "#00ff00", "#0000ff", "#ffff00", "#00ffff", "#ff00ff", "#808080", "#ffffff")
BLACK, WHITE = QColor("black"), QColor("white")
BEEP = str(Path(tempfile.gettempdir(), "nigimi-beep.wav"))


class Game(QRasterWindow):
    def __init__(self) -> None:
        super().__init__()
        self.flash, self.next = False, 0.0

    def paintEvent(self, event) -> None:
        paint, wide, row = QPainter(self), self.width(), self.height() // 12
        now, cell = int(time.perf_counter() * 60), wide // BITS
        for bit in range(BITS):
            paint.fillRect(bit * cell, row * 5, cell, row, WHITE if now >> bit & 1 else BLACK)
        paint.fillRect(0, row * 6, wide, row, WHITE if self.flash else BLACK)
        if event.region().boundingRect().height() <= row * 2:
            return
        paint.fillRect(0, 0, wide, row * 3, QColor("#26324a"))
        for place, color in enumerate(COLORS):
            paint.fillRect(place * wide // 8, row * 3, wide // 8 + 1, row * 2, QColor(color))
        paint.fillRect(0, row * 7, wide, self.height() - row * 7, QColor("#1b2030"))
        paint.setPen(WHITE)
        for line, size in enumerate((11, 13, 16, 20, 26)):
            paint.setFont(QFont("Segoe UI", size))
            paint.drawText(24, row * 7 + 50 + line * 62, "Администратор выдал бан на 3 дня. Причина: ДМ, 26.12.2026 20:47")

    def tick(self) -> None:
        now = time.perf_counter()
        if now >= self.next:
            self.next, self.flash = now + 2, True
            winsound.PlaySound(BEEP, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        elif now >= self.next - 1.9:
            self.flash = False
        row = self.height() // 12
        self.update(QRect(0, row * 5, self.width(), row * 2))


with wave.open(BEEP, "wb") as file:
    file.setnchannels(1)
    file.setsampwidth(2)
    file.setframerate(48000)
    file.writeframes(b"".join(struct.pack("<h", int(20000 * math.sin(2 * math.pi * 1000 * i / 48000))) for i in range(4800)))
app = QGuiApplication(sys.argv)
game = Game()
game.setTitle("Подставная игра")
game.setFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
game.setGeometry(app.primaryScreen().geometry())
game.show()
game.requestActivate()
keyboard = _DEVICE(1, 6, NO_HOTKEYS, None)
ctypes.windll.user32.RegisterRawInputDevices(ctypes.byref(keyboard), 1, ctypes.sizeof(_DEVICE))
timer = QTimer()
timer.setTimerType(Qt.TimerType.PreciseTimer)
timer.timeout.connect(game.tick)
timer.start(8)
app.exec()
