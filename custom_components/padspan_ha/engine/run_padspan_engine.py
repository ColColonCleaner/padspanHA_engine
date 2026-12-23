# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The launcher of the PadSpan engine. The bridge starts it as `python -E run_padspan_engine.py --data-dir <folder>`.

It puts its own folder on `sys.path`, so `padspan_engine` is a top-level
package, and it adds each entry of the bridge's `sys.path` that this process
lacks. So the engine finds numpy wherever Home Assistant installed it, also
on an install with no virtual environment (CONVERSION_PLAN.md, section 7).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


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


def main(argv: list[str]) -> int:
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    for entry in extra_paths(argv):
        if entry not in sys.path:
            sys.path.append(entry)
    from padspan_engine.process import main as engine_main

    return engine_main(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
