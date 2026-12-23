# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A receiver's own beacon judges no receiver (presence_coordinator.is_receiver_beacon, T0389).

A receiver never hears its own advertisement: in one house, no kiosk was among the hearers of its own beacon.
So the receiver that hears such a beacon loudest always sits in another room, and each poll that judged it
counted as a disagreement. Health then said that three correctly placed kiosks often point to the wrong room,
the one that heard three other kiosks' beacons loudest at 3% agreement. Health names each receiver by its
display name, the name it goes by everywhere in the panel, not by the scanner's own name with its address.
"""

from __future__ import annotations

import random
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.padspan_ha import presence_coordinator as pc
from custom_components.padspan_ha.receiver_beacons import receiver_beacon_key
from tests.test_honest_accuracy import S2A, S2F, ROOMS, make_coord, rssi_at

KITCHEN_KIOSK_BEACON = receiver_beacon_key("90:AA:5A:5A:5A:0D")


def _walk(key: str):
    """The receiver k1 beside the object is set to the Office: it hears the object best, and the object is in
    the Kitchen."""
    coord = make_coord()
    wrong_area = {**S2A, "k1": "Office"}
    rng = random.Random(5)
    for _ in range(40):
        coord._smooth_room(key, "AA:00:00:00:00:01", {"AA:00:00:00:00:01": rssi_at(1.2, 1.2, rng, sd=1.0)},
                           wrong_area, 3, 2, S2F, ROOMS)
    return coord


def test_a_receiver_beacon_marks_no_receiver_down() -> None:
    coord = _walk(KITCHEN_KIOSK_BEACON)
    assert coord._confirmed_room[KITCHEN_KIOSK_BEACON] == "Kitchen"
    assert coord._scanner_agree == {} and coord._scanner_reliability == {}


def test_any_other_object_still_marks_the_receiver_down() -> None:
    coord = _walk("01")
    assert coord._scanner_reliability["k1"] < 0.8


@pytest.mark.asyncio
async def test_health_names_a_receiver_by_its_display_name() -> None:
    """The scanner's own name holds its address. The critic and its row take the display name, and a
    receiver with no display name falls back to its scanner name."""
    from custom_components.padspan_ha.const import DOMAIN
    from custom_components.padspan_ha.ws_diagnostics import ws_system_critics

    radios = [{"source": "aa:bb", "display_name": "Kiosk - Office", "name": "AA:BB:CC:DD:EE:01"},
              {"source": "cc:dd", "name": "Hall Proxy"}]
    coord = SimpleNamespace(_scanner_reliability={"aa:bb": 0.5, "cc:dd": 0.65},
                            _scanner_agree={"aa:bb": [0] * 12, "cc:dd": [1, 0] * 6})
    hass = MagicMock()
    hass.data = {DOMAIN: {"presence_coordinator": coord}}
    conn = MagicMock()
    with patch("custom_components.padspan_ha.snapshot_builder._live_snapshot",
               AsyncMock(return_value={"ble": {"radios": radios}})):
        await ws_system_critics(hass, conn, {"id": 1})
    out = conn.send_result.call_args[0][1]
    named = {c["go"]["source"]: c for c in out["critics"] if c["category"] == "scanner"}
    assert named["aa:bb"]["severity"] == "critical"
    assert "“Kiosk - Office”" in named["aa:bb"]["title"]
    assert "AA:BB" not in named["aa:bb"]["title"]
    assert "“Hall Proxy”" in named["cc:dd"]["title"] and named["cc:dd"]["severity"] == "warning"
