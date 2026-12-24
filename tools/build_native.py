"""Собирает из папки native две маленькие программы: nigimi_voice чистит голос для саундпада,
nigimi_bench измеряет процессор, память и диски для оценки компьютера.

Нужен компилятор Visual Studio, на машинах GitHub он уже стоит. Исходники RNNoise берутся
с официальной страницы и сверяются с контрольной суммой.
"""

from __future__ import annotations

import hashlib
import io
import re
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

from fetch_bin import BIN, get

from nigimi import __version__

NATIVE = ROOT / "native"
RNNOISE = "https://github.com/xiph/rnnoise/releases/download/v0.2/rnnoise-0.2.tar.gz"
SUM = "90fce4b00b9ff24c08dbfe31b82ffd43bae383d85c5535676d28b0a2b11c0d37"
PARTS = ("denoise", "rnn", "pitch", "kiss_fft", "celt_lpc", "nnet", "nnet_default", "parse_lpcnet_weights", "rnnoise_data",
         "rnnoise_tables")
WHERE = r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"


def rnnoise(folder: Path) -> Path:
    data = get(RNNOISE)
    found = hashlib.sha256(data).hexdigest()
    if found != SUM:
        raise SystemExit(f"RNNoise: контрольная сумма не совпала ({found})")
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(folder, filter="data")
    return folder / "rnnoise-0.2"


def build(name: str, title: str, files: list[Path], libs: str, flags: str = "") -> int:
    folder = ROOT / "build" / name
    folder.mkdir(parents=True, exist_ok=True)
    studio = subprocess.run([WHERE, "-latest", "-products", "*", "-property", "installationPath"], capture_output=True,
                            text=True, check=True).stdout.strip()
    numbers = ([*re.findall(r"\d+", __version__), "0", "0", "0"])[:4]
    words = {"TEXT": __version__, "NAME": name, "TITLE": title}
    defines = f'/dNUMBERS={",".join(numbers)} ' + " ".join(f'"/d{key}=\\"{value}\\""' for key, value in words.items())
    steps = [
        f'call "{studio}\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul',
        f'rc /nologo {defines} /fo about.res "{NATIVE / "native.rc"}"',
        # /MT: всё нужное внутри, ставить людям Visual C++ не придётся
        f"cl /nologo /utf-8 /O2 /MT /MP /GS /guard:cf /W3 /D_CRT_SECURE_NO_WARNINGS {flags} "
        + " ".join(f'"{one}"' for one in files) + f' about.res {libs} /Fe:"{BIN / name}.exe"'
        " /link /SUBSYSTEM:WINDOWS /ENTRY:wmainCRTStartup /guard:cf /DYNAMICBASE /NXCOMPAT",
    ]
    (folder / "build.cmd").write_text(
        "@echo off\r\nchcp 65001 >nul\r\n" + "\r\n".join(f"{step} || exit /b 1" for step in steps) + "\r\n",
        encoding="utf-8", newline="")
    code = subprocess.run(["cmd", "/c", "build.cmd"], cwd=folder, check=False).returncode
    if not code:
        print(f"{name}.exe: {(BIN / f'{name}.exe').stat().st_size} байт")
    return code


def main() -> int:
    BIN.mkdir(exist_ok=True)
    folder = ROOT / "build" / "rnnoise"
    folder.mkdir(parents=True, exist_ok=True)
    library = rnnoise(folder)
    # __SSE2__: на 64 битах он есть у всех
    return build("nigimi_voice", "Nigimi voice",
                 [NATIVE / "voice.c", NATIVE / "clean.c", *(library / "src" / f"{part}.c" for part in PARTS)],
                 "ole32.lib avrt.lib user32.lib",
                 f'/wd4244 /wd4305 /D__SSE2__ /I "{library / "include"}" /I "{library / "src"}"') \
        or build("nigimi_bench", "Nigimi bench", [NATIVE / "bench.c", NATIVE / "work.c"], "kernel32.lib")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
