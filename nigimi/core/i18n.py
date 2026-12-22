"""Языки. Русский основной: если строки нет в другом языке, берётся русская."""

from __future__ import annotations

import ctypes
import json
import locale
import sys
from functools import lru_cache

from . import paths

LANGUAGES = {"ru": "Русский", "en": "English", "de": "Deutsch", "zh": "中文", "ar": "العربية"}
RTL = {"ar"}
_current = "ru"


@lru_cache(maxsize=None)
def table(code: str) -> dict[str, str]:
    path = paths.package_dir() / "lang" / f"{code}.json"
    own = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return own if code == "ru" else {**table("ru"), **own}


def system_language() -> str:
    """Язык Windows, если он у нас есть, иначе английский."""
    name = ""
    if sys.platform == "win32":
        number = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        name = locale.windows_locale.get(number, "")
    else:
        name = locale.getlocale()[0] or ""
    code = name[:2].lower()
    if code in ("be", "kk", "uz", "tg", "ky", "uk"):
        code = "ru"
    return code if code in LANGUAGES else "en"


def use(code: str) -> str:
    global _current
    _current = code if code in LANGUAGES else system_language()
    return _current


def current() -> str:
    return _current


def tr(key: str, **values: object) -> str:
    text = table(_current).get(key, key)
    for name, value in values.items():
        # в арабском чужие слова и числа держим отдельно, иначе «3.0.0-beta.1» перевернётся
        value = f"\u2068{value}\u2069" if _current in RTL else str(value)
        text = text.replace("{" + name + "}", value)
    return text
