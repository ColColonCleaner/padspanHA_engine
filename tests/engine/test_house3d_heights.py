# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard's heights onto the placement records.

house3d_heights.async_move_heights, on the owner's word (2026-10-05: "same
information store"): a height Live Aboard's file holds for a placed device
whose record has none decided is copied onto the record (a record that has a
height, or Default chosen, keeps it), one fabric write, read back from disk,
after a safety backup the first time. Live Aboard's file is never stripped:
an older PadSpan (rolled back to) still reads its heights there. A device
with no record keeps its height in the file. Idempotent, logged, safe across
a restart, and nothing at all while Live Aboard is off.
"""

from __future__ import annotations
from padspan_engine import house3d_heights as M


def test_the_plan_takes_only_heights_of_placed_devices_not_yet_decided():
    copy_in = M.plan({"lights": {"light.a": {"z_m": "high"}, "light.b": {"kind": "pot"}, "light.e": {"z_m": 2.0}},
                      "devices": {"light.c": {"z_m": 1.0}, "lock.d": {"z_m": 1.0}}},
                     {"light.a": {"x_m": 0}, "light.b": {"x_m": 0}, "light.c": {"x_m": 0}, "light.e": {"x_m": 0}},
                     {"light.e": None})
    assert copy_in == {"light.c": 1.0}, "e: Default decided; d: no record; a: not a height"


def test_the_plan_never_takes_a_height_out_of_date():
    copy_in = M.plan({"lights": {"light.a": {"z_m": 1.6}, "light.b": {"z_m": 2.0}}, "devices": {"sensor.c": {"z_m": 1.0}}},
                     {"light.a": {"x_m": 0}, "light.b": {"x_m": 0}, "sensor.c": {"x_m": 0}}, {}, ["light.a", "sensor.c"])
    assert copy_in == {"light.b": 2.0}
