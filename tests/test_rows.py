"""Страница просит у списка только те поля, которые в нём есть.

Если строка ждёт поле, которого в списке нет, Qt не рисует ни одной строки. На Windows у GitHub этого не видно:
игр там нет, и списки пустые. Поэтому поля сверяются по самим файлам.
"""

import ast
import re
from pathlib import Path

import pytest

import nigimi

ROOT = Path(nigimi.__file__).parent
QML = {path.stem: path for path in (ROOT / "ui" / "qml").rglob("*.qml")}
OWN = {"index", "model", "modelData"}  # это строке даёт сам Qt


def _fields(cls: ast.ClassDef) -> dict[str, set[str]]:
    """Списки одного моста: имя для страницы -> поля строк."""
    plain, lists, out = {}, {}, {}
    for node in ast.walk(cls):
        if not isinstance(node, ast.Assign):
            continue
        target, value = node.targets[0], node.value
        if isinstance(target, ast.Name) and isinstance(value, ast.Dict):
            plain[target.id] = value
        if isinstance(target, ast.Attribute) and isinstance(value, ast.Call) and value.args:
            first = value.args[0]
            if getattr(value.func, "id", "") == "DictListModel":
                keys = (first if isinstance(first, ast.Dict) else plain[first.id]).keys
                lists[target.attr] = {key.value for key in keys}
            elif isinstance(first, ast.Attribute) and first.attr in lists:  # отсортированный вид того же списка
                lists[target.attr] = lists[first.attr]
    for node in cls.body:
        if isinstance(node, ast.Assign) and getattr(getattr(node.value, "func", None), "id", "") == "Property":
            inner = node.value.args[1]
            if isinstance(inner, ast.Lambda) and isinstance(inner.body, ast.Attribute) and inner.body.attr in lists:
                out[node.targets[0].id] = lists[inner.body.attr]
    return out


def _known() -> dict[str, set[str]]:
    """Все списки программы под теми именами, под которыми их видят страницы: «Profiles.rows» и так далее."""
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    made, names, out = {}, {}, {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not isinstance(node.targets[0], ast.Attribute):
            continue
        attr, value = node.targets[0].attr, node.value
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute) and isinstance(value.func.value, ast.Name):
            made[attr] = (value.func.value.id, value.func.attr)
        if attr == "names" and isinstance(value, ast.Dict):
            names = {key.value: item.attr for key, item in zip(value.keys, value.values) if isinstance(item, ast.Attribute)}
    for name, attr in names.items():
        module, cls = made[attr]
        code = ast.parse((ROOT / "ui" / "bridge" / f"{module}.py").read_text(encoding="utf-8"))
        found = next(node for node in code.body if isinstance(node, ast.ClassDef) and node.name == cls)
        out |= {f"{name}.{prop}": fields for prop, fields in _fields(found).items()}
    return out


def _clean(path: Path) -> str:
    text = re.sub(r'"(?:\\.|[^"\\\n])*"', '""', path.read_text(encoding="utf-8"))
    return re.sub(r"//[^\n]*", "", text)


def _block(text: str, at: int) -> str:
    """Содержимое фигурных скобок, внутри которых стоит это место."""
    depth, start = 0, at
    while depth >= 0:
        start -= 1
        depth += {"}": 1, "{": -1}.get(text[start], 0)
    depth, end = 0, start
    while True:
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        end += 1
        if not depth:
            return text[start:end]


def _asked() -> list[tuple[str, str, set[str]]]:
    """Что просят страницы: файл, список, поля строки."""
    out = []
    for path in sorted(QML.values()):
        text = _clean(path)
        for spot in re.finditer(r"\bmodel: *([A-Z]\w+\.\w+)\b", text):
            block = _block(text, spot.start())
            for inner in re.finditer(r"\bmodel:", block[1:]):  # чужие списки внутри строки
                nested = _block(block, inner.start() + 1)
                if nested != block:
                    block = block.replace(nested, "")
            wanted = set(re.findall(r"required property \w+ (\w+)", block))
            row = re.search(r"delegate: *([A-Z]\w+) *\{", block)
            if row and row[1] in QML:
                wanted |= set(re.findall(r"^    required property \w+ (\w+)", _clean(QML[row[1]]), re.MULTILINE))
            out.append((path.stem, spot[1], wanted - OWN))
    return out


KNOWN = _known()
ASKED = [(page, name, wanted) for page, name, wanted in _asked() if name in KNOWN]


def test_lists_are_found():
    assert len(KNOWN) >= 24 and len(ASKED) >= 24
    assert {"Profiles.rows", "Sounds.rows", "Net.programs"} <= {name for _page, name, _wanted in ASKED}


@pytest.mark.parametrize(("page", "name", "wanted"), ASKED, ids=[f"{page}-{name}" for page, name, _wanted in ASKED])
def test_row_gets_what_it_asks(page, name, wanted):
    assert wanted, "строка ничего не просит: проверка не узнала её вид"
    assert wanted <= KNOWN[name], f"{page}: в {name} нет полей {wanted - KNOWN[name]}"
