"""Чужая программа с обычными правами, как проводник: из её окна вытаскивают файлы.

Аргументы: окно Нигими и пути файлов. Первой строкой пишет, пустила ли Windows обычное сообщение в то окно.
"""

import ctypes
import sys

from PySide6.QtCore import QMimeData, Qt, QUrl
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QApplication, QWidget


class Source(QWidget):
    def mousePressEvent(self, _event):
        files = QMimeData()
        files.setUrls([QUrl.fromLocalFile(path) for path in sys.argv[2:]])
        drag = QDrag(self)
        drag.setMimeData(files)
        drag.exec(Qt.DropAction.CopyAction)


user32 = ctypes.WinDLL("user32", use_last_error=True)
passed = user32.PostMessageW(ctypes.c_void_p(int(sys.argv[1])), 0x0400 + 77, None, None)
print("пустила" if passed else ctypes.get_last_error(), flush=True)
app = QApplication([])
source = Source()
source.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
source.setGeometry(0, 0, 120, 120)
source.show()
app.exec()
