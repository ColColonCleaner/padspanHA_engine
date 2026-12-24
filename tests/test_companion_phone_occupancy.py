# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A Companion App phone counts as its person in the occupancy estimate (T0389).

With hybrid counting off ("phones only"), the estimate counted IRK phones and
unclaimed phone signals only. A Companion App phone sends a fixed iBeacon and
no IRK, and its label made it a thing, so a house with its owner's phone placed
in the Office said nobody was home. ws_companion.transmitter_ids reads the
transmitter's id for discovery and for the count. _irk_phones counts each
Companion App key as a phone, named by the person who has its tracker, and a
watch on that person joins the same person.

The cases are in the engine's suite: tests/engine/test_companion_phone_occupancy.py holds the moved cases, and
tests/engine/test_ws_occupancy_engine.py holds the cases of companion_phones and of the whole estimate.
"""

from __future__ import annotations

import pytest

from custom_components.padspan_ha import ws_occupancy as O
from custom_components.padspan_ha.ws_companion import transmitter_ids

UUID = "5e5e5e5e-0000-4000-8000-000000000001"
PHONE = f"ibeacon:{UUID}:100:40004"
WATCH = "ibeacon:5e5e5e5e-0000-4000-8000-000000000002:100:40004"
ALEX = {"device_tracker.alex_phone", "device_tracker.samplewatch25"}


def _obj(key, label, room="Office"):
    return {"key": key, "kind": "ibeacon", "user_label": label, "room": room}
