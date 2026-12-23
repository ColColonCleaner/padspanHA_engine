# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Resolving a BLE radio to its HA device (issue #65, p976dtrsg2-droid).

A radio carries a `source` and a display `name`, neither of which is an HA
device id, so the device has to be matched. It used to be matched with a
two-way substring test against every device name, taking the first hit from an
unordered registry:

    if key in src or src in key or key in rname or rname in key:

A proxy called "btproxy" therefore answered to "btproxy_livingroom" and
"btproxy_kitchen" as well. The reporter saw scanners move together when
assigning an area, because the same rule filled in every radio's displayed
area AND chose the device that `radio_area_set` wrote to.

The invariant: containment is not identity. A name that contains another name
is a different device. Where that cannot be decided, no device is returned,
because a scanner with no area is a visible gap and a scanner holding another
scanner's area is a wrong answer that looks right.
"""

from __future__ import annotations

import pytest
from padspan_engine.ws_common import radio_slug


# ── How a whole name is compared ─────────────────────────────────────────────

@pytest.mark.parametrize("raw,want", [
    ("Living Room Hub", "living_room_hub"),
    ("living-room-hub", "living_room_hub"),
    ("  Living   Room__Hub  ", "living_room_hub"),
    ("BTProxy", "btproxy"),
])
def test_names_are_compared_as_slugs(raw, want) -> None:
    assert radio_slug(raw) == want
