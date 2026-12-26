"""Переводы: в каждом языке те же строки и те же подстановки, а код и окно не просят несуществующих."""

import ast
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


def test_built_names_exist(monkeypatch):
    """Строки, имена которых складываются из частей."""
    from nigimi.net import adapter, dns, route
    from nigimi.pc import facts, score
    from nigimi.system import blackbox, cleanup, profiles, tools, tweaks
    from nigimi.system.gamemode import GameMode
    from nigimi.ui.bridge import app, check, overlay, rating, sounds
    from nigimi.ui.bridge import profiles as words

    monkeypatch.setattr(cleanup.games, "steam_root", lambda: "")
    wanted = [f"tw_{t.key}{tail}" for t in tweaks.TWEAKS for tail in ("", "_text")]
    wanted += [f"group_{g}" for g in ("all", *tweaks.GROUPS)]
    wanted += [f"tool_{t.key}{tail}" for t in tools.TOOLS for tail in ("", "_text")]
    wanted += [f"tool_{t.key}_ask" for t in tools.TOOLS if t.danger]
    wanted += [f"clean_{i.key}{tail}" for i in cleanup.items() for tail in ("", "_text")]
    wanted += [f"dns_{s.key}_text" for s in dns.SERVERS] + ["dns_auto_text"]
    wanted += [f"step_{s}{tail}" for s in GameMode.STEPS for tail in ("", "_text")]
    wanted += [f"bench_{v}" for v in ("better", "worse", "same", "none")]
    looks = (ROOT / "ui/qml/components/Theme.qml").read_text(encoding="utf-8")
    for kind, names in (("theme", "names"), ("back", "backdrops")):
        wanted += [f"{kind}_{name}" for name in re.findall(r'"(\w+)"', re.search(rf"var {names}: \[(.+)\]", looks)[1])]
    wanted += [f"snd_sort_{way}" for way in sounds.SORTS]
    wanted += [f"src_{s}" for s in ("steam", "epic", "gog", "riot", "custom", "known")]
    wanted += [f"nav_{page}" for page in app.PAGES]
    wanted += [f"game_{part}_{tab}" for part in ("tab", "text") for tab in ("mode", "lag", "lists")]
    wanted += [f"files_{part}_{tab}" for part in ("tab", "text") for tab in ("clean", "disk", "games")]
    wanted += [f"files_locked_{why}" for why in ("system", "game", "home")]
    causes = re.findall(r'\badd\("(\w+)"', Path(blackbox.__file__).read_text(encoding="utf-8")) + ["game"]
    wanted += [f"lag_{key}{tail}" for key in causes for tail in ("", "_text", "_short")]
    wanted += [f"link_{where}{tail}" for where in (route.HOME, route.PROVIDER, route.FAR, route.GOOD, route.SILENT, "wifi",
                                                   "vpn") for tail in ("", "_text")]
    wanted += [f"link_by_{kind}" for kind in (adapter.CABLE, adapter.WIFI, adapter.VPN, adapter.MOBILE, adapter.OTHER)]
    wanted += [f"strip_item_{key}" for key in overlay.ITEMS] + [f"strip_fps_{way}" for way in ("game", "screen", "both")]
    wanted += [f"spot_{spot}" for spot in overlay.SPOTS] + [f"mini_when_{when}" for when in overlay.WHEN]
    wanted += [f"pf_{row.key}{tail}" for p in profiles.PROFILES for row in p.rows for tail in ("", "_text")]
    wanted += [name for names in words.LEVELS.values() for name in names]
    wanted += [f"pf_level_{level}{tail}" for level in (profiles.AUTO, *profiles.GTA.levels) for tail in ("", "_text")]
    wanted += ["pf_level_own"] + [f"pf_part_{part}" for part in words.PARTS.values()]
    judge = Path(score.__file__).read_text(encoding="utf-8")
    for block in judge.split("\ndef "):
        for part in re.findall(r'Part\("(\w+)"', block):
            wanted += [f"pc_note_{part}_{note}" for note in re.findall(r'Note\("(\w+)"', block)]
            wanted += [f"pc_{part}", f"pc_about_{part}", f"pc_blind_{part}"]
            wanted += [f"pc_share_{part}"] if "part.share" in block else []
    for lines in re.findall(r"part\.lines(?:\.append\(| \+= \[)(.+)", judge):
        wanted += [f"pc_line_{name}" for name in re.findall(r'\("(\w+)", ', lines)]
    wanted += [f"pc_do_{key}{tail}" for key in re.findall(r'offer\("(\w+)"', judge) for tail in ("", "_text")]
    wanted += [f"pc_can_{key}{tail}" for key in score.NEEDS for tail in ("", "_text")] + [f"pc_can_is_{how}" for how in score.EASY]
    wanted += [f"pc_lack_{what}" for steps in score.NEEDS.values() for step in steps for what in step]
    wanted += [f"pc_rank_{name}" for name in score.RANKS] + [f"pc_{kind}_{name}" for _, name in rating.LEVELS for kind in ("sum", "level")]
    asked = re.findall(r'\bstep\("(\w+)"\)', Path(facts.__file__).read_text(encoding="utf-8"))
    wanted += [f"pc_stage_{stage}" for stage in (*asked, "one", "all", "memory", "drives")]
    wanted += [f"pc_is_{word}" for word in rating.WORDS] + ["pc_balance_gpu", "pc_balance_cpu"]
    wanted += [f"chk_{key}" for key in check.ICONS]
    wanted += [f"chk_{key}_text" for key in check.ICONS if not key.endswith("_ok")]
    wanted += [f"chk_do_{kind}" for kind in ("page", "profile", "url", "tweak", "open", "run")]
    assert [key for key in wanted if key not in RU] == []


