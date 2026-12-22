"""Рисует значок программы и картинки установщика: python tools/make_icon.py build

Файл .ico собираем сами: внутри обычные PNG разных размеров, Windows такое понимает с Vista.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QRadialGradient  # noqa: E402

from nigimi.ui import mark  # noqa: E402

SIDES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def png(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def ico(images: dict[int, bytes]) -> bytes:
    head = struct.pack("<HHH", 0, 1, len(images))
    offset = len(head) + 16 * len(images)
    table, body = b"", b""
    for side, data in images.items():
        table += struct.pack("<BBBBHHII", side % 256, side % 256, 0, 0, 1, 32, len(data), offset + len(body))
        body += data
    return head + table + body


def banner(width: int, height: int, side: int, y: float) -> QImage:
    """Тёмный фон с неоновым сиянием и знаком."""
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#06070d"))
    painter = QPainter(image)
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    base = QLinearGradient(0, 0, width, height)
    base.setColorAt(0, QColor("#0a1020"))
    base.setColorAt(1, QColor("#0d0716"))
    painter.fillRect(image.rect(), base)
    for x, color in ((0.30, "#1fe0ff"), (0.72, "#8b5cff")):
        glow = QRadialGradient(width * x, height * y, width * 0.75)
        tint = QColor(color)
        tint.setAlphaF(0.34)
        glow.setColorAt(0, tint)
        glow.setColorAt(1, Qt.GlobalColor.transparent)
        painter.fillRect(image.rect(), glow)
    sign = mark.full(side * 2, plate=False)
    painter.drawImage(QRectF((width - side) / 2, height * y - side / 2, side, side), sign)
    painter.end()
    return image


def main() -> None:
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else "build")
    folder.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication(["make_icon", "-platform", "offscreen"])
    (folder / "nigimi.ico").write_bytes(ico({side: png(mark.full(side)) for side in SIDES}))
    for scale in (100, 150, 200):
        k = scale / 100
        banner(round(164 * k), round(314 * k), round(124 * k), 0.42).save(str(folder / f"wizard-{scale}.png"))
        banner(round(55 * k), round(55 * k), round(50 * k), 0.5).save(str(folder / f"small-{scale}.png"))
    print("готово:", ", ".join(sorted(p.name for p in folder.glob("*.ico")) + sorted(p.name for p in folder.glob("*.png"))))
    del app


if __name__ == "__main__":
    main()
