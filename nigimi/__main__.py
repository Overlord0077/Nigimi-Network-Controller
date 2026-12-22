"""Точка входа: окно программы или сетевой помощник."""

from __future__ import annotations

import sys


def main() -> int:
    args = sys.argv[1:]
    if len(args) >= 2 and args[0] == "--engine":
        from nigimi.net import engine

        return engine.main(args[1])
    from nigimi.app import run

    return run(args)


if __name__ == "__main__":
    sys.exit(main())
