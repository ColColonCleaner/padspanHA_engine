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

import json
from datetime import datetime, timedelta, timezone

from padspan_engine import location_truth as LT, location_truth_store as ST, ws_common


def row(n, floor, room, *, room_n=None, rooms=None, m=2.0) -> dict:
    return {"n": n, "floor": floor, "room_n": n if room_n is None else room_n, "room": room, "m": m, "rooms": rooms or {}}
GEO = {n: {"type": "poly", "floor_id": f, "points_m": [[x, 0], [x + 6, 0], [x + 6, 9], [x, 9]]}
       for n, x, f in (("Kitchen", 0, "main"), ("Hall", 6, "main"), ("Loft", 0, "upper"), ("Den", 6, "upper"))}


# ── the days ──────────────────────────────────────────────────────────────────

def test_the_days_that_can_still_change_are_scored_again_and_the_rest_kept():
    days = {"2026-12-01": {"dock": row(2, 2, 2)}, "2026-12-08": {"dock": row(1, 1, 1), "spots": row(20, 10, 5)},
            "2026-12-09": {"clean": row(3, 3, 3)}}
    rows = {"2026-12-01": {"dock": row(9, 0, 0)}, "2026-12-08": {"dock": row(1, 0, 0)}, "2026-12-10": {"spots": row(21, 11, 6)}}
    got = LT.kept(days, rows, "2026-12-05", "2026-12-10")
    assert got["2026-12-01"]["dock"]["n"] == 2                       # older than a reading can change: as it was
    assert got["2026-12-08"] == {"dock": row(1, 0, 0), "spots": row(20, 10, 5)}
    assert "2026-12-09" not in got and got["2026-12-10"] == {"spots": row(21, 11, 6)}      # its readings taken back


def test_a_year_of_days_and_a_month_of_rooms():
    today = "2026-12-14"
    days = {(datetime(2026, 12, 14) - timedelta(days=i)).date().isoformat(): {"dock": row(2, 2, 2, rooms={"Office": [2, 2, 2]}),
                                                                              "spots": row(40, 30, 20)} for i in range(500)}
    got = LT.kept(days, {}, "9999", today)
    assert len(got) == LT.KEEP_DAYS and min(got) == "2025-12-14"
    assert sum("rooms" in r["dock"] for r in got.values()) == LT.ROOM_DAYS
    assert len(json.dumps(got)) < 80_000


def test_a_week_is_the_robovacs_checks_else_the_spots_of_one_day():
    days = {f"2026-12-{d:02d}": {"dock": row(2, 1, 1), "spots": row(20, 19, 18)} for d in range(1, 15)}
    w = LT.week(days, "2026-12-14")
    assert w == {"source": "robovac", "checks": 14, "floor_pc": 50, "room_pc": 50, "well": False}
    spots = {d: {"spots": r["spots"]} for d, r in days.items()}
    assert LT.week(spots, "2026-12-14") == {"source": "spots", "checks": 20, "floor_pc": 95, "room_pc": 90, "well": True}
    assert LT.week(days, "2026-12-30") is None                                      # nothing this week
    assert LT.week({"2026-12-14": {"dock": row(4, 0, 0), "spots": row(9, 0, 0)}}, "2026-12-14") is None      # too few to say
    few_rooms = {"2026-12-14": {"dock": row(6, 6, 0, room_n=2)}}
    assert LT.week(few_rooms, "2026-12-14")["room_pc"] is None and LT.week(few_rooms, "2026-12-14")["well"]


def test_a_rooms_learning_is_held_back_only_on_enough_published_answers():
    def days(right, there, said, n_days=2, source="clean"):
        """The counts spread over n_days."""
        out = {}
        for i in range(n_days):
            share = [v // n_days + (1 if i < v % n_days else 0) for v in (right, there, said)]
            out[f"2026-12-{10 + i}"] = {source: row(5, 5, 0, rooms={"Den": share})}
        return out
    today = "2026-12-14"
    assert LT.wrong_rooms(days(4, 10, 4), today) == {"Den"}
    assert LT.wrong_rooms(days(2, 2, 12), today) == {"Den"}             # said there though the thing was elsewhere
    assert LT.wrong_rooms(days(8, 10, 10), today) == frozenset()        # right in 8 of 10 both ways: often enough
    assert LT.wrong_rooms(days(7, 10, 10), today) == frozenset()        # 7 in 10 is over two thirds, whichever way
    assert LT.wrong_rooms(days(6, 10, 7), today) == {"Den"}             # 6 in 10 of the times it was there is not
    assert LT.wrong_rooms(days(0, 9, 0), today) == frozenset()          # nine checks: too few
    assert LT.wrong_rooms(days(0, 30, 0, n_days=1), today) == frozenset()          # one bad day
    assert LT.wrong_rooms(days(0, 30, 0, source="spots"), today) == frozenset()    # the spots say nothing of what is published
    assert LT.wrong_rooms(days(4, 10, 4), "2027-02-01") == frozenset()  # a month on, forgotten


def test_the_room_named_is_the_one_least_often_right():
    days = {"2026-12-13": {"clean": row(20, 20, 5, rooms={"Den": [1, 6, 1], "Hall": [2, 5, 9], "Loft": [0, 4, 0], "Attic": [5, 6, 5]}),
                           "spots": row(40, 30, 10, rooms={"Porch": [1, 7, 1]})}}
    assert LT.worst_room(days, "2026-12-14", "robovac") == {"room": "Den", "right": 1, "there": 6}
    assert LT.worst_room(days, "2026-12-14", "spots") == {"room": "Porch", "right": 1, "there": 7}
    assert LT.worst_room({}, "2026-12-14", "robovac") is None


def test_a_renamed_room_keeps_its_counts():
    days = {"2026-12-13": {"clean": row(2, 2, 1, rooms={"Den": [1, 2, 1]}), "spots": {k: v for k, v in row(2, 2, 1).items() if k != "rooms"}}}
    assert LT.rename_room(days, "Den", "Study") == 1 and days["2026-12-13"]["clean"]["rooms"] == {"Study": [1, 2, 1]}
