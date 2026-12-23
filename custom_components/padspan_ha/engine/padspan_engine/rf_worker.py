# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The random forest's training, run as its own process by rf_process.py.

Reads {"points": [...], "excluded": [...], "params": {...}} as JSON on stdin, trains random_forest.py's
RandomForestLocator, and writes the trained forest (to_dict) as JSON on stdout.

It loads random_forest.py by its file path, so the child imports no part of Home Assistant or of this integration's
package: only the standard library and that one module. The training is pure Python and holds the interpreter lock
for its whole time; in its own process it holds none of Home Assistant's (Projects T0389, T0395: in an executor
thread it stopped Home Assistant from answering for about 3 minutes, about every 20 minutes).
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

NICE = 10       # Home Assistant's own threads get a busy CPU first; the training takes what is left


def lower_priority() -> None:
    """The child's CPU priority, NICE steps below Home Assistant's (os.nice: Linux, where Home Assistant runs)."""
    if hasattr(os, "nice"):
        try:
            os.nice(NICE)
        except OSError:
            pass


def main() -> int:
    lower_priority()
    spec = importlib.util.spec_from_file_location("padspan_rf_worker_forest", Path(__file__).resolve().with_name("random_forest.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    req = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    rf = mod.RandomForestLocator(**(req.get("params") or {}))
    rf.train(req.get("points") or [], frozenset(req.get("excluded") or ()))
    sys.stdout.write(json.dumps(rf.to_dict(), separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
