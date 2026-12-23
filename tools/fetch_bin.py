"""Скачивает WinDivert, PresentMon и VB-CABLE с официальных страниц и сверяет контрольные суммы.

Чужие двоичные файлы в репозитории не лежат: сборка берёт их у авторов и останавливается,
если хоть один байт отличается от проверенного.
"""

from __future__ import annotations

import hashlib
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin"
WINDIVERT = "https://github.com/basil00/WinDivert/releases/download/v2.2.2/WinDivert-2.2.2-A.zip"
PRESENTMON = "https://github.com/GameTechDev/PresentMon/releases/download/v2.6.1/PresentMon-2.6.1-x64.exe"
CABLE = "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip"
HASHES = {
    "WinDivert.dll": "c1e060ee19444a259b2162f8af0f3fe8c4428a1c6f694dce20de194ac8d7d9a2",
    "WinDivert64.sys": "8da085332782708d8767bcace5327a6ec7283c17cfb85e40b03cd2323a90ddc2",
    "PresentMon.exe": "809c339627136cb618b1c702a330045614d90bed42a9a4c74f0d817d8142845a",
    "VBCABLE_Driver_Pack46.zip": "bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90",
}


def get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "nigimi-build"})
    with urllib.request.urlopen(request, timeout=120) as reply:
        return reply.read()


def save(name: str, data: bytes) -> None:
    found = hashlib.sha256(data).hexdigest()
    if found != HASHES[name]:
        raise SystemExit(f"{name}: контрольная сумма не совпала ({found})")
    (BIN / name).write_bytes(data)
    print(f"{name}: {len(data)} байт, сумма совпала")


def main() -> int:
    BIN.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(get(WINDIVERT))) as archive:
        for name in ("WinDivert.dll", "WinDivert64.sys"):
            save(name, archive.read(f"WinDivert-2.2.2-A/x64/{name}"))
    save("PresentMon.exe", get(PRESENTMON))
    save("VBCABLE_Driver_Pack46.zip", get(CABLE))  # автор разрешает раздавать его архив только целиком
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
