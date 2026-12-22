"""Переводы: в каждом языке те же строки и те же подстановки, а код и окно не просят несуществующих."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent / "nigimi"
TABLES = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in (ROOT / "lang").glob("*.json")}
RU = TABLES["ru"]


def fields(text: str) -> list[str]:
    return sorted(re.findall(r"\{(\w+)\}", text))


@pytest.mark.parametrize("code", sorted(TABLES))
def test_same_keys_and_fields(code):
    table = TABLES[code]
    assert sorted(set(RU) - set(table)) == []
    assert sorted(set(table) - set(RU)) == []
    assert [key for key in RU if fields(RU[key]) != fields(table[key])] == []


def test_every_used_string_exists():
    used = set()
    for path in ROOT.rglob("*.qml"):
        text = path.read_text(encoding="utf-8")
        used |= set(re.findall(r"\bTr\.s\.(\w+)", text)) | set(re.findall(r'\bTr\.f\("(\w+)"\s*,', text))
    for path in ROOT.rglob("*.py"):
        used |= set(re.findall(r'\btr\("(\w+)"', path.read_text(encoding="utf-8")))
    assert sorted(used - set(RU)) == []


def test_built_names_exist():
    """Строки, имена которых складываются из частей."""
    from nigimi.net import dns
    from nigimi.system import cleanup, tools, tweaks
    from nigimi.system.gamemode import GameMode

    wanted = [f"tw_{t.key}{tail}" for t in tweaks.TWEAKS for tail in ("", "_text")]
    wanted += [f"group_{g}" for g in ("all", *tweaks.GROUPS)]
    wanted += [f"tool_{t.key}{tail}" for t in tools.TOOLS for tail in ("", "_text")]
    wanted += [f"tool_{t.key}_ask" for t in tools.TOOLS if t.danger]
    wanted += [f"clean_{i.key}{tail}" for i in cleanup.items() for tail in ("", "_text")]
    wanted += [f"dns_{s.key}_text" for s in dns.SERVERS] + ["dns_auto_text"]
    wanted += [f"step_{s}{tail}" for s in GameMode.STEPS for tail in ("", "_text")]
    wanted += [f"bench_{v}" for v in ("better", "worse", "same", "none")]
    wanted += [f"theme_{t}" for t in ("arcane", "tomb", "sakura", "emerald", "crimson")]
    wanted += [f"src_{s}" for s in ("steam", "epic", "gog", "riot", "custom", "known")]
    assert [key for key in wanted if key not in RU] == []


def test_nothing_is_forgotten():
    """Лишних строк, которые никто не показывает, быть не должно."""
    code = "\n".join(p.read_text(encoding="utf-8") for ext in ("*.qml", "*.py") for p in ROOT.rglob(ext))
    built = ("tw_", "group_", "tool_", "clean_", "dns_", "step_", "bench_", "theme_", "src_", "nav_", "tray_", "key_")
    lost = [key for key in RU if key not in code and not key.startswith(built)]
    assert lost == []
