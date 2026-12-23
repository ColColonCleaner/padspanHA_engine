"""Start with a rough house from your Home Assistant rooms (starter_house.py, ws_maps.ws_maps_starter_house).

The owner's gap pick 1 (2026-11-23): with no drawing, one box room per Home Assistant area, laid out per floor, named
as its area, sized by a guess from its devices, on a blank floor marked as a rough start. The layout is pure and tested
as such; the command runs in the REAL maps, model, fabric and calibration stores, on disk, with a synthetic house (no
real house's areas or plans are in the repo). Never calibration; never a room or a plan that is already there; a second
press makes nothing.
"""
from __future__ import annotations
from types import SimpleNamespace


# ═══ the boxes never block the plan path (coordinator, 2026-11-24) ═══════════
# Untouched boxes are placeholders there: "Let Claude draw your rooms" is still offered once a real plan is uploaded
# for the floor, Edit opens on Rooms (the JS harness), Setup's rooms step is still to do; a reshaped box is a room.
# They stay rooms for positioning and devices (the fabric is not touched by any of this).

_BOX = [[1.0, 1.0], [4.5, 1.0], [4.5, 4.5], [1.0, 4.5]]


def test_a_real_plans_trace_wins_over_a_box_however_old_the_rough_plan_is():
    """The floor's layout takes a room name from the oldest plan that traces it. A box is no trace (the rough plan's
    room_bounds are empty), so a real plan's trace is the room's candidate even beside an older rough plan; a room
    the person traced ON the rough plan is a real trace, and the existing rule stands."""
    from padspan_engine import fabric_truth as FT
    tf = {"s1": {"scale_x_m": 10.0, "scale_y_m": 8.0, "origin_x_m": 0.0, "origin_y_m": 0.0, "rotation_rad": 0.0, "shear_rad": 0.0},
          "r1": {"scale_x_m": 12.0, "scale_y_m": 9.0, "origin_x_m": 0.0, "origin_y_m": 0.0, "rotation_rad": 0.0, "shear_rad": 0.0}}
    mdl = SimpleNamespace(map_transform=lambda mid: tf.get(mid),
                          map_frac_to_metres=lambda fx, fy, mid: FT.placement_metres(tf[mid], fx, fy))
    rough = {"id": "s1", "floor_id": "main", "created": "2026-01-01T00:00:00", "room_bounds": {}, "starter": {"rooms": {"Kitchen": _BOX}}}
    real = {"id": "r1", "floor_id": "main", "created": "2026-11-24T00:00:00",
            "room_bounds": {"Kitchen": {"type": "poly", "points": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5], [0.1, 0.5]]}}}
    got = FT.rooms_from_transforms([rough, real], mdl)
    assert got["Kitchen"]["source_map_id"] == "r1"
    traced = dict(rough, room_bounds={"Kitchen": {"type": "poly", "points": [[0.2, 0.2], [0.4, 0.2], [0.4, 0.4]]}})
    assert FT.rooms_from_transforms([traced, real], mdl)["Kitchen"]["source_map_id"] == "s1", "a trace on the rough plan is a trace"
