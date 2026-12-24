# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard, Furnish's floors and walls (the owner's item 22, 2026-11-23):
each room's floor material and wall colours, and each floor's outside wall
colour, in the 3D file's "rooms" and "floors" (house3d_store.py).

Held here: what a Save may hold (a material from the short list, or another
short word a newer version wrote, kept; colours as #rrggbb; a wall by its
number), each entry the editor's whole while a newer version's keys stay; a
Save at Pro by any user; the file read back after a restart; a PadSpan backup
carrying them and a restore bringing them back; nothing chosen, nothing in
the file; and the opt-in report's words (counts only, never a room or a
colour). tests/test_live_aboard_finish.py runs the screens.
"""

from __future__ import annotations

import pytest

from padspan_engine import house3d_store as H

_DEN = {"floor": "wood", "wall": "#3f6e8c", "walls": {"0": "#aa3322", "2": "#ffffff"}}


# ═══ what a Save may hold ════════════════════════════════════════════════════

def test_a_rooms_floor_and_walls_and_a_floors_outside_walls_are_kept() -> None:
    out = H.apply_edit(H.empty(), {"rooms": {"Den": dict(_DEN), "Hall": {"floor": "light_wood"}},
                                   "floors": {"main": {"outside": "#C8B89A"}}})
    assert out["rooms"] == {"Den": _DEN, "Hall": {"floor": "light_wood"}}
    assert out["floors"] == {"main": {"outside": "#c8b89a"}}, "colours kept in lower case"
    assert set(H.FLOOR_MATERIALS) == {"wood", "light_wood", "tile", "stone", "carpet", "concrete"}
    for m in H.FLOOR_MATERIALS:
        assert H.apply_edit(H.empty(), {"rooms": {"Den": {"floor": m}}})["rooms"]["Den"] == {"floor": m}


@pytest.mark.parametrize("section, key, entry", [
    ("rooms", "Den", {"floor": "Wood"}),                     # not a short lowercase word
    ("rooms", "Den", {"floor": 3}),
    ("rooms", "Den", {"wall": "blue"}),
    ("rooms", "Den", {"wall": "#12345"}),
    ("rooms", "Den", {"walls": {"0": "#zzzzzz"}}),
    ("rooms", "Den", {"walls": {"-1": "#ffffff"}}),
    ("rooms", "Den", {"walls": {"200": "#ffffff"}}),
    ("rooms", "Den", {"walls": {}}),
    ("rooms", "Den", {"walls": ["#ffffff"]}),
    ("rooms", "Den", {"ceiling": "#ffffff"}),                # not the editor's
    ("rooms", "Den", {}),
    ("rooms", "Den", "wood"),
    ("rooms", "x" * 101, {"floor": "wood"}),
    ("rooms", "Den\n", {"floor": "wood"}),
    ("floors", "main", {"outside": "white"}),
    ("floors", "main", {"outside": "#ffffff", "inside": "#000000"}),
    ("floors", "main", {}),
])
def test_anything_else_is_refused_and_nothing_changes(section, key, entry) -> None:
    base = H.apply_edit(H.empty(), {"rooms": {"Den": dict(_DEN)}})
    with pytest.raises(H.EditError):
        H.apply_edit(base, {section: {key: entry}})
    assert base["rooms"] == {"Den": _DEN}


def test_a_newer_versions_material_and_keys_stay() -> None:
    """A material this version does not know (a short word) is kept, and drawn
    as the room's colour; keys a newer version added to an entry stay through
    this version's Save, which owns only floor, wall and walls."""
    newer = {**H.empty(), "rooms": {"Den": {"floor": "marble", "trim": "#111111"}}, "floors": {"main": {"outside": "#222222", "roof": "slate"}}}
    out = H.apply_edit(newer, {"rooms": {"Den": {"floor": "terrazzo", "wall": "#333333"}}, "floors": {"main": {"outside": "#444444"}}})
    assert out["rooms"]["Den"] == {"floor": "terrazzo", "wall": "#333333", "trim": "#111111"}
    assert out["floors"]["main"] == {"outside": "#444444", "roof": "slate"}
    gone = H.apply_edit(out, {"rooms": {"Den": None}, "floors": {"main": None}})
    assert gone["rooms"] == {"Den": {"trim": "#111111"}} and gone["floors"] == {"main": {"roof": "slate"}}


def test_each_entry_is_the_editors_whole_and_none_removes_it() -> None:
    a = H.apply_edit(H.empty(), {"rooms": {"Den": dict(_DEN)}, "floors": {"main": {"outside": "#c8b89a"}}})
    b = H.apply_edit(a, {"rooms": {"Den": {"wall": "#3f6e8c"}}})         # floor and walls left out: they go
    assert b["rooms"] == {"Den": {"wall": "#3f6e8c"}}
    c = H.apply_edit(b, {"rooms": {"Den": None}, "floors": {"main": None}})
    assert c["rooms"] == {} and c["floors"] == {}
    assert H.apply_edit(c, {"rooms": {"Gone": None}})["rooms"] == {}, "removing what is not there is no change"


def test_nothing_chosen_nothing_in_the_file() -> None:
    """A new house and a file from before: no finish sections at all (absent is none chosen, and a file from before
    keeps its bytes through a save that sets nothing), counted as none."""
    assert "rooms" not in H.empty() and "floors" not in H.empty()
    old = H.normalise({"schema": 1, "pieces": {}, "openings": {}, "lights": {}, "devices": {}, "figures": {}, "rails_chosen": True})
    assert "rooms" not in old and "floors" not in old
    assert H.normalise({**old, "rooms": "junk"})["rooms"] == {}   # present but broken: read as empty
