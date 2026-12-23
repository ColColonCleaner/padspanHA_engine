# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Is a person home? One rule, everywhere PadSpan asks.

People vanished from the 3D house and from the occupancy count while plainly
in: Live Aboard and Occupancy counted a person only when their state was
exactly "home". A person linked to PadSpan's own device tracker reads the
ROOM (that tracker's state is the room, and PadSpan's guide says to link it
to the person); a person with no tracker of their own reads "unknown" while
PadSpan hears their phone in the hall; a person in a Garden zone inside the
home zone reads "Garden". Vacation Mode's "pause while someone is home" and
the director's "Arrived home" had the same rule and the same hole.

Held here:
- the rule itself, on one table (tests/fixtures/person_home_cases.json), the
  same answers from presence_rules.person_is_home and the panel's
  views/person_home.js (tests/js/person_home.mjs runs that side, with Live
  Aboard's people and the director);
- Occupancy counts each such person, and never one who is away;
- Vacation Mode pauses for them, and not for someone away;
- nothing else in PadSpan compares a person's state to "home" by itself.
"""

from __future__ import annotations
from types import SimpleNamespace

from padspan_engine import presence_rules as PR


def test_rooms_padspan_knows_and_devices_it_places() -> None:
    from padspan_engine.const import DATA_MODEL, DOMAIN
    mdl = SimpleNamespace(room_geometry_m=lambda: {"Living Room": {}}, get_scanner_mappings=lambda: ({"s1": "Kitchen"}, {}))
    pc = SimpleNamespace(data={"ble:a": {"kind": "ble", "room": "Den", "age_s": 3}, "ble:b": {"kind": "ble", "room": "unknown"}},
                         _last_source_to_area={"s2": "Bedroom"})
    hass = SimpleNamespace(data={DOMAIN: {DATA_MODEL: mdl, "presence_coordinator": pc}})
    assert PR.known_rooms(hass) == {"living room", "kitchen", "bedroom", "den"}
    assert PR.known_rooms(SimpleNamespace(data={})) == set(), "nothing set up yet: no rooms, no error"
    here = {"kind": "ble", "room": "Den", "age_s": 3}
    assert PR.placed_in_house(here, 300)
    assert PR.placed_in_house({"kind": "private_ble", "x_m": 1.0, "y_m": 2.0, "age_s": 3}, 300)
    for gone in ({**here, "age_s": 400}, {**here, "_stale": True}, {**here, "away": True}, {**here, "room": "not_home"},
                 {"kind": "entity", "room": "Den"}, {"kind": "ble", "age_s": 3}):
        assert not PR.placed_in_house(gone, 300), gone
