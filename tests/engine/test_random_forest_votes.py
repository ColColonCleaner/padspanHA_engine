# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""RandomForestLocator.predict counts each training point's votes by its index (T0389), where it built a list of
the voting points' dicts. A pinned beacon's 50 copies at one spot made that list thousands long per query, at each
poll, on the event loop. The counts give the same room, floor, map and room scores, ties broken the same way: the
reference below is the list's algorithm, kept here to compare with."""

from __future__ import annotations

import math
import random

from padspan_engine.random_forest import MISSING_RSSI, RandomForestLocator

_SCANNERS = {f"sc_{i}": (float(i % 4) * 4.0, float(i // 4) * 4.0) for i in range(8)}


def _points() -> list[dict]:
    """Hand spots on two floors, and pinned beacons with 40 copies each at one spot, as the house holds them."""
    rng = random.Random(3)
    out = []
    def reads(x, y, sd):
        return [{"source": s, "mean_rssi": -50.0 - 22.0 * math.log10(1.0 + math.hypot(x - sx, y - sy)) + rng.gauss(0, sd)}
                for s, (sx, sy) in _SCANNERS.items()]
    for i in range(60):
        x, y = rng.uniform(0, 12), rng.uniform(0, 4)
        out.append({"x_m": x, "y_m": y, "room": f"r{int(x // 3)}", "floor_id": "main" if i % 3 else "up",
                    "map_id": "m1" if i % 2 else "m2", "scanner_readings": reads(x, y, 2.0)})
    for b in range(6):
        x, y = rng.uniform(0, 12), rng.uniform(0, 4)
        for _ in range(40):
            out.append({"x_m": x, "y_m": y, "room": f"r{int(x // 3)}", "floor_id": "main", "map_id": "m1",
                        "label": f"[auto] beacon {b}", "scanner_readings": reads(x, y, 0.7)})
    return out


def _reference_votes(rf: RandomForestLocator, query: dict) -> tuple:
    """The vote as predict computed it before T0389: a list of the voting points' dicts."""
    src_idx = {s: i for i, s in enumerate(rf._sources)}
    qvec = [MISSING_RSSI] * len(rf._sources)
    for s, v in query.items():
        if s in src_idx:
            qvec[src_idx[s]] = float(v)
    vote_pts = []
    for tx, ty in zip(rf._x_trees, rf._y_trees):
        lx, ly = tx.predict_leaf(qvec), ty.predict_leaf(qvec)
        idxs: set[int] = set()
        if lx:
            idxs.update(tx.sample_idx[i] for i in lx.indices)
        if ly:
            idxs.update(ty.sample_idx[i] for i in ly.indices)
        for idx in idxs:
            if idx < len(rf._points):
                vote_pts.append(rf._points[idx])
    floor_votes: dict[str, int] = {}
    for pt in vote_pts:
        if pt.get("floor_id", ""):
            floor_votes[pt["floor_id"]] = floor_votes.get(pt["floor_id"], 0) + 1
    best_floor = max(floor_votes, key=lambda f: floor_votes[f]) if floor_votes else ""
    room_votes: dict[str, int] = {}
    map_votes: dict[str, int] = {}
    for pt in vote_pts:
        if best_floor and pt.get("floor_id", "") != best_floor:
            continue
        if pt.get("room", ""):
            room_votes[pt["room"]] = room_votes.get(pt["room"], 0) + 1
        if pt.get("map_id", ""):
            map_votes[pt["map_id"]] = map_votes.get(pt["map_id"], 0) + 1
    best_room = max(room_votes, key=lambda r: room_votes[r]) if room_votes else ""
    best_map = max(map_votes, key=lambda m: map_votes[m]) if map_votes else ""
    total = sum(room_votes.values())
    scores = {r: round(v / total, 3) for r, v in room_votes.items()} if total else {}
    return best_floor, best_room, best_map, scores


def test_the_counted_votes_equal_the_list_of_voting_points() -> None:
    pts = _points()
    rf = RandomForestLocator()
    rf.train(pts, frozenset())
    differ = []
    for p in pts[::3]:
        q = {r["source"]: r["mean_rssi"] for r in p["scanner_readings"]}
        got = rf.predict(q)
        want = _reference_votes(rf, q)
        mine = (got["floor_id"], got["nearest_room"], got["map_id"], got["room_scores"])
        # Ties are broken by the order a room first votes: the dicts' orders must match too.
        if mine != want or list(got["room_scores"]) != list(want[3]):
            differ.append((mine, want))
    assert not differ, differ[:3]
