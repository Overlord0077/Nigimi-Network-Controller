"""Журнал ошибок. Пишется только на диск пользователя, наружу ничего не уходит."""

from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler

from . import paths


def setup(name: str = "nigimi", debug: bool = False) -> logging.Logger:
    logger = logging.getLogger("nigimi")
    if logger.handlers:
        return logger
    logger.setLevel(logging.DEBUG if debug else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(threadName)s %(name)s: %(message)s")
    try:
        folder = paths.user_dir() / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = RotatingFileHandler(
            folder / f"{name}.log", maxBytes=512_000, backupCount=2, encoding="utf-8"
        )
    except OSError:
        handler = logging.NullHandler()
    handler.setFormatter(fmt)
    logger.addHandler(handler)
    if sys.stderr is not None and debug:
        console = logging.StreamHandler()
        console.setFormatter(fmt)
        logger.addHandler(console)

    def on_crash(kind, value, tb):
        if issubclass(kind, KeyboardInterrupt):
            return
        logger.critical("Необработанная ошибка", exc_info=(kind, value, tb))

    sys.excepthook = on_crash
    threading.excepthook = lambda a: on_crash(a.exc_type, a.exc_value, a.exc_traceback)
    return logger


def get(name: str) -> logging.Logger:
    return logging.getLogger(f"nigimi.{name}")
