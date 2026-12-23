# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The radio model's remake (fabric_work.work), run as its own process by fabric_process.py.

Reads {"points", "site", "geometry", "readings", "excluded", "current", "learn", "floors"} as JSON on stdin, and writes the
remake's result as JSON on stdout.

It loads fabric_work.py and the modules it reads from this folder under a package of its own, so the integration's
__init__.py never runs and no part of Home Assistant is imported. The remake is pure Python and holds the interpreter
lock for its whole time; in its own process it holds none of Home Assistant's (Projects T0389 A186: in an executor
thread it stopped Home Assistant from answering for about 5 minutes, and the Supervisor's watchdog restarted it).
"""

import importlib
import json
import os
import sys
import types
from pathlib import Path

PACKAGE = "padspan_fabric_worker"
NICE = 10       # Home Assistant's own threads get a busy CPU first; the remake takes what is left


def lower_priority() -> None:
    """The child's CPU priority, NICE steps below Home Assistant's (os.nice: Linux, where Home Assistant runs)."""
    if hasattr(os, "nice"):
        try:
            os.nice(NICE)
        except OSError:
            pass


def load():
    """fabric_work, imported under PACKAGE from this file's folder."""
    pkg = types.ModuleType(PACKAGE)
    pkg.__path__ = [str(Path(__file__).resolve().parent)]
    sys.modules[PACKAGE] = pkg
    return importlib.import_module(f"{PACKAGE}.fabric_work")


def main() -> int:
    lower_priority()
    fw = load()
    req = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    out = fw.work(req.get("points") or [], fw.site_from_dict(req["site"]), req.get("geometry") or {},
                  req.get("readings") or [], frozenset(req.get("excluded") or ()), str(req.get("current") or "default"),
                  bool(req.get("learn")), bool(req.get("floors")))
    sys.stdout.write(json.dumps(out, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
