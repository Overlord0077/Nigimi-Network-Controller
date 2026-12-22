from nigimi.system import power


def row(key, name, current=False):
    return {"key": key, "name": name, "current": current}


def test_same_named_plans_become_one():
    rows = power.fold([row("a", "Макс"), row("b", "Обычный"), row("c", "Макс", True), row("d", "Макс"), row("e", "")])
    assert rows == [row("c", "Макс", True), row("b", "Обычный"), row("e", "e")]
