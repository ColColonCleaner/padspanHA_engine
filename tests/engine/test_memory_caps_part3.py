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
from unittest.mock import AsyncMock, MagicMock
from padspan_engine.device_registry import _EPHEMERAL_MAX, DeviceRegistry


def _mac(i: int) -> str:
    return "AA:BB:CC:{:02X}:{:02X}:{:02X}".format((i >> 16) & 0xFF, (i >> 8) & 0xFF, i & 0xFF)


def _registry() -> DeviceRegistry:
    """The registry without its Store (which will not take a mock hass)."""
    reg = DeviceRegistry.__new__(DeviceRegistry)
    reg.engine = MagicMock()
    reg._store = MagicMock()
    reg._devices, reg._index = {}, {}
    from collections import OrderedDict
    reg._ephemeral = OrderedDict()
    reg._dirty = False
    return reg


# ── device IDs and Lost & Found ───────────────────────────────────────────────

class TestEphemeralIdsAreStable:
    def test_an_evicted_device_comes_back_with_the_same_id(self):
        reg = _registry()
        first = reg.resolve_or_create("ble:" + _mac(0))
        for i in range(1, _EPHEMERAL_MAX + 10):      # push it out of the cache
            reg.resolve_or_create("ble:" + _mac(i))
        assert reg.resolve("ble:" + _mac(0)) is None
        assert reg.resolve_or_create("ble:" + _mac(0)) == first

    def test_ids_keep_their_shape_and_differ_by_device(self):
        reg = _registry()
        a, b = reg.resolve_or_create(_mac(1)), reg.resolve_or_create(_mac(2))
        assert a != b
        for pid in (a, b):
            assert pid.startswith("ps_") and len(pid) == 15
            int(pid[3:], 16)

    def test_a_key_and_its_ble_form_are_one_device(self):
        assert _registry().resolve_or_create("ble:" + _mac(1)) == \
            _registry().resolve_or_create(_mac(1))
