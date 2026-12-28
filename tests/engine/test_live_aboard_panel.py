# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard on the wall panel, and the people in it (views/live_aboard_panel.js).

tests/js/live_aboard_panel.mjs runs the real 3D view under the DOM shim on a
house shaped like the owner's (five rooms in the basement, eleven on the main
floor, five upstairs over part of it): with no home set the sidebar opens on
the floor with the most rooms of its own (the main floor, never All); Views ▾
→ Set as home keeps the camera and floor per browser; untouched for the
setting's time it flies home, closing menus and cards, never while Edit,
Furnish, a card the Atlas opened or full screen by hand holds it; Carries
places a person whatever the names say, and a thing picked for two stays with
the first, the other told; someone known only by their room stands in its
middle, nudged apart and dimmed, "room only" on their card, in Live Aboard
and on the flat map alike; a pinned tag stands at its pin; Show people and
Show tags & receivers in Views ▾ save (an admin's) or show on or off; Follow
glides on the capped clock and a touch lets go; the People chip goes to each
person in turn, changing floor; at rest, no frames and no timer.

Held here: the two new settings (the return's time, one of four; who carries
what: people by id, plain keys, capped) with their validation, backup and
restore; who carries what never in the usage report; the hooks the hosts hand
over; the panel module asking nothing of Home Assistant.
"""

from __future__ import annotations

import pytest
from padspan_engine import ws_settings as WS


@pytest.mark.parametrize(("raw", "want"), [(0, 0), (30, 30), (60, 60), (300, 300), ("300", 300), (30.0, 30),
                                           (45, 60), (-1, 60), (3600, 60), ("soon", 60), (None, 60), (float("nan"), 60),
                                           (30.5, 60)])
def test_the_return_is_one_of_four_or_a_minute(raw, want) -> None:
    assert WS._atlas_3d_idle(raw) == want
    assert WS.ATLAS_3D_IDLE_CHOICES == (0, 30, 60, 300)


def test_carries_keeps_people_by_id_and_plain_keys_once_each() -> None:
    raw = {"person.alex": ["irk:abc", "irk:abc", "entity:device_tracker.alex_phone", "", 7, None, "has space", "tab\there",
                            "x" * 161, "y" * 160],
           "person.sam": [],                            # nothing left: left out
           "light.kitchen": ["ble:AA"],                 # not a person
           "person.Bad": ["ble:AA"], "person._x": ["ble:AA"], "person.": ["ble:AA"],
           "person.dan": "ble:AA"}                      # not a list
    assert WS._atlas_3d_carries(raw) == {"person.alex": ["irk:abc", "entity:device_tracker.alex_phone", "y" * 160]}
    assert WS._atlas_3d_carries([("person.a", ["k"])]) == {}
    assert WS._atlas_3d_carries(None) == {}
    many = {f"person.p{i}": [f"k{j}" for j in range(20)] for i in range(80)}
    capped = WS._atlas_3d_carries(many)
    assert len(capped) == WS.CARRIES_MAX_PEOPLE == 50
    assert all(len(v) == WS.CARRIES_MAX_EACH == 8 for v in capped.values())
    assert capped["person.p0"] == [f"k{j}" for j in range(8)], "in the order picked"
