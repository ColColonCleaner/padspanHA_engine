# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The random forest trains in a child process (rf_process.py, rf_worker.py), so that its pure-Python training holds
no lock in Home Assistant.

On the house's NAS, an executor training on 1,395 points stopped Home Assistant from answering for about 3 minutes,
about every 20 minutes (Projects T0395 A055, T0389). Each piece is tested on its own, in this process: no test here
starts a process (the operator, 2026-12-17: a unit test does not run across processes). The child process is a
stand-in that runs the worker's own main() on the request it is sent."""

from __future__ import annotations
import math
import random
from padspan_engine.random_forest import RandomForestLocator

_SCANNERS = {f"sc_{i}": (float(i % 4) * 4.0, float(i // 4) * 4.0) for i in range(8)}


def _points(n: int, seed: int = 1) -> list[dict]:
    rng = random.Random(seed)
    out = []
    for i in range(n):
        x, y = rng.uniform(0, 12), rng.uniform(0, 4)
        reads = [{"source": s, "mean_rssi": -50.0 - 22.0 * math.log10(1.0 + math.hypot(x - sx, y - sy)) + rng.gauss(0, 2)}
                 for s, (sx, sy) in _SCANNERS.items() if rng.random() < 0.85]
        out.append({"x_m": x, "y_m": y, "room": f"r{int(x // 4)}", "floor_id": "main", "map_id": "m",
                    "scanner_readings": reads})
    return out


_QUERIES = [{s: -60.0 - 3 * k for k, s in enumerate(list(_SCANNERS)[j:j + 5])} for j in range(4)]


def _same(a: RandomForestLocator, b: RandomForestLocator) -> bool:
    return all(a.predict(q) == b.predict(q) for q in _QUERIES)


def test_a_forest_comes_back_from_its_plain_data_the_same() -> None:
    pts = _points(120)
    rf = RandomForestLocator()
    rf.train(pts, frozenset({"sc_7"}))
    back = RandomForestLocator.from_dict(rf.to_dict(), pts)
    assert back.is_trained and back._sources == rf._sources and "sc_7" not in back._sources
    assert _same(rf, back)