def test_every_finding_has_an_icon():
    from nigimi.system import checkup
    from nigimi.ui.bridge import check

    keys = set(re.findall(r'Finding\("(\w+)"', Path(checkup.__file__).read_text(encoding="utf-8")))
    assert keys == set(check.ICONS)


def given_in_python(text: str) -> list[tuple[str, set[str]]]:
    """Вызовы tr("ключ", поле=...) и какие поля в них переданы."""
    out = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and node.args \
                and isinstance(node.args[0], ast.Constant) and all(word.arg for word in node.keywords):
            out.append((node.args[0].value, {word.arg for word in node.keywords}))
    return out


def given_in_qml(text: str) -> list[tuple[str, set[str]]]:
    """То же для Tr.f("ключ", { поле: ... }): смотрим только на верхний уровень скобок."""
    out = []
    for call in re.finditer(r'Tr\.f\("(\w+)", \{', text):
        depth, flat = 1, ""
        for letter in text[call.end():]:
            depth += (letter in "{([") - (letter in "})]")
            if not depth:
                break
            flat += letter if depth == 1 else ""
        out.append((call[1], set(re.findall(r"(?:^|,)\s*(\w+):", flat))))
    return out + [(key, set()) for key in re.findall(r"\bTr\.s\.(\w+)", text)]


def test_given_values_match_the_text():
    """Окно и код передают каждой строке все её подстановки, иначе на экране останется «{n}»."""
    wrong = []
    for path in [*ROOT.rglob("*.qml"), *ROOT.rglob("*.py")]:
        text = path.read_text(encoding="utf-8")
        for key, given in (given_in_qml if path.suffix == ".qml" else given_in_python)(text):
            if set(fields(RU.get(key, ""))) - given:
                wrong.append((path.name, key, sorted(given), fields(RU[key])))
    assert wrong == []


def test_nothing_is_forgotten():
    """Лишних строк, которые никто не показывает, быть не должно."""
    code = "\n".join(p.read_text(encoding="utf-8") for ext in ("*.qml", "*.py") for p in ROOT.rglob(ext))
    built = ("tw_", "group_", "tool_", "clean_", "dns_", "step_", "bench_", "theme_", "back_", "src_", "nav_", "tray_", "key_",
             "lag_", "link_", "strip_", "spot_", "chk_", "pf_", "lv_", "files_", "game_t", "snd_sort_", "pc_", "vid_")
    lost = [key for key in RU if key not in code and not key.startswith(built)]
    assert lost == []
