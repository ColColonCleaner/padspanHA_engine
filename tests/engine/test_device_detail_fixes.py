# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the 2026-11-02 review of device detail found. See tests/js/device_detail_fixes.mjs
for the browser's half."""

from __future__ import annotations

from padspan_engine import ble_enrichment as BE


def test_every_shape_of_the_payload_gets_the_same_answer() -> None:
    raw = bytes([0x12, 0x19, 0x20, *[0x11] * 24])
    assert BE.apple_number_only(raw) and BE.apple_number_only(list(raw)) and BE.apple_number_only(raw.hex())
    assert not BE.apple_number_only(None) and not BE.apple_number_only("")
