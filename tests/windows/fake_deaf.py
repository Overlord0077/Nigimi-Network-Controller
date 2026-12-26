"""Окно, которое просит Windows не разбирать чужие горячие клавиши, пока оно впереди. Так поступают некоторые игры."""

import ctypes
import sys
from pathlib import Path

from PySide6.QtGui import QGuiApplication, QRasterWindow

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from nigimi.system.hotkeys import _DEVICE

NO_HOTKEYS = 0x200
app = QGuiApplication(sys.argv)
window = QRasterWindow()
window.setTitle("Подставная игра")
window.resize(640, 360)
window.show()
keyboard = _DEVICE(1, 6, NO_HOTKEYS, None)
assert ctypes.windll.user32.RegisterRawInputDevices(ctypes.byref(keyboard), 1, ctypes.sizeof(_DEVICE))
print(int(window.winId()), flush=True)
app.exec()
