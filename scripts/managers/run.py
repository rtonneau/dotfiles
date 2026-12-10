# Entry point of the managers: run.py <manager> [args...]
#
# Managers: ai, homerepo, machine, g4, gitx, ocr. Each is scripts/managers/<name>.py with a
# main(argv) function. The bin/<manager> launchers call this file; it also works under
# `python -I` because it adds its own folder to sys.path.
# Without arguments, or with --help, it lists the managers. Exit codes: 0 ok, 2 refused.
from __future__ import annotations

import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MANAGERS = ("ai", "homerepo", "machine", "g4", "gitx", "ocr")


def usage():
    return "usage: run.py <manager> [args...]\nmanagers: " + ", ".join(MANAGERS)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(usage())
        return 0
    name = argv[0]
    if name not in MANAGERS:
        print(f"unknown manager '{name}'\n{usage()}", file=sys.stderr)
        return 2
    module = importlib.import_module(name)
    return module.main(argv[1:]) or 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
