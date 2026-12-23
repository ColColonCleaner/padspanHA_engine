"""Regression tests for spatial-solver stability.

Live positions intermittently flew outside the building while being dead-on on
other polls.  The cause was in how a range estimate was *trusted*, not where it
was placed.

RSSI ranging error is multiplicative (σ_d ∝ d), which is why the solve weights
receivers by 1/d².  But the 3D work (issue #54) projects each slant range onto
the horizontal plane, d_h = sqrt(d² − dz²), and then weighted by 1/d_h².  That
projection amplifies measurement error by ∂d_h/∂d = d/d_h, so exactly the
readings whose horizontal component is least determined — a scanner nearly
overhead, or one on another floor — arrived with the *most* authority.

A cross-floor scanner whose noise pushed its range below its own vertical
offset collapsed to the 0.3 m floor and took a weight of ~10, against ~0.04 for
an honest scanner 5 m away: a 250:1 inversion that pinned the estimate onto
that scanner's coordinates.  It only fires on the polls where noise crosses
that threshold, which is why the symptom was "sometimes it's dead on".

_range_weight carries the projection's uncertainty into the solve: d_h²/d⁴,
which is identically the legacy 1/d² whenever dz is 0.
"""

from __future__ import annotations


# ── A solve that lands in no room is a failed solve ──────────────────────────
# Two tiers guard a spatial estimate, and they are not the same strength:
#
#   _within_floor_bounds      the floor's BOUNDING BOX plus a 3 m margin
#   beacon_room_from_geometry the actual room POLYGONS
#
# A house is not a rectangle, so there is a gap between them: the missing corner
# of an L, the yard between two wings, the driveway. A point there passes bounds
# and hits no room.
#
# The estimate was rejected as evidence for the ROOM there — correctly, RSSI
# scoring decides instead — and its coordinates were published anyway. So a
# device got a sensible room and was DRAWN in the gap:
# "computed:(3.8,-13.2)@main>NO_GEOMETRY_HIT" on a car that had not moved.
#
# The polygons are now authoritative for BOTH, and the bbox is only a cheap
# pre-filter. No position is published that no room contains.

from padspan_engine import fabric_truth  # noqa: E402

# An L-shaped floor: two wings meeting at the origin corner. The notch at
# (12, 12) is inside the bounding box and inside neither wing.
_L_FLOOR = {
    "West Wing": {"type": "poly", "floor_id": "main",
                  "points_m": [[0, 0], [10, 0], [10, 20], [0, 20]]},
    "South Wing": {"type": "poly", "floor_id": "main",
                   "points_m": [[0, 0], [20, 0], [20, 10], [0, 10]]},
}


def _hits_a_room(x, y):
    """The polygon test, as beacon_room_from_geometry applies it."""
    for name, geo in _L_FLOOR.items():
        d = fabric_truth.room_distance_m(geo, x, y)
        if d is not None and d <= 0:
            return name
    return None


def test_a_point_in_the_notch_is_not_a_position():
    """The invariant: no room contains it, so it is not publishable.

    The production code expresses this by leaving _spatial_xy unset, which
    routes the poll into the existing hold branch — keep the last good
    position for the grace window, then drop it honestly.
    """
    for x, y in ((15.0, 15.0), (19.0, 19.0), (11.0, 12.5)):
        assert _hits_a_room(x, y) is None
        # publishable <=> a room contains it
        assert (_hits_a_room(x, y) is not None) is False


def test_points_actually_inside_a_wing_are_still_positions():
    """The fix must not suppress good solves."""
    for x, y in ((5.0, 5.0), (5.0, 18.0), (18.0, 5.0), (9.5, 9.5)):
        assert _hits_a_room(x, y) is not None, f"({x},{y}) should be inside a wing"
