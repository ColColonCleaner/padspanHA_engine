# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A device's height lives in its one placement record.

2026-10-05: "Device placement on atlas is good until we get to sims,
needs same information store, but needs to be a tool to add the third
dimension for the sims view, height mostly. Same dataset, just extra info."

light_positions_m[eid] (every placed device: lights, fans, motion,
temperature and the rest, locks) takes an optional z_m: metres above its
floor, 0 to MAX_HEIGHT_M, to the centimetre (as a scanner's). Fixed beacons'
records take the same. Held here:
- fabric_light_position_set takes an optional z_m; a save without it keeps
  the stored one (a drag never wipes a height); only null clears it;
- fabric_light_height_set changes the height alone (x/y untouched), on the
  same tier gate and through the same fabric write, one write for many, all
  or nothing;
- the same for fixed beacons;
- validation: NaN and infinity refused, out of range clamped, a stray value
  in a stored record never kept;
- backups and restores keep it;
- presence and positioning read exactly what they read before.

The rule that the house model's read hands over the heights out of date (ws_model.model_get) is in
tests/engine/test_fabric_heights.py. Eighteen cases that ran the placement commands for their own rules are in
tests/engine/test_ws_fabric_heights.py. That file also holds the engine form of
`test_a_stored_record_never_carries_a_height_so_an_older_padspan_can_save_it`, which stays here for its check of an
older PadSpan's schema. The other cases here use the commands only to make a state for a rule of the bridge (the
schemas, the registration, the backup and its restore). The case of Reset Spatial Model, which clears each beacon's
height and keeps the lights, is in tests/engine/test_ws_fabric_reset.py.
"""

from __future__ import annotations


# ═══ reading a record with a height ══════════════════════════════════════════

def test_telemetry_and_the_bright_import_read_a_record_with_a_height() -> None:
    """Nothing that reads the records chokes on the new key (an older PadSpan
    re-saving a device simply drops it: it never sends one)."""
    from padspan_engine.bright_import import target_contents
    fab = {"light_positions_m": {"light.a": {"x_m": 1.0, "y_m": 2.0, "floor_id": "main", "z_m": 2.4}}}
    assert target_contents(fab, {}, {}) == ["1 placed light"]
