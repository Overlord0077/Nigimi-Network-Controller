"""Делает из вариативных шрифтов обычные начертания: так они одинаково работают на любой Windows."""
import pathlib
import sys

from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

SRC = pathlib.Path(sys.argv[1])
OUT = pathlib.Path(__file__).resolve().parent.parent / "nigimi" / "ui" / "fonts"
JOBS = [
    ("tektur_Tektur.ttf", "Tektur", {"wdth": 100}, {"Medium": 500, "SemiBold": 600, "Bold": 700}),
    ("onest_Onest.ttf", "Onest", {}, {"Regular": 400, "Medium": 500, "SemiBold": 600, "Bold": 700}),
]
for file, family, fixed, weights in JOBS:
    for style, wght in weights.items():
        font = TTFont(SRC / file)
        inst = instancer.instantiateVariableFont(font, {**fixed, "wght": wght}, updateFontNames=True)
        out = OUT / f"{family}-{style}.ttf"
        inst.save(out)
        print(out.name, out.stat().st_size, sorted({f.FeatureTag for f in inst["GSUB"].table.FeatureList.FeatureRecord}) if "GSUB" in inst else "")
