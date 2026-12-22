"""Подставная игра: окно без рамки во весь экран, которое всё время рисует. Запускается копией python.exe с именем игры."""

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView

app = QGuiApplication(sys.argv)
view = QQuickView()
view.setTitle("Подставная игра")
view.setFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
view.setSource(QUrl.fromLocalFile(str(Path(__file__).with_suffix(".qml"))))
view.setGeometry(app.primaryScreen().geometry())
view.show()
view.requestActivate()
app.exec()
