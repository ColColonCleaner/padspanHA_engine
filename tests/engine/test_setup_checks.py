# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Setup checks (setup_checks.py, 0.38.193): the Overview's accuracy tips and
the report's new counts.

2026-10-28: "Do 2 and 3, and opt in upgrades". The report showed most
multi-floor homes skip floor heights, receiver heights and a real-world
scale, so the Overview says so to an administrator; and the report now
counts rooms drawn over each other, the stairs in the 3D file (and how many
the AI read and were kept), how long the AI takes over a plan, and the house
size beside each time the 3D view gives up.
"""

from __future__ import annotations
from types import SimpleNamespace
from unittest.mock import MagicMock

from padspan_engine import setup_checks as C
from padspan_engine.const import DATA_FABRIC, DATA_HOUSE3D, DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN


def _rect(fid, x0, y0, x1, y1):
    return {"type": "poly", "floor_id": fid, "points_m": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


# ── rooms drawn over each other ─────────────────────────────────────────────
def test_rooms_drawn_over_each_other_are_counted_by_pairs():
    side_by_side = {"A": _rect("main", 0, 0, 4, 3), "B": _rect("main", 4, 0, 8, 3)}
    assert C.rooms_overlapping(side_by_side) == 0, "a shared wall is not an overlap"
    near = {"A": _rect("main", 0, 0, 4, 3), "B": _rect("main", 3.95, 0, 8, 3)}
    assert C.rooms_overlapping(near) == 0, "outlines a few centimetres apart are not counted"
    # A real home's Garage and Laundry: 17 cm over each other.
    garage = {"Garage": _rect("main", 3.3, -16.48, 11.15, -9.03), "Laundry": _rect("main", 7.89, -9.20, 9.80, -6.08)}
    assert C.rooms_overlapping(garage) == 1
    other_floor = {"A": _rect("main", 0, 0, 4, 3), "B": _rect("up", 1, 1, 3, 2)}
    assert C.rooms_overlapping(other_floor) == 0
    inside = {"Big": _rect("main", 0, 0, 10, 10), "Small": _rect("main", 2, 2, 4, 4), "Odd": {"type": "circle"}}
    assert C.rooms_overlapping(inside) == 1, "a room drawn wholly inside another"


def test_mapping_is_told_which_rooms_overlap_by_the_reports_own_rule():
    """2026-11-18: the report counted rooms drawn over each other and nobody was told which. Mapping's Edit and Layout
    now name them (padspan_ha/rooms_overlap): the same check, the pairs by name, the report still a count.

    The case came from the legacy file tests/test_setup_checks.py. The legacy case called the websocket handler, and
    this one runs the engine's command."""
    import asyncio

    from padspan_engine import commands
    garage = {"Laundry": _rect("main", 7.89, -9.20, 9.80, -6.08), "Garage": _rect("main", 3.3, -16.48, 11.15, -9.03),
              "Hall": _rect("main", 0, 0, 4, 3), "Den": _rect("main", 4, 0, 8, 3), "Nook": _rect("main", 1, 1, 2, 2),
              "Up": _rect("up", 1, 1, 3, 2)}
    assert C.overlapping_pairs(garage) == [("Garage", "Laundry"), ("Hall", "Nook")], "each pair once, its names in order"
    assert C.rooms_overlapping(garage) == 2 == len(C.overlapping_pairs(garage))
    assert C.overlapping_pairs({}) == [] and C.overlapping_pairs(None) == []
    # The command: the outlines sent (drafts included), one floor's, in metres; nothing read or written.
    rooms = {"Kitchen": [[0, 0], [4, 0], [4, 3], [0, 3]], "Pantry": [[3.5, 1], [5, 1], [5, 2], [3.5, 2]],
             "Porch": [[4, 3], [6, 3], [6, 5], [4, 5]], "Bad": [[0, 0], ["x", 1]]}
    engine = SimpleNamespace(data={})
    reply = asyncio.run(commands.run(engine, "padspan_ha/rooms_overlap", {"rooms": rooms}))
    assert (reply.ok, reply.result) == (True, {"pairs": [["Kitchen", "Pantry"]]})
    assert engine.data == {}
    # The bridge's schema requires the outlines, so a command with none is a fault of the bridge.
    for data in ({}, {"rooms": [["Kitchen", []]]}):
        refused = asyncio.run(commands.run(engine, "padspan_ha/rooms_overlap", data))
        assert (refused.ok, refused.code) == (False, commands.INVALID), data


