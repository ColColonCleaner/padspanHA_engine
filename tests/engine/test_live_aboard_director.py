# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The director (views/live_aboard_director.js): on the sidebar, Live Aboard
flies to a doorbell, door, sensor or alarm that went off, shows a card (the
picked camera's snapshot through Home Assistant's camera proxy) and goes back
to its home view; never while someone is using the screen.

tests/js/live_aboard_director.mjs runs the module under the DOM shim on a
clock of its own. Held here: the setting (an administrator's, cleaned,
default off), the hooks the hosts hand over, the module asking nothing of
Home Assistant, the Settings row, and nothing of it in the usage report.
"""

from __future__ import annotations
from padspan_engine import ws_settings as WS


def test_triggers_are_cleaned_once_each_and_capped() -> None:
    raw = [{"entity": "event.front_doorbell", "camera": "camera.front_porch"},
           {"entity": "event.front_doorbell", "camera": ""},             # twice: the first
           {"entity": "binary_sensor.back_door", "camera": "sensor.not_a_camera"},
           {"entity": "alarm_control_panel.house"},
           {"entity": "light.kitchen", "camera": ""},                    # not a kind that goes off
           {"entity": "event.Bad"}, {"entity": "event._x"}, {"entity": 7}, "event.x", None]
    assert WS._atlas_3d_director(raw) == [{"entity": "event.front_doorbell", "camera": "camera.front_porch"},
                                          {"entity": "binary_sensor.back_door", "camera": ""},
                                          {"entity": "alarm_control_panel.house", "camera": ""}]
    assert WS._atlas_3d_director({"entity": "event.x"}) == []
    many = [{"entity": f"binary_sensor.s{i}"} for i in range(30)]
    assert len(WS._atlas_3d_director(many)) == WS.DIRECTOR_MAX == 12
    assert WS.DIRECTOR_DOMAINS == ("event", "binary_sensor", "alarm_control_panel")


def test_people_are_cleaned_once_each_and_capped() -> None:
    raw = [{"key": "person.ann_smith", "rooms": ["Kitchen", "Kitchen", "", "  ", 7, "Hall"]},
           {"key": "person.ann_smith", "rooms": []},                      # twice: the first
           {"key": "beacon:aa11bb22"},                                      # no rooms: any
           {"key": "beacon:has space"}, {"key": "beacon:"}, {"key": "light.x"}, {"key": "person.Bad"},
           {"key": 7}, "person.x", None]
    assert WS._atlas_3d_director_people(raw) == [{"key": "person.ann_smith", "rooms": ["Kitchen", "Hall"]},
                                                 {"key": "beacon:aa11bb22", "rooms": []}]
    assert WS._atlas_3d_director_people({"key": "person.x"}) == []
    many = [{"key": f"person.p{i}", "rooms": [f"Room {j}" for j in range(30)]} for i in range(30)]
    got = WS._atlas_3d_director_people(many)
    assert len(got) == WS.DIRECTOR_PEOPLE_MAX == 12 and all(len(w["rooms"]) == WS.DIRECTOR_ROOMS_MAX == 12 for w in got)
    assert WS._atlas_3d_director_people([{"key": "person.a", "rooms": ["x" * 121, "bad\nroom"]}]) == [{"key": "person.a", "rooms": []}]
