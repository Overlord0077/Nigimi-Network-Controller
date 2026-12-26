"""Настройки пользователя. Файл пишется целиком и заменяется разом, поэтому не бьётся при сбое."""

from __future__ import annotations

import copy
import json
import os
import threading
from collections.abc import Callable
from typing import Any

from . import log, paths

LOG = log.get("config")

DEFAULTS: dict[str, Any] = {
    "theme": "arcane",
    "language": "",
    "animations": True,
    "backdrop": "aurora",
    "stealth": False,
    "start_hidden": True,
    "autostart": False,
    "check_updates": True,
    "hotkey_show": "Ctrl+Alt+N",
    "hotkey_game": "Ctrl+Alt+G",
    "hotkey_free": "Ctrl+Alt+R",
    "hotkey_strip": "Ctrl+Alt+M",
    "hotkey_lag": "Ctrl+Alt+L",
    "hotkey_film": "Ctrl+Alt+F9",
    "hotkey_film_keep": "Ctrl+Alt+F10",
    "keep_rules": True,
    "rules": [],
    "game_auto": True,
    "game_power": True,
    "game_eco": True,
    "game_memory": True,
    "game_updates": True,
    "game_net": True,
    "game_windows": True,
    "games": [],
    "games_ignored": [],
    "background": {},
    "mini_visible": False,
    "mini_when": "always",
    "mini_look": "row",
    "strip_auto": True,
    "strip_spot": "t",
    "strip_spots": {},
    "strip_screen": "",
    "strip_items": ["fps", "low", "ping", "gpu", "cpu", "ram"],
    "strip_fps": "both",
    "strip_scale": 1.0,
    "strip_back": 0.6,
    "strip_cam": True,
    "box": True,
    "dns_custom": "",
    "dns_secure": False,
    "sound_ready": False,
    "sound_drop_told": False,
    "sound_on": False,
    "sound_mic": "",
    "sound_phones": "",
    "sound_me": 0.6,
    "sound_them": 0.8,
    "sound_even": True,
    "sound_clean": True,
    "sound_hush": True,
    "sound_voice": 1.0,
    "sound_talk": "",
    "sound_view": "mine",
    "sound_sort": "new",
    "sound_back": False,
    "sound_repeat": "off",
    "hotkey_sound_menu": "Ctrl+Alt+S",
    "hotkey_sound_stop": "Ctrl+Alt+X",
    "hotkey_sound_up": "Ctrl+Alt+PageUp",
    "hotkey_sound_down": "Ctrl+Alt+PageDown",
    "video_target": "auto",
    "video_mode": "normal",
    "video_height": 0,
    "video_fps": 60,
    "video_quality": "good",
    "video_proof": "middle",
    "video_keep": False,
    "video_minutes": 5,
    "video_folder": "",
    "video_cursor": True,
    "video_parts": ["game", "desk", "music", "mic"],
    "video_levels": {},
    "welcome_done": False,
    "tray_told": False,
}


def upgrade(stored: dict[str, Any]) -> dict[str, Any]:
    """До 3.1.0-beta.3 панель на рабочем столе и полоска в игре настраивались отдельно. Теперь это одно и то же."""
    kind = stored.get("mini_game")
    if kind is None or "mini_look" in stored:
        return stored
    fresh = {"mini_look": "column" if stored.get("strip_column") else "row", "mini_when": "desk" if kind == "off" else "always"}
    if kind == "panel":
        fresh |= {"mini_look": "card", "strip_auto": False, "strip_back": stored.get("mini_opacity", 0.92)}
    return {**stored, **fresh}


class Config:
    """Словарь с сохранением на диск. Неизвестные и испорченные значения заменяются обычными."""

    def __init__(self) -> None:
        self._path = paths.user_dir() / "config.json"
        self._lock = threading.RLock()
        self._listeners: list[Callable[[str, Any], None]] = []
        self._data = copy.deepcopy(DEFAULTS)
        try:
            stored = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            stored = {}
        except (OSError, ValueError):
            LOG.warning("Настройки не прочитались, начинаю с обычных")
            stored = {}
            self._keep_broken()
        if isinstance(stored, dict):
            for key, value in upgrade(stored).items():
                if key in DEFAULTS and self._fits(key, value):
                    self._data[key] = value

    @staticmethod
    def _fits(key: str, value: Any) -> bool:
        base = DEFAULTS[key]
        if isinstance(base, float):
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        return type(value) is type(base)

    def _keep_broken(self) -> None:
        try:
            os.replace(self._path, self._path.with_suffix(".broken.json"))
        except OSError:
            pass

    def __getitem__(self, key: str) -> Any:
        with self._lock:
            return copy.deepcopy(self._data[key])

    def __setitem__(self, key: str, value: Any) -> None:
        if key not in DEFAULTS or not self._fits(key, value):
            raise ValueError(f"настройка {key} не принимает {value!r}")
        with self._lock:
            if self._data[key] == value:
                return
            self._data[key] = copy.deepcopy(value)
            self.save()
        for listener in list(self._listeners):
            listener(key, value)

    def listen(self, listener: Callable[[str, Any], None]) -> None:
        self._listeners.append(listener)

    def save(self) -> None:
        with self._lock:
            temp = self._path.with_suffix(".tmp")
            try:
                temp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(temp, self._path)
            except OSError:
                LOG.exception("Настройки не сохранились")
