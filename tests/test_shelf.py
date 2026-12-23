"""Полка со звуками: помнит избранное и клавиши, забывает исчезнувшие файлы."""

from nigimi.sound import library
from nigimi.sound.library import Found
from nigimi.sound.shelf import Shelf, key_of


def fill(shelf, folder, *names, length=3.0):
    keys = []
    for name in names:
        (folder / name).write_bytes(b"x")
        shelf.add(Found(str(folder / name), 1, 1), length)
        keys.append(key_of(str(folder / name)))
    shelf.save()
    return keys


def test_choice_survives_restart(tmp_path):
    shelf = Shelf()
    one, two = fill(shelf, tmp_path, "Раз.mp3", "Два.mp3")
    assert shelf.star(two) and not shelf.star(two) and shelf.star(one)
    shelf.set_key(one, "F9")
    shelf.set_key(two, "F9")
    shelf.learn(one, 1.5)
    again = Shelf()
    assert again.stars == [one] and again.keys == {two: "F9"} and again.get(one).gain == 1.5
    again.set_key(two, "")
    assert Shelf().keys == {}


def test_hidden_sound_comes_back_only_by_hand(tmp_path):
    shelf = Shelf()
    [key] = fill(shelf, tmp_path, "Раз.mp3")
    shelf.star(key)
    shelf.set_key(key, "F9")
    shelf.hide(key)
    assert Shelf().all() == [] and Shelf().stars == [] and Shelf().keys == {}
    found = Found(str(tmp_path / "Раз.mp3"), 1, 1)
    assert shelf.known(found)  # сам поиск его второй раз не принесёт
    shelf.add(found, 3.0)
    assert [one.key for one in shelf.all()] == [key]


def test_too_long_and_broken_are_checked_once(tmp_path):
    shelf = Shelf()
    for name, length in (("лекция.mp3", library.LONGEST + 1), ("битый.mp3", 0.0)):
        found = Found(str(tmp_path / name), 1, 1)
        assert not shelf.add(found, length) and shelf.known(found)
        assert not shelf.known(Found(found.path, 2, 1))  # файл заменили: проверим заново
    assert library.LONGEST == 30 * 60 and library.BIGGEST == 200 * 1024 ** 2
    assert shelf.all() == []


def test_deleted_files_leave_the_shelf(tmp_path):
    shelf = Shelf()
    keys = fill(shelf, tmp_path, "Раз.mp3", "Два.mp3")
    (tmp_path / "Раз.mp3").unlink()
    assert shelf.tidy() == 1 and [one.key for one in shelf.all()] == keys[1:]


def test_broken_file_starts_a_new_list(tmp_path):
    shelf = Shelf()
    fill(shelf, tmp_path, "Раз.mp3")
    shelf._path.write_text("[1, 2", encoding="utf-8")
    assert Shelf().all() == []
