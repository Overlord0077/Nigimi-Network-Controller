"""Печатает снимки экрана в журнал сборки (base64), чтобы посмотреть их без скачивания архива."""

import base64
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

for path in sorted(Path(sys.argv[1]).glob("*.png")):
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    QImage(str(path)).save(buffer, "JPG", 78)
    text = base64.b64encode(bytes(buffer.data())).decode()
    print(f"SHOT {path.stem}")
    for start in range(0, len(text), 4000):
        print("DATA", text[start:start + 4000])
