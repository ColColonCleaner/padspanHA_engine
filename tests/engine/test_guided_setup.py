# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The guided Setup (views/setup.js): one ordered sequence over the existing
setup tools — plan, scale, floors and heights, rooms, receivers and their
heights, calibration.

tests/js/guided_setup.mjs runs the view under the DOM shim: the current step
for a house at every stage, resume, skip, each step opening its own tool, the
bar back and the report's counters. Here: the step list is the server's, the
stored progress is cleaned, the counters are allowed, and the entry points
(Overview's Getting started, Mapping, Who's where) lead to it while the old
wizards stay where they were.
"""

from __future__ import annotations

from padspan_engine import setup_checks


def test_the_phone_step_counts_phones_and_watches_only() -> None:
    """2026-11-21, "Track your phone or watch": done with one phone or watch PadSpan follows as someone's, as the
    engine counts them (obj_is_identified): a device with an IRK, or a Companion-app phone tracked (its iBeacon key
    labelled or followed, and sent by a BLE Transmitter sensor). A labelled iBeacon tag is not a phone."""
    pt = setup_checks.phones_tracked
    uuid = "6a1b2c3d-0000-4000-8000-123456789abc"
    sensor = [f"{uuid}-100-40004 friendly_name: Pixel BLE Transmitter"]
    assert pt([], {}, [], []) == []
    assert pt([{"name": "Kim's watch", "canonical_id": "irk:1"}], {}, [], []) == [{"name": "Kim's watch", "how": "key"}]
    key = f"IBEACON:{uuid.upper()}:100:40004"
    assert pt([], {key: {"label": "Sam's Pixel"}}, [], sensor) == [{"name": "Sam's Pixel", "how": "app"}]
    assert pt([], {}, [key], sensor) == [{"name": key, "how": "app"}]                 # followed, never named
    tag = "IBEACON:FDA50693-A4E2-4FB1-AFCF-C6EB07647825:1:2"
    assert pt([], {tag: {"label": "Keys"}}, [tag], sensor) == []                       # a beacon tag, no phone sends it
    assert pt([], {"AA:BB:CC:DD:EE:FF": {"label": "Keys"}}, [], sensor) == []          # a labelled tag by its address
    both = pt([{"name": "Sam's Pixel", "canonical_id": "irk:2"}], {key: {"label": "sam's pixel"}}, [key], sensor)
    assert both == [{"name": "Sam's Pixel", "how": "key"}]                             # one phone, once
    assert pt("x", None, "y", None) == []
