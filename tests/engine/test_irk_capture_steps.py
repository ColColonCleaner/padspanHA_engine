# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""An iPhone's or Apple Watch's key from an irk-capture ESP32, step by step.

"Scan for IRK Capture devices" only read this Home Assistant's own Bluetooth
bonds, never the ESP32: the key it showed in Home Assistant had to be pasted
by hand, and anything found was saved as the bond's name or "Auto-detected".
Now irk_auto_detect also reads the key each irk-capture ESP32 shows, and the
phone wizard asks the name and whose it is first, pairs an iPhone and an
Apple Watch each its own way, saves the key under that name, labels the
device, adds it to that person's things (atlas_3d_carries), and says to
remove the pairing and refresh the ESP32 before the next device. Android
phones are told this is not their way.

The people count places an IRK phone with the person it was picked for.

tests/js/irk_capture_steps.mjs runs the shipped bluetooth.js and iphone_irk.js.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

from padspan_engine import ws_occupancy
_KEY = "00112233445566778899aabbccddeeff"


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


# ── The people count: an IRK phone goes to the person it was picked for ─────

def _person(eid, name):
    return SimpleNamespace(entity_id=eid, state="home", attributes={"friendly_name": name})


def _phone_obj():
    return {"key": f"irk:{_KEY}", "canonical_id": f"irk:{_KEY}", "kind": "private_ble", "user_label": "Sam's iPhone",
            "name": "Sam's iPhone", "room": "Kitchen"}


def test_an_irk_phone_counts_as_the_person_it_was_picked_for():
    people = [{"name": "Sam", "entity_id": "person.sam", "trackers": set(), "match_names": {"sam"}, "aliases": [],
               "room": None, "via": "person entity"}]
    ws_occupancy._irk_phones([_phone_obj()], people, {"person.sam": [f"IRK:{_KEY.upper()}"]})
    assert len(people) == 1 and people[0]["room"] == "Kitchen" and people[0]["via"] == "Sam's iPhone (IRK)"


def test_without_a_pick_the_name_decides_as_before():
    people = [{"name": "Sam", "entity_id": "person.sam", "trackers": set(), "match_names": {"sam"}, "aliases": [],
               "room": None, "via": "person entity"}]
    ws_occupancy._irk_phones([_phone_obj()], people)
    assert [p["name"] for p in people] == ["Sam", "Sam's iPhone"]


def test_the_count_reads_the_picks_from_settings(monkeypatch):
    h = MagicMock()
    st = SimpleNamespace(data={"atlas_3d_carries": {"person.sam": [f"irk:{_KEY}"]}})
    pc = SimpleNamespace(data={f"irk:{_KEY}": {**_phone_obj(), "age_s": 3}})
    mdl = SimpleNamespace(get_scanner_mappings=lambda: ({"s1": "Kitchen"}, {"s1": "main"}))
    from padspan_engine.const import DATA_MODEL, DATA_SETTINGS, DOMAIN
    h.data = {DOMAIN: {DATA_SETTINGS: st, DATA_MODEL: mdl, "presence_coordinator": pc}}
    states = [_person("person.sam", "Sam")]
    h.states.async_all = lambda domain=None: [s for s in states if domain is None or s.entity_id.startswith(domain + ".")]
    h.states.get = lambda eid: next((s for s in states if s.entity_id == eid), None)
    monkeypatch.setattr(ws_occupancy, "get_bluetooth_live", lambda hass: None)
    monkeypatch.setattr(ws_occupancy, "_entity_area_name", lambda hass, eid: None)
    res = _run(ws_occupancy.compute_occupancy_estimate(h))
    assert res["known"] == 1 and res["people"][0]["name"] == "Sam" and res["people"][0]["room"] == "Kitchen"
