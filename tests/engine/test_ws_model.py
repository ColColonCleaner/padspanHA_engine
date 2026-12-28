# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The house model's read (ws_model.model_get).

The cases come from the legacy files tests/test_area_floorless.py, tests/test_model_get_floor_payload.py and
tests/test_unpin_auto_points.py. The body of the legacy read `padspan_ha/model_get` is the engine's function model_get,
and each case runs it. The floors' levels, their stored heights and the time of Home Assistant's start are in
tests/engine/test_topic_model.py.

model_get must ship every floor field the frontend sorts or edits by. For floors the fields are:
  level             the key _ordered_floors stacks by: the Floor Heights table derives its "in use" elevations
                    bottom-up, so a view sorting without it lists them in the wrong order
  floor_to_floor_m  edited directly in that table
  base_elevation_m  the split-level / mezzanine override

The elevation fields come from the ModelStore and must overlay the HA floor registry, which supplies id/name/level.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from padspan_engine.const import DATA_MODEL, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.model_store import ModelStore
from padspan_engine.storage import db, stored
from padspan_engine.ws_model import model_get


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    engine = Engine(database=connection, data_dir=tmp_path / "data")
    yield engine
    stored.Store.waiting.clear()
    connection.close()


# ── from tests/test_area_floorless.py ────────────────────────────────────────

def test_model_get_says_an_area_has_no_floor(engine):
    """Review 2026-11-11 (B1): an area with no floor in Home Assistant is said to have none (floor_id None), so
    Mapping → Edit offers it on every floor. The areas come from the engine's view of the area registry, which the
    bridge fills."""
    engine.areas.replace([{"id": "kitchen", "name": "Kitchen", "floor_id": None}, {"id": "den", "name": "Den", "floor_id": "ground"}])
    got = {a["name"]: a["floor_id"] for a in model_get(engine)["areas"]}
    assert got == {"Kitchen": None, "Den": "ground"}


# ── from tests/test_model_get_floor_payload.py ───────────────────────────────

def test_the_model_gives_the_height_that_each_floor_resolves_to(engine):
    """The derived bases that the Floor Heights table shows as "in use": each floor stands on the storeys below it,
    and a floor's own base wins."""
    store = ModelStore(engine)
    store.data["floors"] = [{"id": "ground", "name": "Ground", "level": 0, "floor_to_floor_m": 2.6},
                            {"id": "upper", "name": "Upper", "level": 1, "floor_to_floor_m": 2.5},
                            {"id": "attic", "name": "Attic", "level": 2, "base_elevation_m": 5.4}]
    engine.data[DOMAIN] = {DATA_MODEL: store}
    assert model_get(engine)["floor_elevations"] == {"ground": 0.0, "upper": 2.6, "attic": 5.4}


# ── from tests/test_unpin_auto_points.py ─────────────────────────────────────

def test_the_panel_gets_no_receiver_pin(engine):
    """Nothing on a receiver's pin is the owner's to edit, so the model reply that every view reads leaves it out
    (T0389), as the live snapshot sets the receiver beacons aside. The legacy case ran the read with a stand-in for
    the model store, and this case gives the engine's function the same stand-in."""
    rb = "ibeacon:fde3b150-2f64-43ba-aee9-867f75ee4a6f:346:23056"
    mdl = MagicMock()
    mdl.floors.return_value, mdl.room_meta.return_value, mdl.data = [], {}, {}
    mdl.beacon_positions_m.return_value = {
        rb: {"x_m": 3.0, "y_m": 4.0, "floor_id": "main", "kind": "receiver_beacon"},
        "ble:KEYS": {"x_m": 1.0, "y_m": 1.0, "floor_id": "main", "kind": "ble"}}
    engine.data[DOMAIN] = {DATA_MODEL: mdl}
    reply = model_get(engine)
    assert set(reply["beacon_positions_m"]) == {"ble:KEYS"}, sorted(reply["beacon_positions_m"])
