# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The launcher of the PadSpan engine. The bridge starts it as `python -E run_padspan_engine.py --data-dir <folder>`.

The folder of this file is the engine's package, and the launcher loads it
under the name `padspan_engine`. Python puts a script's folder at the front of
`sys.path`. The launcher takes that entry away before any other import, so no
module of the engine hides a module of the standard library with the same name.

The launcher adds each entry of the bridge's `sys.path` that this process
lacks. So the engine finds numpy wherever Home Assistant installed it, even
on an install with no virtual environment (CONVERSION_PLAN.md, section 7).
"""

from __future__ import annotations

import sys

if __name__ == "__main__" and not sys.flags.safe_path:  # with `-P`, Python adds no such entry
    del sys.path[0]

import importlib.util
import json
from pathlib import Path

PACKAGE = "padspan_engine"
HERE = Path(__file__).resolve().parent


def extra_paths(argv: list[str]) -> list[str]:
    """The entries of `--sys-path`, a JSON list. A missing or a broken value gives no entry."""
    value = None
    for index, arg in enumerate(argv):
        if arg.startswith("--sys-path="):
            value = arg.split("=", 1)[1]
        elif arg == "--sys-path" and index + 1 < len(argv):
            value = argv[index + 1]
    if value is None:
        return []
    try:
        entries = json.loads(value)
    except ValueError:
        return []
    if not isinstance(entries, list):
        return []
    return [entry for entry in entries if isinstance(entry, str)]


def load_package() -> None:
    """Makes this folder importable as the package `padspan_engine`. A second call does nothing."""
    if PACKAGE in sys.modules:
        return
    spec = importlib.util.spec_from_file_location(PACKAGE, HERE / "__init__.py", submodule_search_locations=[str(HERE)])
    assert spec is not None and spec.loader is not None  # a path to a Python file always gives both
    package = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = package
    spec.loader.exec_module(package)


def main(argv: list[str]) -> int:
    for entry in extra_paths(argv):
        if entry not in sys.path:
            sys.path.append(entry)
    load_package()
    from padspan_engine.process import main as engine_main

    return int(engine_main(argv))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
