"""Полка со звуками: помнит избранное и клавиши, забывает исчезнувшие файлы."""

import json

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


def test_foreign_and_unwanted_folders(tmp_path):
    shelf = Shelf()
    one, two = fill(shelf, tmp_path, "Раз.mp3", "Два.mp3")
    first, second = shelf.get(one), shelf.get(two)
    shelf.sort_out(lambda path: str(tmp_path / "Игра") if path == first.path else "")
    assert not shelf.needed(first) and shelf.needed(second)
    shelf.sort_out(lambda path: None)  # флешку вынули: остаётся то, что знали
    shelf.want(second.group, False)
    again = Shelf()
    assert not again.needed(again.get(one)) and not again.needed(again.get(two))
    again.set_key(one, "F9")
    assert again.needed(again.get(one))
    again.want(second.group, True)
    assert Shelf().needed(Shelf().get(two))


def test_file_added_by_hand_is_always_needed(tmp_path):
    shelf = Shelf()
    [key] = fill(shelf, tmp_path, "Раз.mp3")
    shelf.want(shelf.get(key).group, False)
    found = Found(str(tmp_path / "Раз.mp3"), 1, 1)
    shelf.add(found, 3.0, picked=True)
    shelf.save()
    assert Shelf().needed(Shelf().get(key))
    shelf.want(shelf.get(key).group, False)  # потом папку убрали: значит, и его тоже
    assert not shelf.needed(shelf.get(key))


def test_list_of_the_previous_version_opens(tmp_path):
    shelf = Shelf()
    fill(shelf, tmp_path, "Раз.mp3")
    stored = json.loads(shelf._path.read_text(encoding="utf-8"))
    del stored["choice"], stored["sounds"][0]["owner"], stored["sounds"][0]["picked"]
    shelf._path.write_text(json.dumps(stored), encoding="utf-8")
    assert len(Shelf().all()) == 1 and Shelf().needed(Shelf().all()[0])


def test_brought_sound_is_new_and_wanted(tmp_path, monkeypatch):
    shelf = Shelf()
    [song] = fill(shelf, tmp_path, "Песня.mp3")
    assert shelf.get(song).added == 0 and shelf.get(song).since == 1  # был здесь с самого начала
    shelf.want(shelf.get(song).group, False)
    shelf.hide(song)
    monkeypatch.setattr("nigimi.sound.shelf.time.time", lambda: 500.9)
    assert shelf.bring(str(tmp_path / "Песня.mp3"), picked=False) == song
    shelf.save()
    again = Shelf()
    assert [one.key for one in again.all()] == [song] and again.needed(again.get(song))
    assert again.get(song).added == again.get(song).since == 500 and not again.get(song).picked
    again.bring(str(tmp_path / "Песня.mp3"), picked=True)
    assert again.get(song).picked
