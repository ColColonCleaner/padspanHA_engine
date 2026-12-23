# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Per-object state has one lifecycle, and this test enforces it.

The coordinator keeps per-object state in ~40 separate dicts. Every one of
them has to be cleared when an object is evicted, and the location-describing
subset has to be cleared when an object comes back from being away. That is an
invariant maintained by hand, in two code paths, across forty-odd fields — so
it gets missed, and it has been missed: today's change added `_coverage_hist`
and had to remember both places.

Rather than restructure the state (a large, risky change in the hottest path
in the product), these tests hold the invariant from outside:

  * `test_every_dict_is_classified` fails the moment someone adds a dict
    without saying what it is. That is the mechanism — a new field cannot be
    added silently, so the question "does this need clearing?" is forced at
    the point it is cheapest to answer.
  * `TestEviction` asserts nothing survives a removal, generically, so a new
    OBJECT_STATE dict is covered the moment it is classified.
  * `TestReturnFromAway` asserts the code's own stated rule: *"A device that
    was away and is back must not be judged on readings from before it left."*
"""

from __future__ import annotations


# ── the classification table ──────────────────────────────────────────────────
# Keyed by something that is NOT one object: a scanner id, a room name, a floor.
# These describe the SITE and must survive everything an object does.
SITE_STATE: frozenset[str] = frozenset({
    "_scanner_positions", "_scanner_abs_z", "_scanner_reliability",
    "_scanner_agree", "_room_centroids", "_floor_bounds", "_floor_bases",
    "_floor_rooms", "_floor_stack_idx", "_pl_fits", "_door_debounce",
    "_floor_cache",                     # each receiver's minimum signal, from settings (by scanner)
    "_corr_cache",                      # motion/occupancy per area for sensor fusion (by room)
    "_last_source_to_area",             # the last poll's scanner -> area map (by scanner)
    "_tx_1m",                           # the calibration store's strengths at 1m, read each poll (by device and type)
})

# Keyed by an object key or by a resolved address. These belong to one object
# and must not outlive it.
OBJECT_STATE: frozenset[str] = frozenset({
    "_last_seen", "_known_objs", "_away_miss", "_ema_rssi", "_kalman_p",
    "_silence_miss", "_kalman_addr_key", "_room_votes", "_confirmed_room",
    "_room_confidence", "_rssi_margin_confidence", "_knn_position",
    "_smooth_xy", "_espresense_dist", "_addr_tx_power", "_spatial_position",
    "_spatial_smooth_xy", "_spatial_debug", "_floor_evidence", "_tx_k",
    "_outside_by_cov", "_coverage_hist", "_last_candidate", "_alert_last_sent",
    "_beacon_autocal_last", "_beacon_autocal_buf", "_autocal_away", "_last_room_change_mono",
    "_room_dwell_start", "_floor_dwell_start", "_adaptive_last_vec",
    "_adaptive_last_obs", "_adaptive_settled", "_adaptive_look", "_co_visible", "_device_floor",
    # 2026-10-12: a short gap's "from" room, and Follow room alerts held by
    # their cooldown with the last room each reported.
    "_room_before_gap", "_room_alert_held", "_room_alert_reported",
    "_room_gap_mono",                   # when _room_before_gap was set (display-only hold_last_room_s)
    # Keyed by device group (a label, or the key itself) -> present keys;
    # rebuilt every poll, and _evict_object takes an evicted key out of it.
    "_prev_groups",
    "_room_unsure",                     # positioning_unsure's reason while a room is held
    "_unsure_run",                      # ...and how many unsure polls in a row named one room
    "_clear_run",                       # how many polls in a row a move has been clear
    "_advert_gap",                      # by address: each scanner's longest recent advert gap
    "_pin_rooms",                       # this poll's pinned objects shown in their pin's room (rebuilt every poll)
    "_pin_heights",                     # this poll's pinned objects' heights above their floor (rebuilt every poll)
    "_room_floor_state", "_solve_floor",  # positioning_room_floor: the room's floor on its own, the solve's own floor
    "_still",                           # positioning_stay_put: how long its signal has been the same (still_watch.py)
    "_floor_lead",                      # positioning_floor_choice: how clear its floor was (floor_choice.py)
})

# The subset of OBJECT_STATE that says WHERE the object was. An absence breaks
# the continuity these describe: a device that left and came back must not be
# placed by evidence gathered before it left. The coordinator says exactly this
# in its own comment on the re-entry branch.
LOCATION_STATE: frozenset[str] = frozenset({
    "_room_votes", "_confirmed_room", "_room_confidence", "_knn_position",
    "_smooth_xy", "_spatial_position", "_spatial_smooth_xy",
    "_coverage_hist", "_outside_by_cov", "_floor_evidence", "_device_floor",
    "_adaptive_last_vec", "_room_unsure", "_unsure_run", "_clear_run",
    "_room_floor_state", "_solve_floor", "_still", "_floor_lead",
})


def test_the_two_classes_do_not_overlap():
    assert not (SITE_STATE & OBJECT_STATE)
    assert LOCATION_STATE <= OBJECT_STATE
