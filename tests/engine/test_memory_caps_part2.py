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

import datetime as dt
from unittest.mock import AsyncMock, MagicMock
from padspan_engine.bluetooth_live import BluetoothLive, _Adv


def _mac(i: int) -> str:
    return "AA:BB:CC:{:02X}:{:02X}:{:02X}".format((i >> 16) & 0xFF, (i >> 8) & 0xFF, i & 0xFF)


class TestBluetoothCacheCap:
    def test_over_the_cap_the_longest_unheard_go(self):
        bl = BluetoothLive(MagicMock())
        now = dt.datetime(2026, 10, 12, tzinfo=dt.timezone.utc)
        for i in range(50):
            seen = now - dt.timedelta(seconds=50 - i)
            bl._seen_by_source[_mac(i)] = {"p1": _Adv(record={}, seen=seen)}
            bl._rssi_samples[_mac(i)] = {}
        bl.cache_max_addrs = 20
        bl._cap_addresses(now)
        assert len(bl._seen_by_source) == 18
        assert _mac(0) not in bl._seen_by_source and _mac(49) in bl._seen_by_source
        assert set(bl._rssi_samples) == set(bl._seen_by_source)

    def test_no_cap_by_default(self):
        bl = BluetoothLive(MagicMock())
        now = dt.datetime(2026, 10, 12, tzinfo=dt.timezone.utc)
        for i in range(50):
            bl._seen_by_source[_mac(i)] = {"p1": _Adv(record={}, seen=now)}
        bl._cap_addresses(now)
        assert bl.cache_max_addrs == 0 and len(bl._seen_by_source) == 50
