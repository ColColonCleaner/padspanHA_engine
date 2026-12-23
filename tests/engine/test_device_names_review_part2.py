# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the device names review found (2026-11-02), held."""

from __future__ import annotations

import pytest

from padspan_engine import ble_enrichment as BE
from padspan_engine import device_detail as DD
from padspan_engine import device_tables as DT


# ── 3. A service owner isn't a maker ──────────────────────────────────────────

@pytest.fixture
def tables():
    DT.load_tables()


def test_a_confirmed_public_address_outranks_a_service_owner(tables) -> None:
    # A Feasycom beacon, its service number Dialog Semiconductor's (house).
    o = BE.enrich_object({"manufacturer_data": {"76": "0x02 0x15 0x00"}, "service_uuids": ["fef5"]})
    assert o["company_name"] is None and o["service_owner"] == "Dialog Semiconductor"
    BE.apply_address_maker(o, "F0:18:98:12:34:56", "public")
    assert o["company_name"] == "Apple" and o["maker_source"] == "address"
    assert o["service_owner"] == "Dialog Semiconductor", "kept, in its own field"
    assert DD.describe(o)["how_known"] == "Apple, from its address."


def test_a_cp27_doesnt_read_neurostim(tables) -> None:
    o = BE.enrich_object({"name": "x", "service_uuids": ["fda5"]})
    assert o["company_name"] is None and o["service_owner"] == "Neurostim OAB"
    assert DD.describe(o)["how_known"].startswith("Uses a service from Neurostim OAB.")
