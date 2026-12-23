# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the 2026-11-02 review of device detail found. See tests/js/device_detail_fixes.mjs
for the browser's half."""

from __future__ import annotations

import pytest
from padspan_engine import device_detail as DD


# ── Hashes, a record cut short ──────────────────────────────────────────

@pytest.mark.parametrize("block,kept", [
    (bytes([0x05, 0x12, *[0] * 8, 0x01, 0xAA, 0xAA, 0xBB, 0xBB]), 2),     # AirDrop, tail lost
    (bytes([0x0F, 0x11, 0xC0, 0x08, 0xAA, 0xBB, 0xCC]), 4),               # Nearby Action keeps flags and type
    (bytes([0x0D, 0x08, 0xAA, 0xBB]), 2),                                 # Tethering Target
    (bytes([0x10, 0x40, 1, 2, 3, 0x05, 0x12, 0xAA, 0xBB]), 2),            # AirDrop after another's bad length
])
def test_a_record_cut_short_is_zeroed_to_the_end(block, kept) -> None:
    out = DD.scrub_apple_block(block)
    assert len(out) == len(block) and out[:kept] == block[:kept]
    assert not any(out[kept:]), out.hex()


def test_a_record_cut_short_after_a_whole_one_leaves_that_one_alone() -> None:
    whole = bytes([0x10, 0x02, 0x77, 0x88])
    out = DD.scrub_apple_block(whole + bytes([0x05, 0x12, 0xAA, 0xBB]))
    assert out == whole + bytes([0x05, 0x12, 0, 0])


@pytest.mark.parametrize("block", [
    bytes([0x12, 0x19, 0x10, 0x47, 0x42]),     # Find My cut short: a key, and findmy.py reads its status
    bytes([0x10, 0x02, 0x77, 0x88]),
    bytes([0x10, 0x02, 0x77, 0x88, 0x05]),     # a lone type byte holds nothing
    b"",
])
def test_what_holds_no_hash_is_returned_as_it_came(block) -> None:
    assert DD.scrub_apple_block(block) == block