def test_the_count_stays_cheap_on_a_house_of_hundreds_of_rooms(monkeypatch):
    # It runs inside the report, on Home Assistant's event loop (the stable
    # review, 2026-10-29: every pair compared point by point could block it
    # for tens of seconds). 600 rooms on one floor, 40 corners each, a grid
    # of 3 m rooms with 25 of them drawn 20 cm into the room to their left.
    # What is held is the point-by-point work itself, counted, not the time
    # it took: a busy CI runner once took 1.15 s over a 1 s bound.
    geo = {}
    for i in range(30):
        for j in range(20):
            k = i * 20 + j
            x0, y0 = i * 3.0 - (0.2 if (i % 5 == 0 and i and j % 4 == 0) else 0.0), j * 3.0
            pts = []
            for t in range(40):   # a 3 x 3 m square traced with 40 corners
                a = t / 40 * 4
                side, f = int(a), a - int(a)
                pts.append([[x0 + 3 * f, y0], [x0 + 3, y0 + 3 * f], [x0 + 3 - 3 * f, y0 + 3], [x0, y0 + 3 - 3 * f]][side])
            geo[f"R{k}"] = {"type": "poly", "floor_id": "main", "points_m": pts}
    # Only rooms whose boxes are over each other are compared point by point,
    # each pair at most both ways round: 25 pairs here, of 179,700.
    real, compared = C._reaches_into, []

    def reaches_into(A, B):
        compared.append(1)
        assert len(compared) <= 2 * 25, "rooms whose boxes are apart were compared point by point"
        return real(A, B)

    monkeypatch.setattr(C, "_reaches_into", reaches_into)
    n = C.rooms_overlapping(geo)
    assert n == 25, n           # columns 5, 10, 15, 20, 25 x rows 0, 4, 8, 12, 16
    assert 25 <= len(compared) <= 50, len(compared)


# ── the stairs in the 3D file ───────────────────────────────────────────────
def test_the_stairs_in_the_3d_file():
    st = lambda label, fid, to: {"recipe": {"kind": "stairs", "params": {"to_floor": to}}, "label": label, "floor_id": fid}
    pieces = {"a": st("Stairs (AI first guess)", "main", "upper"), "b": st("Stairs (from the plan, check which way is up)", "main", "upper"),
              "c": st("Entrance stairs", "main", "upper"), "d": st("Garage steps", "main", "main"),
              "e": st("Old", "main", "main~-0.55"), "sofa": {"recipe": {"kind": "sofa"}, "label": "Stairs (AI first guess)"}}
    assert C.stairs_summary(pieces) == {"total": 5, "ai_kept": 2, "within": 2, "imported": 0, "room_guess": 0}
    # How they got there, and their shapes and styles (0.38.194), each only where some have it.
    more = {"g": {"recipe": {"kind": "stairs", "params": {"shape": "l2", "style": "open"}}, "label": "Stairs (Hall)", "floor_id": "main"},
            "i": {"recipe": {"kind": "stairs", "params": {"shape": "straight"}}, "label": "Stairs", "origin": "import", "floor_id": "main"}}
    sm = C.stairs_summary(more)
    assert sm == {"total": 2, "ai_kept": 0, "within": 0, "imported": 1, "room_guess": 1, "shape_l2": 1, "shape_straight": 1, "style_open": 1}, sm
    assert C.stairs_summary({}) is None and C.stairs_summary(None) is None


# ── the tips ────────────────────────────────────────────────────────────────
def _home(floors, scanners, maps=True, gauge=None, hidden=None):
    h = MagicMock()
    h.data = {DOMAIN: {
        DATA_MODEL: SimpleNamespace(data={"floors": floors}),
        DATA_FABRIC: SimpleNamespace(data={"scanner_positions_m": scanners}),
        DATA_MAPS: SimpleNamespace(data={"maps": [{"id": "m1"}] if maps else []}),
        DATA_SETTINGS: SimpleNamespace(data={"accuracy_tips_hidden": hidden or []}),
    }}
    return h


def test_the_tips_follow_the_reports_own_rules(monkeypatch):
    from padspan_engine import fabric_truth
    monkeypatch.setattr(fabric_truth, "metre_gauge", lambda store: None)
    two = [{"id": "main"}, {"id": "up"}]
    same = {"a": {"z_m": 2.4}, "b": {"z_m": 2.4}}
    assert C.setup_tips(_home(two, same)) == ["floor_heights", "receiver_heights", "scale"]
    # Each one fixed, each one gone.
    assert "floor_heights" not in C.setup_tips(_home([{"id": "main", "floor_to_floor_m": 2.8}, {"id": "up"}], same))
    assert "receiver_heights" not in C.setup_tips(_home(two, {"a": {"z_m": 2.4}, "b": {"z_m": 0.4}}))
    monkeypatch.setattr(fabric_truth, "metre_gauge", lambda store: {"m_per_unit": 0.01})
    assert C.setup_tips(_home(two, same)) == ["floor_heights", "receiver_heights"]
    # A bungalow is asked about neither height; no plan, no scale to ask for.
    monkeypatch.setattr(fabric_truth, "metre_gauge", lambda store: None)
    assert C.setup_tips(_home([{"id": "main"}], same)) == ["scale"]
    assert C.setup_tips(_home(two, {"a": {}}, maps=False)) == ["floor_heights"]
    assert C.setup_tips(_home(two, {"a": {}, "b": {}}, maps=False)) == ["floor_heights", "receiver_heights"], "none given counts as one height"
    # Review 2026-11-11: one indoor floor and Outside is a bungalow, as Setup says ("One floor: nothing to set here");
    # by id or by name, as setup_status.indoorFloors reads it.
    for out in ({"id": "__outside__"}, {"id": "yard_floor", "name": "Garden"}):
        assert C.setup_tips(_home([{"id": "main"}, out], same, maps=False)) == []
    assert C.setup_tips(_home([{"id": "main"}, {"id": "up"}, {"id": "__outside__", "floor_to_floor_m": 3.0}], same, maps=False)) == [
        "floor_heights", "receiver_heights"], "an outdoor height is no storey's height"
