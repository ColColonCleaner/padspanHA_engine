# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How often PadSpan is right, day by day (location_truth.py, location_truth_store.py), and what uses it.

- Truth is only a spot really known at that moment: the robovac's dock, pauses and proven stills by the Beacon program's
  own gates and PadSpan's own published answer, and the owner's calibration spots held out. Never a pinned beacon, a
  point PadSpan took by itself, or a thing that merely didn't move.
- A wrong floor is counted as one, and is never hidden by a place that is right on paper.
- The days: scored again while a reading can still be proven or taken back, kept a year, their rooms a month.
- Adaptive learning counts only where PadSpan is right; a room with no checks is exactly as before.
- The Overview's one thing to do is never a receiver.
"""

from __future__ import annotations
import math
import random

from padspan_engine import location_truth as LT, location_truth_store as ST, ws_common
from padspan_engine import fabric_judge as fj
from padspan_engine.heldout import SpatialSite


# ── the calibration spots, held out ───────────────────────────────────────────

RX = {"a": (0.5, 0.5, "main"), "b": (11.5, 0.5, "main"), "c": (0.5, 8.5, "main"), "d": (11.5, 8.5, "main"),
      "u": (0.5, 0.5, "upper"), "v": (11.5, 0.5, "upper"), "w": (0.5, 8.5, "upper"), "x": (11.5, 8.5, "upper")}
Z = {"main": 2.0, "upper": 5.0}
GEO = {n: {"type": "poly", "floor_id": f, "points_m": [[x, 0], [x + 6, 0], [x + 6, 9], [x, 9]]}
       for n, x, f in (("Kitchen", 0, "main"), ("Hall", 6, "main"), ("Loft", 0, "upper"), ("Den", 6, "upper"))}


def _site() -> SpatialSite:
    return SpatialSite(positions=dict(RX), fit_sources=set(RX), ref=-59.0, n_exp=2.2, stack_idx={"main": 0, "upper": 1},
                       abs_z={s: Z[p[2]] for s, p in RX.items()}, floor_bases={"main": 0.0, "upper": 3.0}, dev_h=1.0, max_range_m=40.0)


def _pt(i: int, x: float, y: float, floor: str, label: str = "Phone", who: str = "phone", heard_on: str | None = None) -> dict:
    """Read on `floor`, or as if it were on heard_on."""
    on = heard_on or floor
    reads = []
    for s, (rx, ry, rf) in RX.items():
        d = math.sqrt((x - rx) ** 2 + (y - ry) ** 2 + (Z[rf] - (0.0 if on == "main" else 3.0) - 1.0) ** 2)
        v = -59.0 - 22.0 * math.log10(d) - (0.0 if rf == on else 15.0)
        reads.append({"source": s, "name": s, "mean_rssi": round(v, 1), "rssi_samples": [v] * 3, "sample_count": 3})
    return {"id": f"p{i}", "device_id": who, "label": label, "x_m": x, "y_m": y, "floor_id": floor, "room": "", "weight": 1.0,
            "collected_at": "2026-11-01T00:00:00+00:00", "scanner_readings": reads}


def _spots(n: int = 12, **kw) -> list[dict]:
    rng = random.Random(4)
    return [_pt(i, rng.uniform(1, 11), rng.uniform(1, 8), "main" if i % 2 else "upper", **kw) for i in range(n)]


def _spot_checks(points, **kw) -> list[dict]:
    return LT.spot_checks(points, _site(), fj.rooms(GEO), "lines", "2026-12-10", **kw)


def test_the_spots_guess_their_floor_by_the_live_rule():
    got = LT.day_rows(_spot_checks(_spots()))["2026-12-10"]["spots"]
    assert got["n"] == got["floor"] == 12 and got["room"] >= 10
    # One read as if it were upstairs: heldout.py, told the floor, could not see it.
    bad = _pt(50, 3.0, 4.0, "main", heard_on="upper")
    worse = LT.day_rows(_spot_checks(_spots() + [bad]))["2026-12-10"]["spots"]
    assert (worse["n"], worse["floor"]) == (13, 12) and worse["rooms"]["Loft"][2] >= got["rooms"]["Loft"][2] + 1
    assert LT.live_floor({"a": -80.0, "b": -80.0, "u": -50.0, "v": -52.0}, RX) == "upper"


def test_only_the_owners_own_spots_are_truth():
    auto = [_pt(100 + i, 2.0, 2.0, "main", label="[auto] Keys", who="keys") for i in range(20)]
    robot = [_pt(200 + i, 1.0 + i, 5.0, "main", label="[robot] bo_1 Kitchen", who="robot") for i in range(9)]
    pinned = [_pt(300 + i, 9.0, 1.0 + i, "main", who="ble:AA:BB") for i in range(5)]
    assert len(_spot_checks(_spots() + auto + robot + pinned, pinned=["aa:bb"])) == 12       # "ble:" on one side only
    assert len(_spot_checks(_spots() + pinned)) == 17
    assert _spot_checks(_spots(9) + auto + robot) == []                                     # a house with few spots: nothing
