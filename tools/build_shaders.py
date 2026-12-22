"""Собирает шейдеры в формат Qt (.qsb).

Нужен полный PySide6 (в нём лежит qsb); самой программе он не требуется.
Запуск: python tools/build_shaders.py [путь к qsb]
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent / "nigimi" / "ui" / "shaders"


def find_qsb() -> str:
    if len(sys.argv) > 1:
        return sys.argv[1]
    import PySide6

    base = pathlib.Path(PySide6.__file__).parent
    for name in ("qsb.exe", "qsb"):
        if (base / name).exists():
            return str(base / name)
    raise SystemExit("qsb не найден: поставь полный пакет PySide6")


def main() -> None:
    qsb = find_qsb()
    for src in sorted(ROOT.glob("*.frag")):
        out = src.with_suffix(".frag.qsb")
        subprocess.run(
            [qsb, "--glsl", "100 es,120,150", "--hlsl", "50", "--msl", "12", "-o", str(out), str(src)],
            check=True,
        )
        print(f"{src.name} -> {out.name} ({out.stat().st_size} байт)")


if __name__ == "__main__":
    main()
