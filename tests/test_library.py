"""Поиск звуков: берём своё, не лезем в программы и игры, помним про размер."""

import os

import pytest

from nigimi.sound import library
from nigimi.system import winapi


def make(folder, *names, size=10):
    for name in names:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)


def names(root, kinds=library.KINDS, **options):
    return sorted(os.path.relpath(f.path, root).replace("\\", "/") for f in library.walk(str(root), kinds, **options))


def test_sounds_are_found_at_any_depth(tmp_path):
    make(tmp_path, "смех.mp3", "мемы/бум.WAV", "мемы/старые/ещё/гол.flac", "фото.png", "заметки.txt")
    assert names(tmp_path) == ["мемы/бум.WAV", "мемы/старые/ещё/гол.flac", "смех.mp3"]


def test_programs_are_not_searched(tmp_path):
    make(tmp_path, "свой.mp3", "setup.exe", "library.dll", "Игра/engine.dll", "Игра/шаги.wav", "Игра/звуки/выстрел.wav",
         "node_modules/a/b.mp3", ".скрытая/c.mp3")
    # в самой папке загрузок программы лежат рядом с музыкой, это нормально
    assert names(tmp_path) == ["свой.mp3"]


def test_other_disks_are_stricter(tmp_path):
    make(tmp_path, "музыка/песня.mp3", "музыка/шум.wav", "инструмент/tool.exe", "инструмент/пример.mp3")
    assert names(tmp_path, library.MUSIC, own=False) == ["музыка/песня.mp3"]


def test_toolkits_are_skipped(tmp_path):
    make(tmp_path, "mingw/bin/gcc", "mingw/lib/глубоко/a.mp3", "mingw/share/b.mp3", "музыка/bin/песня.mp3", "музыка/c.mp3")
    assert names(tmp_path, library.MUSIC, own=False) == ["музыка/bin/песня.mp3", "музыка/c.mp3"]


def test_game_projects_are_skipped(tmp_path):
    make(tmp_path, "игра/Assets/шаг.wav", "игра/ProjectSettings/x.txt", "игра/Library/клик.wav", "звуки/Assets/a.wav")
    assert names(tmp_path, library.KINDS) == ["звуки/Assets/a.wav"]


def test_size_limits(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "BIGGEST", 100)
    make(tmp_path, "влез.mp3", size=100)
    make(tmp_path, "велик.mp3", size=101)
    make(tmp_path, "пустой.mp3", size=0)
    assert names(tmp_path) == ["влез.mp3"]
    assert library.single(str(tmp_path / "велик.mp3")) is None and library.single(str(tmp_path / "нет.mp3")) is None


def test_skip_and_running_game(tmp_path, monkeypatch):
    make(tmp_path, "a/1.mp3", "b/2.mp3", "c/3.mp3")
    assert names(tmp_path, skip=[str(tmp_path / "A").replace("A", "a")]) == ["b/2.mp3", "c/3.mp3"]
    monkeypatch.setattr(winapi, "may_open", lambda path: f"{os.sep}b{os.sep}" not in path)
    assert names(tmp_path) == ["a/1.mp3", "c/3.mp3"]


def test_search_stops_when_asked(tmp_path):
    make(tmp_path, *[f"{n}/{n}.mp3" for n in range(20)])
    left = [3]

    def stopped():
        left[0] -= 1
        return left[0] < 0

    assert len(names(tmp_path, stopped=stopped)) < 5


def test_links_are_not_followed(tmp_path):
    make(tmp_path / "тут", "1.mp3")
    make(tmp_path / "там", "2.mp3")
    try:
        os.symlink(tmp_path / "там", tmp_path / "тут" / "ссылка", target_is_directory=True)
    except OSError:
        pytest.skip("ссылки здесь создавать нельзя")
    assert names(tmp_path / "тут") == ["1.mp3"]


def test_soundpad_list_is_read(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert library.soundpad() == []
    make(tmp_path, "Leppsoft/soundlist.spl")
    (tmp_path / "Leppsoft" / "soundlist.spl").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<Soundlist>\n<Sound url="C:\\Звуки\\Рок &amp; ролл.mp3" title="x"/>\n'
        '<Sound url="D:\\a.wav" artist="b"/><Sound url="D:\\a.wav"/></Soundlist>', encoding="utf-8")
    assert library.soundpad() == ["C:\\Звуки\\Рок & ролл.mp3", "D:\\a.wav"]


@pytest.mark.parametrize("path, wanted", [("C:\\Музыка\\моя_песня  (1).mp3", "моя песня (1)"), ("/tmp/.mp3", ".mp3"),
                                          ("D:\\a.b.c.wav", "a.b.c")])
def test_titles(path, wanted):
    assert library.title(path) == wanted


@pytest.mark.parametrize("path, wanted", [
    ("Загрузки/смех.mp3", ""), ("Загрузки/Мемы/бум.wav", ""),
    ("Загрузки/Сборка CS/cstrike/sound/weapons/ak47.wav", "Загрузки/Сборка CS"),  # игра уходит целиком, а не по папкам
    ("Загрузки/Моя игра/audio/шаг.wav", "Загрузки/Моя игра"), ("Загрузки/Бот/звуки/привет.mp3", "Загрузки/Бот"),
    ("Диск/Проекты/Кино/Library/Audio/клик.wav", "Диск/Проекты/Кино"), ("Загрузки/Сборка CS/своя/песня.mp3", "")])
def test_whose_sound_is_it(tmp_path, path, wanted):
    make(tmp_path, "Загрузки/смех.mp3", "Загрузки/setup.dll", "Загрузки/Мемы/бум.wav", "Загрузки/Мемы/проигрыватель.exe",
         "Загрузки/Сборка CS/cstrike/sound/weapons/ak47.wav", "Загрузки/Сборка CS/cstrike/maps/de_dust2.bsp",
         "Загрузки/Сборка CS/своя/песня.mp3", "Загрузки/Моя игра/audio/шаг.wav", "Загрузки/Моя игра/models/a.obj",
         "Загрузки/Моя игра/textures/a.png", "Загрузки/Бот/requirements.txt", "Загрузки/Бот/звуки/привет.mp3",
         "Диск/Проекты/Кино/Assets/a.txt", "Диск/Проекты/Кино/ProjectSettings/a.txt", "Диск/Проекты/Кино/Library/Audio/клик.wav")
    judge = library.Judge([str(tmp_path / "Загрузки")], [str(tmp_path / "Загрузки" / "Сборка CS" / "своя")])
    assert judge.owner(str(tmp_path / path)) == (str(tmp_path / wanted) if wanted else "")


def test_judge_does_not_guess_about_missing_disk(tmp_path):
    assert library.Judge([], []).owner(str(tmp_path / "нет" / "песня.mp3")) is None


def test_running_game_is_not_opened(tmp_path, monkeypatch):
    make(tmp_path, "Игра/песня.mp3")
    monkeypatch.setattr(winapi, "may_open", lambda path: "Игра" not in path)
    assert library.Judge([str(tmp_path)], []).owner(str(tmp_path / "Игра" / "песня.mp3")) == str(tmp_path / "Игра")
