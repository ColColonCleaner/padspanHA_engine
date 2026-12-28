# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The usage report's counts of the correction of a plan from a room scan, on the engine (scan_correct.py in the
engine package, `report_words` and `_report`).

The cases came from the legacy file tests/test_telemetry_optin_features.py, the cases of the room scan correction
that ran a correction or read its words. Each command case runs on the engine's database with the house of
scan_correct_commands.py, and each command goes through `commands.run`. A legacy case read the counters of the legacy
report. Its port reads `engine.counts` through the helper `counting`. The bridge keeps the list of the words that a
report may carry, and the legacy file keeps the cases of that list.
A made-up house only: no real house data.
"""
from __future__ import annotations

import math

from padspan_engine import scan_correct as S
from padspan_engine.const import DATA_SETTINGS, DOMAIN

from tests.engine.scan_correct_commands import APPLY, PREVIEW, apply, call, house, opened, preview, undo  # noqa: F401
from tests.engine.ws_fabric_commands import counting


def _fit(kx: float, ky: float, match: float | None = 0.97, via: str | None = None) -> dict:
    return {"factor": [kx, ky], "match": match, **({"hand": {"via": via}} if via else {})}


def _ours(counts: dict, prefix: str) -> dict:
    return {k[len(prefix):]: v for k, v in counts.items() if k.startswith(prefix)}


def test_the_words_of_a_correction_are_how_it_was_made_and_bands():
    w = S.report_words
    # The automatic fit: 15 % and 25 % too big (overall 1/sqrt(.85*.8) - 1 = 21 %), a 6 % stretch, a good match, one room.
    assert w({"fit": _fit(0.85, 0.8)}, None, False) == ["applied_fit", "rooms_1", "size_15_30", "stretch_3_10", "match_gt95"]
    # A warning accepted, the room picked at upload, several rooms (one unticked).
    p = {"fit": _fit(1.0, 1.0, 0.6), "warning": {"code": "poor_match"}, "pick": {"room": "Kitchen", "state": "traced"},
         "joint": {"rooms_used": [{"used": True}, {"used": True}, {"used": False}]}}
    assert w(p, None, True) == ["applied_fit", "anyway_poor_match", "pick_used", "rooms_joint", "rooms_2", "size_lt5", "stretch_lt3", "match_lt85"]
    assert "anyway_poor_match" not in w(p, None, False), "a warning shown but not accepted is no 'anyway'"
    assert "rooms_3up" in w({**p, "joint": {"rooms_used": [{"used": True}] * 4}}, None, False)
    assert "pick_used" not in w({**p, "pick": {"room": "Kitchen", "state": "gone"}}, None, False)
    # By hand: tie points (the worst miss of those used or kept as a check; one left out is the owner's to say), an overlay.
    pts = {"fit": _fit(1.3, 1.3, None, "points"), "misses": [0.02, 0.18, 0.9, None],
           "hand_in": {"pairs": [((0, 0), (0, 0), True), ((1, 0), (1, 0), "check"), ((1, 1), (1, 1), False), ((0, 1), (0, 1), True)]}}
    assert w(pts, {"with": "n1"}, False) == ["applied_points", "size_15_30", "stretch_lt3", "miss_10_30"]
    assert w({**pts, "misses": [None, None]}, {"with": "n1"}, False)[-1] == "stretch_lt3", "two pairs: no miss yet, no band"
    assert w({"fit": _fit(0.5, 0.6, 0.9, "overlay")}, {"with": "n1"}, False) == ["applied_overlay", "size_gt30", "stretch_gt10", "match_85_95"]
    # The scan alone placed on a measured map: no size, its points' worst miss.
    assert w({"mode": "place", "misses": [0.05, 0.4], "pairs": [((0, 0), (0, 0), True), ((1, 1), (1, 1), True)]}, True, False) == ["placed", "miss_gt30"]
    assert w({"mode": "place", "misses": None, "pairs": None}, True, False) == ["placed"]
    # Either side of each band's edge.
    assert w({"fit": _fit(1 / 1.051, 1 / 1.051, 0.851)}, None, False)[2:] == ["size_5_15", "stretch_lt3", "match_85_95"]
    assert w({"fit": _fit(1 / 1.049, 1 / 1.049, 0.849)}, None, False)[2:] == ["size_lt5", "stretch_lt3", "match_lt85"]
    assert w({"fit": _fit(1.0, 1.031, 0.951)}, None, False)[3:] == ["stretch_3_10", "match_gt95"]
    assert w({"fit": _fit(1.0, 1.029, 0.949)}, None, False)[3:] == ["stretch_lt3", "match_85_95"]


async def test_a_correction_and_its_undo_are_counted_by_the_server_and_a_preview_never(opened, tmp_path):  # noqa: F811
    from padspan_engine.ws_fabric import async_write_measured_transform
    engine, mdl, ms, cal = await house(opened, tmp_path)
    counts = counting(engine)
    await preview(engine)
    assert (await apply(engine))["code"] == "pick_outline"
    assert _ours(counts, "scan_correct:") == {}, "a preview, and a correction refused, are the panel's to say"
    assert (await apply(engine, outline="rectangle"))["ok"] is True
    assert _ours(counts, "scan_correct:") == {"applied_fit": 1, "rooms_1": 1, "size_15_30": 1, "stretch_3_10": 1, "match_gt95": 1}
    assert (await undo(engine))["ok"] is True
    got = _ours(counts, "scan_correct:")
    assert got["undone"] == 1 and got["undone_within_day"] == 1, "undone the moment it was made: it didn't hold"
    # Corrected again, and undone more than a day later: undone, and no more.
    assert (await apply(engine, outline="rectangle"))["ok"] is True
    mdl.data[S.LEDGER]["n1"]["at"] = "2026-01-02T03:04:05Z"
    assert (await undo(engine))["ok"] is True
    got = _ours(counts, "scan_correct:")
    assert (got["applied_fit"], got["undone"], got["undone_within_day"]) == (2, 2, 1)
    # Moved since: the Undo refused, and counted so.
    assert (await apply(engine, outline="rectangle"))["ok"] is True
    await async_write_measured_transform(engine, "n1", {"scale_x_m": 8.0, "scale_y_m": 6.4, "floor_id": "main"})
    assert (await undo(engine))["code"] == "moved_since"
    assert _ours(counts, "scan_correct:")["undo_refused"] == 1


async def test_a_warning_accepted_is_counted_by_its_code(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    counts = counting(engine)
    ms.get_map("n1")["room_bounds"]["Pantry"] = {"type": "poly", "points": [[0.6, 0.125], [0.7, 0.125], [0.7, 0.5], [0.6, 0.5]]}   # 1 x 3 m
    assert (await apply(engine, room="Pantry", outline="drawn"))["code"] == "not_this_room"
    assert (await apply(engine, room="Pantry", outline="drawn", accept_warning=True))["ok"] is True
    got = _ours(counts, "scan_correct:")
    assert got["applied_fit"] == 1 and got["anyway_not_this_room"] == 1 and "anyway_poor_match" not in got


async def test_tie_points_an_overlay_and_a_placing_are_counted_by_how(opened, tmp_path):  # noqa: F811
    from tests.engine.test_scan_correct import _CORNERS, _SCAN_AT, _tie
    from tests.engine.test_scan_correct_commands import _hand_apply, _measured_maps
    engine, mdl, ms, cal = await house(opened, tmp_path)
    counts = counting(engine)
    assert (await _hand_apply(engine, {"with": "n1", "pairs": _tie(*_CORNERS)}, room="Kitchen", outline="rectangle"))["ok"] is True
    got = _ours(counts, "scan_correct:")
    # The scan's bay lies outside the rectangle traced: it shares 85-95 % of it.
    assert got == {"applied_points": 1, "size_15_30": 1, "stretch_3_10": 1, "match_85_95": 1, "miss_lt10": 1}, got
    assert (await undo(engine))["ok"] is True
    ms.get_map("n1")["room_bounds"] = {}
    assert (await _hand_apply(engine, {"with": "n1", "overlay": {"factor": [0.85, 0.8], "turn_rad": 0.0, "at": [0.3, 0.3125]}}))["ok"] is True
    got = _ours(counts, "scan_correct:")
    assert got["applied_overlay"] == 1 and got["size_15_30"] == 2 and got["match_85_95"] == 1, "no room traced: no match to band"
    assert (await undo(engine))["ok"] is True
    _measured_maps(mdl, ms)
    true = lambda x, y: (1.3 + x * math.cos(0.1) - y * math.sin(0.1), 1.3 + x * math.sin(0.1) + y * math.cos(0.1))  # noqa: E731
    hand = {"with": "rv1", "pairs": [[_SCAN_AT(x, y), list(S._frac(mdl.map_transform("rv1"), true(x, y)))] for x, y in _CORNERS]}  # noqa: SLF001
    assert (await _hand_apply(engine, hand))["ok"] is True
    got = _ours(counts, "scan_correct:")
    assert got["placed"] == 1 and got["miss_lt10"] == 2 and got["undone"] == 2, got


async def test_several_rooms_are_counted_with_how_many(opened, tmp_path):  # noqa: F811
    from tests.engine.test_scan_correct_rooms import _two_rooms
    engine, mdl, ms, cal = await _two_rooms(opened, tmp_path)
    counts = counting(engine)
    assert (await apply(engine, outline="rectangle"))["ok"] is True
    got = _ours(counts, "scan_correct:")
    assert got["rooms_joint"] == 1 and got["rooms_2"] == 1 and "rooms_1" not in got, got


async def test_nothing_is_counted_while_the_report_is_off(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    counts = counting(engine)
    engine.data[DOMAIN][DATA_SETTINGS].data["telemetry_enabled"] = False
    assert (await apply(engine, outline="rectangle"))["ok"] is True
    assert (await undo(engine))["ok"] is True
    assert counts == {}
