# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""One name, maker and type for each device, what it is, and the limits on reading it.

Byte strings marked "house" are as heard at a real house on 2026-11-02, with key
bytes cut. See tests/js/device_lists.mjs for how the lists gather them.
"""

from __future__ import annotations
from types import SimpleNamespace
from padspan_engine.ws_common import RadioDeviceIndex, radio_display


# ── n11: receiver names ───────────────────────────────────────────────────────

def _dev(name=None, by_user=None, **over):
    return SimpleNamespace(name=name, name_by_user=by_user, **over)


def test_only_a_scanner_device_takes_its_via_device_s_name():
    idx = RadioDeviceIndex.__new__(RadioDeviceIndex)
    hub = _dev("Hub")
    idx._by_id = {"h": hub}
    assert idx.parent_of(_dev("S", via_device_id="h", connections={("bluetooth", "AA")})) is hub
    assert idx.parent_of(_dev("Node", via_device_id="h", connections={("mac", "AA")})) is None
