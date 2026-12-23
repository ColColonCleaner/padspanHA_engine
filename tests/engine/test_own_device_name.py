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

from padspan_engine.device_detail import own_device_name

ADDR = "D0:B4:5A:5A:5A:1A"


def test_an_address_label_gives_way_to_the_home_assistant_name():
    obj = {"user_label": ADDR, "name": ADDR, "address": ADDR,
           "best_name": "Climate - AC Condenser", "name_source": "device"}
    assert own_device_name(obj, "k") == "Climate - AC Condenser"


def test_an_address_label_with_dashes_or_lower_case_gives_way_too():
    for label in (ADDR.lower(), ADDR.replace(":", "-")):
        obj = {"user_label": label, "name": ADDR, "best_name": "Climate - Office 1", "name_source": "device"}
        assert own_device_name(obj, "k") == "Climate - Office 1"


def test_a_real_label_wins():
    obj = {"user_label": "Car Keys", "name": ADDR, "best_name": "Car Keys", "name_source": "label"}
    assert own_device_name(obj, "k") == "Car Keys"


def test_a_broadcast_name_is_used_when_no_device_name_exists():
    obj = {"name": "LE-Bose Micro SoundLink", "best_name": "LE-Bose Micro SoundLink", "name_source": "broadcast"}
    assert own_device_name(obj, "k") == "LE-Bose Micro SoundLink"


def test_a_maker_name_never_replaces_the_address_of_an_unknown_device():
    # apply_detail leaves name_source off when the name is the maker's.
    obj = {"user_label": ADDR, "name": ADDR, "best_name": "Woan Tec device"}
    assert own_device_name(obj, "k") == ADDR


def test_the_fallback_serves_an_object_with_no_name():
    assert own_device_name({}, "ble:AA") == "ble:AA"
