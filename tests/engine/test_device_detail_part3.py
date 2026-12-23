# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""One name, maker and type for each device, what it is, and the limits on reading it.

Byte strings marked "house" are as heard at a real house on 2026-11-02, with key
bytes cut. See tests/js/device_lists.mjs for how the lists gather them.
"""

from __future__ import annotations
from types import SimpleNamespace
from padspan_engine.ws_common import radio_display


# ── n11: receiver names ───────────────────────────────────────────────────────

def _dev(name=None, by_user=None, **over):
    return SimpleNamespace(name=name, name_by_user=by_user, **over)


def test_a_receiver_has_one_name_with_no_address_tail():
    scanner = _dev("BLE-white3dprintedBOX (1C:DB:D4:74:D7:1E)")
    assert radio_display({"source": "x"}, scanner) == ("BLE-white3dprintedBOX", "ha")


def test_a_name_set_on_the_esphome_device_wins():
    scanner = _dev("TTGO BLE-Phonetracker (24:62:AB:F9:97:EE)")
    assert radio_display({"source": "x"}, scanner, _dev("Tracker TTGO BLE-Busyness")) == ("Tracker TTGO BLE-Busyness", "ha")
    assert radio_display({"source": "x"}, scanner, _dev("Tracker", "Shed")) == ("Shed", "ha_user")
    assert radio_display({"source": "x"}, _dev("S (24:62:AB:F9:97:EE)", "On scanner"), _dev("Tracker")) == ("On scanner", "ha_user")
