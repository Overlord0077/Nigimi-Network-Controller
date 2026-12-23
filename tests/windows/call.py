"""Звонок понарошку: чужая программа открывает микрофон для связи, как Discord, и держит его, пока её не попросят закончить."""

import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parent)]

from ears import Ears

from nigimi.sound import com

with com.apartment():
    ears = Ears(sys.argv[1], talk=True)
    print("on", flush=True)
    sys.stdin.read()
    ears.close()
