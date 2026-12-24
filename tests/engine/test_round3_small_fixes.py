# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Round 3 small fixes (2026-10-12): Traceback distance, Forensics count and
search race, scene rules, dump_devices, deleting a PadSpan device."""

from __future__ import annotations
from unittest.mock import MagicMock


def test_forensics_keeps_a_frequent_visitor_for_the_whole_retention():
    """A fixed 50-session cap dropped a car that visits four times a day after
    12 days, inside a 30-day retention, and the search then called the list
    complete. The cap grows with the retention chosen."""
    from unittest.mock import AsyncMock
    from padspan_engine.forensics_store import ForensicsStore
    s = ForensicsStore.__new__(ForensicsStore)
    s.engine = MagicMock(); s.store = AsyncMock(); s.addrs = {}; s._dirty = False; s._last_save_ts = 0.0
    car = "AA:BB:CC:DD:EE:01"
    day0 = 1_760_000_000
    s.prune(30, now=day0)                      # the 60 s tick sets the cap from the retention
    for d in range(20):
        for visit in range(4):
            start = day0 + d * 86400 + visit * 6 * 3600
            for m in range(3):
                s.record_sightings([{"address": car, "rssi": -70, "source": "s1", "age_s": 1}], now=start + m * 60)
    s.prune(30, now=day0 + 20 * 86400)
    assert len(s.addrs[car]["sessions"]) == 80
    assert [x["address"] for x in s.query(day0 + 3 * 86400, day0 + 4 * 86400)] == [car]
