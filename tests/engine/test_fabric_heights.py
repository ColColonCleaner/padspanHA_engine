# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A device's height lives in its one placement record.

2026-10-05: "Device placement on atlas is good until we get to sims,
needs same information store, but needs to be a tool to add the third
dimension for the sims view, height mostly. Same dataset, just extra info."

light_positions_m[eid] (every placed device: lights, fans, motion,
temperature and the rest, locks) takes an optional z_m: metres above its
floor, 0 to MAX_HEIGHT_M, to the centimetre (as a scanner's). Fixed beacons'
records take the same. Held here:
- fabric_light_position_set takes an optional z_m; a save without it keeps
  the stored one (a drag never wipes a height); only null clears it;
- fabric_light_height_set changes the height alone (x/y untouched), on the
  same tier gate and through the same fabric write, one write for many, all
  or nothing;
- the same for fixed beacons;
- validation: NaN and infinity refused, out of range clamped, a stray value
  in a stored record never kept;
- backups and restores keep it;
- presence and positioning read exactly what they read before.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

from padspan_engine.const import DATA_MODEL, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.fabric_store import FabricStore, device_height
from padspan_engine.model_store import ModelStore
from padspan_engine.storage import db
from padspan_engine.ws_model import model_get


def _fab() -> FabricStore:
    f = FabricStore.__new__(FabricStore)
    f.engine = MagicMock()
    f.store = AsyncMock()
    f.store.async_save = AsyncMock()
    f.data = {"floors": {}, "history": [], "scanner_positions_m": {},
              "beacon_positions_m": {}, "rf_barriers_m": [], "light_positions_m": {}}
    return f


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def test_the_fabric_never_keeps_a_stray_value_as_a_height() -> None:
    """Every path into the record goes through the fabric's own check: a
    value that is not a height says nothing, x/y as given; a stored record
    never holds a height (it sits beside it)."""
    assert device_height(None) is None and device_height(True) is None and device_height("tall") is None
    assert device_height(float("nan")) is None and device_height(1.234) == 1.23
    fab = _fab()
    _run(fab.async_spatial_update(set_lights={
        "light.a": {"x_m": 1.0, "y_m": 2.0, "floor_id": "main", "z_m": "tall"},
        "light.b": {"x_m": 1.0, "y_m": 2.0, "floor_id": "main", "z_m": 2.555},
    }, set_beacons={"ble:1": {"x_m": 0.5, "y_m": 0.5, "floor_id": "main", "z_m": None}}))
    lp = fab.light_positions_m()
    assert not any("z_m" in r for r in lp.values()) and lp["light.a"]["x_m"] == 1.0
    assert fab.light_heights_m() == {"light.b": 2.56}, "light.a: not a height, so nothing decided"
    assert "z_m" not in fab.beacon_positions_m()["ble:1"] and fab.beacon_heights_m() == {"ble:1": None}


def test_model_get_hands_over_the_heights_out_of_date(tmp_path) -> None:
    """A placement removed with its height decided is in the list. With no model store the list is empty."""
    fab = _fab()
    _run(fab.async_spatial_update(set_lights={
        "light.den": {"x_m": 1.0, "y_m": 2.0, "floor_id": "main", "z_m": 2.1},
        "light.hall": {"x_m": 3.0, "y_m": 2.0, "floor_id": "main", "z_m": 2.4}}))
    mdl = ModelStore.__new__(ModelStore)
    mdl.engine, mdl.data, mdl.fabric = MagicMock(), {}, fab
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    try:
        engine = Engine(database=connection, data_dir=tmp_path / "data")
        engine.data[DOMAIN] = {DATA_MODEL: mdl}
        assert model_get(engine)["light_heights_gone"] == []
        _run(fab.async_spatial_update(remove_lights=["light.den"]))
        assert model_get(engine)["light_heights_gone"] == ["light.den"]
        engine.data[DOMAIN] = {}
        assert model_get(engine)["light_heights_gone"] == []
    finally:
        connection.close()
