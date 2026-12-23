# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Outside, by the site's indoor coverage envelope — docs/outside-attribution-plan.md.

A device on the property but not in the building is heard by every indoor
scanner faintly; the strongest of several faint readings is a perimeter room,
so a parked vehicle lived in a closet. What is always true of an outside
device on a covered site is that NO scanner hears it well, and the site can
measure that about itself from its own calibration.
"""

from __future__ import annotations

from custom_components.padspan_ha.presence_rules import (
    COVERAGE_WINDOW_POLLS,
    coverage_evidence,
    COVERAGE_MIN_POINTS,
    indoor_coverage_floor,
    is_outdoor_floor,
    modelled_coverage_floor,
    outdoor_attribution,
    outside_by_coverage,
)


def _pt(floor, *rssis):
    return {"floor_id": floor, "scanner_readings": [{"source": f"s{i}", "mean_rssi": r} for i, r in enumerate(rssis)]}


def test_a_faint_device_heard_by_the_shed_is_in_the_shed_not_the_closet() -> None:
    """The Bronco. Every indoor scanner hears it faintly through the walls;
    the strongest faint one is a perimeter room. Below the site's coverage
    floor, with an outdoor scanner hearing it, it is attributed outdoors —
    and stays there through the vote."""
    from tests.test_presence_coordinator import _make_coordinator, _VOTE_WINDOW

    coord = _make_coordinator()
    coord._coverage_floor = -80.0
    src_area = {"closet": "Bedroom Closet", "entry": "Entry", "shed": "Richard's Shed"}
    src_floor = {"closet": "main", "entry": "main", "shed": "__outside__"}
    readings = {"AA:BB": {"closet": -87.0, "entry": -93.0, "shed": -98.0}}
    for _ in range(_VOTE_WINDOW + 1):
        coord._smooth_room("bronco", "AA:BB", readings, src_area, source_to_floor=src_floor)
    assert coord._confirmed_room.get("bronco") == "Richard's Shed"
    assert coord._outside_by_cov.get("bronco") is True
    assert coord._spatial_debug.get("bronco", "").startswith("outside_by_coverage")

    # Carried indoors: heard well again → back to the vote's indoor answer.
    # The Kalman filter climbs, the outside state leaves its band, and the
    # indoor↔outdoor step is the vote's most guarded one — so it takes a few
    # windows, as it should for a real move.
    strong = {"AA:BB": {"closet": -58.0, "entry": -75.0, "shed": -99.0}}
    for _ in range(4 * _VOTE_WINDOW):
        coord._smooth_room("bronco", "AA:BB", strong, src_area, source_to_floor=src_floor)
    assert coord._outside_by_cov.get("bronco") is False
    assert coord._confirmed_room.get("bronco") == "Bedroom Closet"


def test_below_the_floor_with_no_outdoor_evidence_changes_nothing() -> None:
    from tests.test_presence_coordinator import _make_coordinator, _VOTE_WINDOW

    coord = _make_coordinator()
    coord._coverage_floor = -80.0
    src_area = {"closet": "Bedroom Closet", "entry": "Entry"}
    src_floor = {"closet": "main", "entry": "main"}
    readings = {"AA:BB": {"closet": -87.0, "entry": -93.0}}
    for _ in range(_VOTE_WINDOW + 1):
        coord._smooth_room("bronco", "AA:BB", readings, src_area, source_to_floor=src_floor)
    assert coord._outside_by_cov.get("bronco") is True          # the state is known…
    assert coord._confirmed_room.get("bronco") == "Bedroom Closet"   # …but nothing is invented


# ── The evidence window ──────────────────────────────────────────────────────
# The rule reads the strongest scanner still inside the silence grace. When the
# scanner that hears a device best goes quiet, that value does not degrade — it
# drops to the next-best, which can be 25-30 dB lower, and crosses the floor in
# one poll. Scanners are shared, so every device whose best hearer went quiet
# flips in the SAME poll: a whole house outside at once, then back next poll.
#
# Deciding from a trailing max instead makes that impossible, and makes the
# rule deliberately asymmetric: slow to claim a device left (it disables the
# indoor solve), immediate to bring it back (which costs nothing).

FLOOR = -84.0


def _drive(readings, *, floor=FLOOR):
    """Feed per-poll best readings through window + rule, as the coordinator does."""
    hist, out, verdicts = None, False, []
    for r in readings:
        hist, best_recent = coverage_evidence(hist, r)
        out = outside_by_coverage(best_recent, floor, out)
        verdicts.append(out)
    return verdicts
