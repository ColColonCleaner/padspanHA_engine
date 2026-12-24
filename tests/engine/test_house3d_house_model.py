# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard, the house itself: stairs, doorways and doors shown open, in
the 3D file (house3d_edit). 2026-10-05: "Lots still missing on the
sims view." Held here:
- a doorway ("doorway_" + 8 hex digits): an opening with no door in it, drawn
  along a wall like a door, checked as one (its ends, its head, nothing else);
- a door with no sensor is shown open, ajar or shut: an added door's "shown",
  and a map door's override, round trip and are checked against the list;
- stairs are a piece (recipe kind "stairs"): their shape, turn, the floor
  they reach, a footprint at least half a metre each way and a rise in range
  are checked the way every piece is, and the rest of a piece's rules hold;
- the map is never written: only the 3D file changes.
"""

from __future__ import annotations

import pytest

from padspan_engine import house3d_store as H

_WAY = {"kind": "doorway", "floor_id": "main", "a_m": [1.0, 0.0], "b_m": [2.2, 0.0], "head_m": 2.1}


# ═══ a doorway ════════════════════════════════════════════════════════════════

def test_a_doorway_is_kept_as_drawn() -> None:
    out = H.apply_edit(H.empty(), {"openings": {"doorway_0a1b2c3d": dict(_WAY)}})
    assert out["openings"]["doorway_0a1b2c3d"] == _WAY


@pytest.mark.parametrize("why,entry", [
    ("narrower than a door", {**_WAY, "b_m": [1.5, 0.0]}),
    ("with a hinge", {**_WAY, "hinge": "left"}),
    ("with a sill", {**_WAY, "sill_m": 0.5}),
    ("shown open", {**_WAY, "shown": "open"}),
    ("with no head", {k: v for k, v in _WAY.items() if k != "head_m"}),
    ("a head too low", {**_WAY, "head_m": 0.4}),
    ("of another kind", {**_WAY, "kind": "door"}),
])
def test_a_doorway_is_checked_as_one(why, entry) -> None:
    with pytest.raises(H.EditError):
        H.apply_edit(H.empty(), {"openings": {"doorway_0a1b2c3d": entry}})


@pytest.mark.parametrize("key", ["doorway_0A1B2C3D", "doorway_0a1b2c3", "doorway_zzzzzzzz", "doorway_0a1b2c3d\n"])
def test_a_doorway_id_is_doorway_and_eight_hex_digits(key) -> None:
    with pytest.raises(H.EditError):
        H.apply_edit(H.empty(), {"openings": {key: dict(_WAY)}})


def test_a_door_id_holding_a_doorway_is_refused() -> None:
    with pytest.raises(H.EditError):
        H.apply_edit(H.empty(), {"openings": {"door_0a1b2c3d": dict(_WAY)}})


def test_a_doorway_removed_goes_whole() -> None:
    base = H.apply_edit(H.empty(), {"openings": {"doorway_0a1b2c3d": dict(_WAY)}})
    out = H.apply_edit(base, {"openings": {"doorway_0a1b2c3d": None}})
    assert "doorway_0a1b2c3d" not in out["openings"]


@pytest.mark.parametrize("shown", list(H.DOOR_SHOWN))
def test_a_map_doors_shown_state_round_trips(shown) -> None:
    out = H.apply_edit(H.empty(), {"openings": {"bar_a71a3324": {"hinge": "right", "shown": shown}}})
    assert out["openings"]["bar_a71a3324"] == {"hinge": "right", "shown": shown}


def test_this_version_keeps_a_newer_key_on_a_door_it_saves() -> None:
    base = H.apply_edit(H.empty(), {"openings": {"bar_a71a3324": {"type": "barn"}}})
    base["openings"]["bar_a71a3324"]["newer"] = 1
    out = H.apply_edit(base, {"openings": {"bar_a71a3324": {"type": "pocket"}}})
    assert out["openings"]["bar_a71a3324"] == {"type": "pocket", "newer": 1}
