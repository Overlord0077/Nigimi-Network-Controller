"""Режимы съёмки: сколько тратить на картинку, чтобы её было видно, а файл весил поменьше."""

from __future__ import annotations

from dataclasses import dataclass

NORMAL, PROOF = MODES = ("normal", "proof")
HEIGHTS = (0, 2160, 1440, 1080, 720, 480)  # 0: как на экране
RATES = (30, 60, 120)
FULL_HD = 1920 * 1080


@dataclass(frozen=True)
class Look:
    """Качество. calm: насколько чётким должен выйти кадр (QP, меньше значит чётче). Чётче камера не сжимает,
    поэтому спокойная сцена весит мало. rate: килобит в секунду, больше которых не тратим, даже когда всё летит."""

    rate: int
    calm: int
    tone: int


# «Обычное»: столько нужно картинке 1080p при 60 кадрах, для других размеров пересчитываем
QUALITIES = {"light": Look(8_000, 26, 128), "good": Look(16_000, 23, 160), "high": Look(30_000, 20, 192),
             "best": Look(50_000, 17, 192)}
# «Откат»: высота картинки и качество уже подобраны друг к другу
PROOFS = {"small": (480, Look(2_200, 27, 96)), "middle": (720, Look(4_500, 27, 96)), "clear": (1080, Look(7_500, 27, 128))}


@dataclass(frozen=True)
class Shot:
    """Всё, что нужно камере знать о картинке и её весе."""

    height: int
    fps: int
    rate: int
    calm: int
    tone: int

    @property
    def minute(self) -> int:
        """Байт в минуте, больше которых файл не весит."""
        return (self.rate + self.tone) * 1000 // 8 * 60


def size_of(height: int, screen: tuple[int, int]) -> tuple[int, int]:
    """Ширина и высота видео: не больше экрана и с его пропорциями."""
    wide, tall = screen
    if height and height < tall:
        wide, tall = wide * height // tall, height
    return wide, tall


def _even(rate: float) -> int:
    return round(rate / 100) * 100


def normal(height: int, fps: int, quality: str, screen: tuple[int, int]) -> Shot:
    """Человек выбрал всё сам. Мелкой и крупной картинке нужно разное: вчетверо больше точек, а битрейта втрое больше."""
    look = QUALITIES.get(quality, QUALITIES["good"])
    wide, tall = size_of(height, screen)
    share = (wide * tall / FULL_HD) ** 0.75 * (fps / 60) ** 0.6
    return Shot(height, fps, max(1000, _even(look.rate * share)), look.calm, look.tone)


def proof(kind: str, screen: tuple[int, int]) -> Shot:
    height, look = PROOFS.get(kind, PROOFS["middle"])
    share = min(1.0, (screen[1] / height) ** 1.5)
    return Shot(height, 60, _even(look.rate * share), look.calm, look.tone)
