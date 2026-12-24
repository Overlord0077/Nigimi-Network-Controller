# Nigimi: исходный код

Описание, картинки и скачивание лежат на [главной странице](https://github.com/Overlord0077/Nigimi). Здесь то, из чего собирается программа.

| Папка | Что внутри |
|---|---|
| `nigimi/net` | Глушилка, лимиты, скорость по программам |
| `nigimi/pc` | Оценка компьютера: что внутри, замеры, баллы и советы |
| `nigimi/sound` | Саундпад: поиск звуков, проигрыватель, виртуальный микрофон |
| `nigimi/system` | Игровой режим, твики, DNS, очистка, автозапуск, обновление |
| `nigimi/ui` | Интерфейс на Qt Quick и шейдеры |
| `nigimi/lang` | Переводы |
| `native` | Помощники на C: голос саундпада и замеры скорости |
| `packaging` | Сборка программы и установщик |
| `tests` | Проверки, в `tests/windows` те, что идут на настоящей Windows |

## Запуск

Нужны Windows и Python 3.13.

```
pip install -r requirements-dev.txt
python tools/fetch_bin.py
python -m nigimi
```

Проверки: `python -m pytest tests`. Сборка программы: `python tools/make_icon.py build`, потом `pyinstaller packaging/nigimi.spec`. Установщик собирает [Inno Setup 6](https://jrsoftware.org/isinfo.php) из `packaging/nigimi.iss`.

## Выпуск

1. Поменяй версию в `nigimi/__init__.py` и добавь раздел с ней в `CHANGELOG.md`.
2. Отправь в ветку `source`. GitHub соберёт установщик, проверит его и сам выложит в Releases.

Версии вида `3.0.0-beta.1` выходят как тестовые и не становятся «последними».

## Лицензия

© 2026 [Overlord0077](https://github.com/Overlord0077). Код распространяется по [GPL-3.0](LICENSE). Лицензии чужих частей лежат в папке [`licenses`](licenses).
