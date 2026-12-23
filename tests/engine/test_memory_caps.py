# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Issue #91 and the low-memory switch: what PadSpan holds and works on
next to a busy street.

The report (HA Green, four proxies): ~4,982 objects held, 4,969 of them
unidentified, 214 heard in the last 10 s — and every one went through the
full per-object pipeline every poll, Core CPU 3.6% -> 13.9%. Alongside: an
ID cache that thrashed past ~1,000 devices and gave each stranger a new ID
every build, which Lost & Found read as a new departure and kept forever.
"""

from __future__ import annotations

import pytest
from padspan_engine.findmy import _payload_bytes, parse_findmy


# ── Find My parsing ───────────────────────────────────────────────────────────

class TestPayloadCache:
    @pytest.mark.parametrize("value", ["0x12 0x19 0x10", "121910", "0x12,0x19,0x10", " 121910 "])
    def test_every_string_shape_reads_the_same(self, value):
        assert _payload_bytes(value) == b"\x12\x19\x10"

    def test_bad_hex_is_still_none(self):
        assert _payload_bytes("zz") is None
        assert _payload_bytes("0xzz") is None

    def test_parse_hands_out_its_own_dict(self):
        md = {"76": "0x12 0x19 0x10"}
        a, b = parse_findmy(md), parse_findmy(md)
        assert a == b and a is not b
        a["status"] = 0
        assert parse_findmy(md)["status"] == 0x10
