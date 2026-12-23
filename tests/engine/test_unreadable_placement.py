# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A record that is not a placement.

Pre-R1 `ws_fabric_map_transform_set` stored the client's dict verbatim, so a
payload carrying `scale_x_m: null` reached disk. Every consequence of that was
silence:

    placement_disagreement_m    returns None — `float(None)` is a TypeError
    placements_agree            None read as "nothing to repair"
    map_geometry_faults         `if sx <= 0 or sy <= 0: continue`
    measure_world_gauge           skips it, so the install has no anchor
    map_geometry_faults         ...and returned [] for want of one

So the ONE record that is provably broken was the one record reported as fine,
and on an install whose only measured map was that one, the diagnostic written
to find broken records was silenced by the breakage it was written to find.

A5 fixed the writer. It did not repair the records already on disk, and a
marker-guarded migration step never gets another turn — so this is a step of
its own, with its own marker.

The invariant: **a stored placement either places the map or says nothing.**
A record with neither scale says nothing, which is what an unmeasured map
looks like and what the writer now leaves behind when a payload's scale is
unusable. A record that names part of a placement it cannot deliver is
corrupt, and corrupt is loud.
"""

from __future__ import annotations

import pytest


from padspan_engine import fabric_truth

_GOOD = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
         "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0}

# Every shape a record has actually been found in, or can reach through a
# websocket payload that is a dict of whatever the client sent.
_CORRUPT = [
    ("scale_x null", {**_GOOD, "scale_x_m": None}),
    ("scale_y null", {**_GOOD, "scale_y_m": None}),
    ("scale is words", {**_GOOD, "scale_x_m": "twenty"}),
    ("scale is empty text", {**_GOOD, "scale_x_m": ""}),
    ("scale zero", {**_GOOD, "scale_x_m": 0.0}),
    ("scale negative", {**_GOOD, "scale_x_m": -20.0}),
    ("origin null", {**_GOOD, "origin_x_m": None}),
    ("rotation a string", {**_GOOD, "rotation_rad": "north"}),
    ("scale not a number", {**_GOOD, "scale_y_m": float("nan")}),
    ("scale infinite", {**_GOOD, "scale_y_m": float("inf")}),
]
_IDS = [c[0] for c in _CORRUPT]


# ── the predicate ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("_name,t", _CORRUPT, ids=_IDS)
def test_a_record_that_cannot_be_read_is_not_a_placement(_name, t) -> None:
    assert not fabric_truth.placement_is_readable(t)


@pytest.mark.parametrize("_name,t", _CORRUPT, ids=_IDS)
def test_and_it_does_not_agree_with_anything(_name, t) -> None:
    """`d is None` used to mean "nothing to repair". It means "unreadable"."""
    assert not fabric_truth.placements_agree(t, _GOOD)
    assert not fabric_truth.placements_agree(_GOOD, t)


def test_a_good_record_is_readable() -> None:
    """The control, so the predicate cannot pass by refusing everything."""
    assert fabric_truth.placement_is_readable(_GOOD)
    assert fabric_truth.placement_is_readable({"scale_x_m": 3, "scale_y_m": 2})
    assert fabric_truth.placements_agree(_GOOD, dict(_GOOD))


def test_a_numeric_string_is_the_number_it_says_and_not_a_fault() -> None:
    """`float("20")` is 20.0 and every reader in this codebase floats before
    it compares, so a JSON round-trip that quoted the scale places the map in
    exactly the same spot. Asked through the evaluator rather than by type, so
    the predicate answers what the readers actually do."""
    quoted = {**_GOOD, "scale_x_m": "20", "origin_y_m": "0"}
    assert fabric_truth.placement_is_readable(quoted)
    assert fabric_truth.placements_agree(quoted, _GOOD)


def test_a_record_with_no_scale_at_all_says_nothing_rather_than_lying() -> None:
    """The distinction the fault rests on.

    NEITHER scale is what an unmeasured map looks like and what the transform
    writer deliberately leaves behind — it is not corruption and must not be
    reported as any. It still is not a placement, so it still cannot agree.
    """
    silent = {"origin_x_m": 0.0, "origin_y_m": 0.0, "rotation_rad": 0.0}
    assert not fabric_truth.placement_is_readable(silent)
    assert not fabric_truth.placements_agree(silent, _GOOD)
