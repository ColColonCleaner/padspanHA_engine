# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The name of PadSpan's own Home Assistant device for a tracked object, and the
receiver name in a per-receiver distance sensor.

A label that holds only the object's address carries no name. A stored label
of that form made each tracked SwitchBot meter's device read as its address,
while the snapshot's best_name already held the meter's Home Assistant name.
"""

from __future__ import annotations
from padspan_engine.ws_common import radio_names_by_source


def test_radio_names_by_source_takes_each_display_name():
    radios = [{"source": "90:A9:5A:5A:5A:0C", "display_name": "Kitchen Kiosk"},
              {"source": "90:AA:5A:5A:5A:0E", "display_name": "90:AA:5A:5A:5A:0E"},
              {"source": "kitchen_proxy"}, {"display_name": "No source"}]
    assert radio_names_by_source(radios) == {"90:A9:5A:5A:5A:0C": "Kitchen Kiosk"}
