# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The house model's read (ws_model.model_get) and the house's floors (starter_house.house_floors).

The cases come from the legacy files tests/test_area_floorless.py and tests/test_model_get_floor_payload.py, where
they ran the legacy read `padspan_ha/model_get` or read its source. The body of that read is the engine's function
model_get, so each source rule reads the engine's function.

model_get must ship every floor field the frontend sorts or edits by. For floors the fields are:
  level             the key _ordered_floors stacks by: the Floor Heights table derives its "in use" elevations
                    bottom-up, so a view sorting without it lists them in the wrong order
  floor_to_floor_m  edited directly in that table
  base_elevation_m  the split-level / mezzanine override

The elevation fields come from the ModelStore and must overlay the HA floor registry, which supplies id/name/level.
"""
from __future__ import annotations

import inspect
import re
from unittest.mock import MagicMock

import pytest

from padspan_engine import starter_house as sh
from padspan_engine import ws_model
from padspan_engine.const import DATA_MODEL, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.storage import db, stored
from padspan_engine.ws_model import model_get

_REQUIRED = ("level", "floor_to_floor_m", "base_elevation_m")


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    engine = Engine(database=connection, data_dir=tmp_path / "data")
    yield engine
    stored.Store.waiting.clear()
    connection.close()


def _model_get_source() -> str:
    return inspect.getsource(ws_model.model_get)


# ── from tests/test_area_floorless.py ────────────────────────────────────────

def test_model_get_says_an_area_has_no_floor(engine):
    """Review 2026-11-11 (B1): an area with no floor in Home Assistant is said to have none (floor_id None), so
    Mapping → Edit offers it on every floor. The areas come from the engine's view of the area registry, which the
    bridge fills."""
    engine.areas.replace([{"id": "kitchen", "name": "Kitchen", "floor_id": None}, {"id": "den", "name": "Den", "floor_id": "ground"}])
    got = {a["name"]: a["floor_id"] for a in model_get(engine)["areas"]}
    assert got == {"Kitchen": None, "Den": "ground"}


# ── from tests/test_model_get_floor_payload.py ───────────────────────────────

def test_registry_floors_carry_their_level():
    """The floor dict built from the HA registry must include level. Since 2026-11-24 model_get reads its floors
    through starter_house.house_floors (the starter house reads the same list), so the literal is there. The legacy
    rule looked for `house_floors(hass)`: the engine's function names `engine` there, and that word alone changed."""
    assert "house_floors(engine)" in _model_get_source(), "model_get no longer reads its floors through house_floors"
    src = inspect.getsource(sh.house_floors)
    m = re.search(r'\{"id": f\.floor_id[^}]*\}', src)
    assert m, "the floor-registry dict literal in house_floors moved or changed shape"
    # The key itself: the text `"level"` alone is also in the read of the registry floor's attribute.
    assert '"level":' in m.group(0), (
        "model_get drops the registry floor level; any view that sorts floors "
        "by level then falls back to alphabetical and shows the stack out of order"
    )


def test_stored_elevation_fields_are_overlaid():
    """Every stored floor field the UI edits must be copied onto the payload."""
    src = _model_get_source()
    m = re.search(r"for _k in \(([^)]*)\):", src)
    assert m, "the ModelStore overlay loop in model_get moved or changed shape"
    overlaid = set(re.findall(r'"([a-z_]+)"', m.group(1)))
    missing = [k for k in _REQUIRED if k not in overlaid]
    assert not missing, (
        f"model_get does not overlay stored floor fields {missing} — the "
        "Floor Heights inputs render blank and a saved value never round-trips"
    )


def test_payload_declares_floor_elevations():
    """The derived bases the table displays as 'in use' must be sent."""
    src = _model_get_source()
    assert '"floor_elevations"' in src, (
        "model_get no longer sends derived floor_elevations; the Floor Heights "
        "table cannot show which elevation each floor actually resolves to"
    )


def test_payload_declares_when_ha_started() -> None:
    """2026-09-14: "after a restart of HA, all motion sensors on the light map show active". Every restored motion
    entity's last_changed is the boot moment, so the renderer needs to know WHEN that was: model_get ships it as
    ha_started_at. The legacy case also read the stamp in async_setup, which is the bridge's, and that part stays in
    tests/test_model_get_floor_payload.py."""
    src = _model_get_source()
    assert '"ha_started_at"' in src, "model_get no longer sends ha_started_at"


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
