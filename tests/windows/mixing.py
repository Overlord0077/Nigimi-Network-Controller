"""Живая проба ползунков звука: здесь мы за саму Nigimi. Играет её музыка, а камера пишет ещё игру и рабочий стол.

Запускает её test_cam.py: mixing.py <папка> <PID игры>. Последней строкой печатает, на какой секунде видео что подвинули.
"""

import array
import itertools
import json
import math
import sys
import threading
import time
import wave
import winsound
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from nigimi.video.camera import PARTS, Camera, Plan

NOTES = {"music": 500, "game": 1000, "desk": 2000, "nigimi": 3000}  # у каждого звука своя нота, по ней его и узнаём
TURNS = [{}, {"desk": 0}, {"game": 0}, {"music": 0}, {"game": 0.5, "music": 2}]  # где стоят ползунки, остальные на 1
LEVEL = 4000


def note_file(folder: Path, name: str) -> str:
    """Ровная нота на секунду, её крутят по кругу."""
    path = folder / f"{name}.wav"
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, 48000, 0, "NONE", ""))
        wave_of = (int(LEVEL * math.sin(2 * math.pi * NOTES[name] * n / 48000)) for n in range(48000))
        file.writeframes(array.array("h", wave_of).tobytes())
    return str(path)


class Song:
    """Музыка Nigimi: проигрыватель отдаёт её камере кусками, немного заранее."""

    def __init__(self, camera: Camera) -> None:
        self.camera, self.on = camera, True
        self.thread = threading.Thread(target=self.play, daemon=True)
        self.thread.start()

    def play(self) -> None:
        rate, piece = 44100, 8820
        began = time.perf_counter() + 0.3
        for number in itertools.count():
            start = began + number * piece / rate
            while self.on and start - time.perf_counter() > 1.4:
                time.sleep(0.05)
            if not self.on:
                return
            data = array.array("h")
            for n in range(number * piece, (number + 1) * piece):
                data.extend([int(LEVEL * math.sin(2 * math.pi * NOTES["music"] * n / rate))] * 2)
            self.camera.sing(start - time.perf_counter(), rate, 2, 1.0, data.tobytes())

    def stop(self) -> None:
        self.on = False
        self.thread.join()


def main(folder: Path, game: int) -> list[float]:
    words: dict[str, str] = {}

    def wait_for(what: str) -> None:
        until = time.monotonic() + 20
        while what not in words and time.monotonic() < until:
            time.sleep(0.02)
        assert what in words, words

    winsound.PlaySound(note_file(folder, "nigimi"), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
    camera = Camera(Plan(screen=r"\\.\DISPLAY1", height=360, fps=20, rate=1000, program=game, clean=False),
                    lambda what, rest, _data: words.__setitem__(what, rest))
    camera.open()
    try:
        wait_for("ready")
        song = Song(camera)
        time.sleep(1.5)
        camera.start(str(folder / "звук.mp4"))
        wait_for("filming")
        began, marks = time.perf_counter(), []
        for turn in TURNS:
            for part in PARTS[:3]:
                camera.level(part, turn.get(part, 1.0))
            marks.append(time.perf_counter() - began)
            time.sleep(2)
        camera.stop()
        wait_for("done")
        song.stop()
    finally:
        camera.close()
    return marks


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1]), int(sys.argv[2]))))
