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
"""

from __future__ import annotations

import pytest

from padspan_engine import ws_occupancy as O
from padspan_engine.ws_companion import transmitter_ids

UUID = "5e5e5e5e-0000-4000-8000-000000000001"
PHONE = f"ibeacon:{UUID}:100:40004"
WATCH = "ibeacon:5e5e5e5e-0000-4000-8000-000000000002:100:40004"
ALEX = {"device_tracker.alex_phone", "device_tracker.samplewatch25"}


def _obj(key, label, room="Office"):
    return {"key": key, "kind": "ibeacon", "user_label": label, "room": room}


def test_the_transmitter_id_forms() -> None:
    assert transmitter_ids({"id": f"{UUID}_100_40004"}) == (UUID, 100, 40004, f"{UUID}_100_40004")
    assert transmitter_ids({"transmitting_id": f"{UUID.upper()}-7-9"})[:3] == (UUID, 7, 9)
    assert transmitter_ids({"UUID": UUID.replace("-", ""), "Major": "1", "Minor": 2})[:3] == (UUID, 1, 2)
    assert transmitter_ids({}, f"{UUID}_3_4")[:3] == (UUID, 3, 4)
    assert transmitter_ids({}) is None and transmitter_ids(None, "Transmitting") is None
    with pytest.raises(ValueError):
        transmitter_ids({"uuid": UUID, "Major": "high"})


def test_phones_only_counts_the_phone_as_its_person() -> None:
    companions = {PHONE: (set(ALEX), "Alex Morgan"), WATCH: (set(ALEX), "Alex Morgan")}
    objects = [_obj(PHONE, "Alex Phone"), _obj(WATCH, "SampleWatch26")]
    people: list = []
    O._claim_objects(people, objects)
    O._irk_phones(objects, people, None, companions)
    assert [(p["name"], p["room"]) for p in people] == [("Alex Morgan", "Office")]
    assert people[0]["via"] == "Alex Phone (Companion app)"
    assert all(o["_claimed"] for o in objects)


def test_hybrid_places_the_known_person_once() -> None:
    companions = {PHONE: (set(ALEX), "Alex Morgan")}
    objects = [_obj(PHONE, "Phone of mine")]
    people = [{"name": "Alex Morgan", "entity_id": "person.alex_morgan", "trackers": set(ALEX),
               "match_names": {"alex morgan"}, "aliases": [], "room": None, "via": "person entity"}]
    O._claim_objects(people, objects)
    O._irk_phones(objects, people, None, companions)
    assert len(people) == 1 and people[0]["room"] == "Office"
    assert people[0]["via"] == "Phone of mine (Companion app)"


def test_a_labelled_ibeacon_that_is_no_phone_stays_a_thing() -> None:
    objects = [_obj("ibeacon:74278bda-b644-4520-8f0c-720eaf059935:1:2", "Car keys")]
    people: list = []
    O._irk_phones(objects, people, None, {PHONE: (set(ALEX), "Alex Morgan")})
    assert people == [] and not objects[0].get("_claimed")
