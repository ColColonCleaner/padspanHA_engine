# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Still things stay where they are (still_watch.py, positioning_stay_put).

A car parked downstairs was shown upstairs for days: its floor was picked afresh every poll from its two loudest
receivers, one swing put it upstairs, and the lead a floor needs to be left again kept it there. Its signal had not
changed all that time.
"""

from __future__ import annotations

from custom_components.padspan_ha.presence_coordinator import PresenceCoordinator
from tests import floor_sim as fs

ON = {"positioning_stay_put": True}


def test_what_it_did_is_counted_for_the_house_s_own_devices_only(monkeypatch):
    from custom_components.padspan_ha import telemetry as T
    assert all(T.event_allowed(f"stay_put:{w}") for w in ("held", "corrected", "gap_kept")) and not T.event_allowed("stay_put:Garage")
    assert T._FEATURE_ON_ONLY["positioning_stay_put"] == "stay_put"
    got = []
    monkeypatch.setattr(T, "bump", lambda _h, name, n=1: got.append((name, n)))
    coord = fs.coordinator(fs.EVEN, ON)
    monkeypatch.setattr(PresenceCoordinator, "is_identified_object", lambda self, key: key == "mine")
    coord._stayed("mine", "held")
    coord._stayed("street", "held")
    coord._count_stay_put()
    assert got == [("stay_put:held", 1)] and coord._stay_did == []
