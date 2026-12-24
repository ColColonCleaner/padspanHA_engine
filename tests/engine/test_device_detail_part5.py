# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""One name, maker and type for each device, what it is, and the limits on reading it.

Byte strings marked "house" are as heard at a real house on 2026-11-02, with key
bytes cut. See tests/js/device_lists.mjs for how the lists gather them.
"""

from __future__ import annotations
from padspan_engine import snapshot_builder as SB


def _hex(*body):
    return " ".join(f"0x{b:02X}" for b in body)
TETHER = bytes([0x0D, 0x04, 0xAA, 0xBB, 0xCC, 0xDD])


def test_history_kept_by_an_older_version_is_scrubbed():
    cache = {"ble:X": {"kind": "ble", "address": "X", "manufacturer_data": {"76": _hex(*TETHER), "117": _hex(*TETHER)}}}
    SB._reenrich_history(cache)
    assert cache["ble:X"]["manufacturer_data"] == {"76": _hex(0x0D, 0x04, 0, 0, 0, 0), "117": _hex(*TETHER)}
