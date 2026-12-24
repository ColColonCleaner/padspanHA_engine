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

The rule that the house model's read hands over the heights out of date (ws_model.model_get) is in
tests/engine/test_fabric_heights.py. Eighteen cases that ran the placement commands for their own rules are in
tests/engine/test_ws_fabric_heights.py. That file also holds the engine form of
`test_a_stored_record_never_carries_a_height_so_an_older_padspan_can_save_it`, which stays here for its check of an
older PadSpan's schema. The other cases here use the commands only to make a state for a rule of the bridge (the
schemas, the registration, the backup and its restore) or for Reset Spatial Model.
"""

from __future__ import annotations

import asyncio
import copy
import math
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
import voluptuous as vol

from custom_components.padspan_ha.const import (DATA_FABRIC, DATA_MODEL, DATA_SETTINGS, DOMAIN,
                                                FABRIC_STORE_KEY)
from custom_components.padspan_ha.fabric_store import FabricStore, device_height
from custom_components.padspan_ha.model_store import ModelStore
from custom_components.padspan_ha.websocket import (  # noqa: I001
    ws_fabric_beacon_height_set,
    ws_fabric_beacon_position_set,
    ws_fabric_light_height_set,
    ws_fabric_light_position_set,
)


def _fab() -> FabricStore:
    f = FabricStore.__new__(FabricStore)
    f.hass = MagicMock()
    f.store = AsyncMock()
    f.store.async_save = AsyncMock()
    f.data = {"floors": {}, "history": [], "scanner_positions_m": {},
              "beacon_positions_m": {}, "rf_barriers_m": [], "light_positions_m": {}}
    return f


def _mdl() -> ModelStore:
    m = ModelStore.__new__(ModelStore)
    m.hass = MagicMock()
    m.store = AsyncMock()
    m.store.async_save = AsyncMock()
    m.data = {"map_transforms": {}}
    m.fabric = _fab()
    return m


def _hass(mdl, *, pro: bool = True):
    h = MagicMock()
    settings = SimpleNamespace(data={"forensics_license_key": "PSPAN-TEST" if pro else ""})
    h.data = {DOMAIN: {DATA_MODEL: mdl, DATA_FABRIC: mdl.fabric, DATA_SETTINGS: settings}}
    return h


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _wire(handler, msg):
    """The message as Home Assistant hands it over: through the command's
    own schema (an undeclared key refused, numbers coerced)."""
    return vol.Schema({vol.Required("id"): int, **handler.ws_schema})(
        {"id": 1, "type": handler.ws_schema["type"], **msg})


def _call(handler, hass, msg):
    conn = MagicMock()
    _run(handler(hass, conn, _wire(handler, msg)))
    if conn.send_error.called:
        return {"error": conn.send_error.call_args[0][1], "message": conn.send_error.call_args[0][2]}
    return conn.send_result.call_args[0][1]


def _place(h, eid="light.island_pendant", **more):
    return _call(ws_fabric_light_position_set, h, {"entity_id": eid, "x_m": 4.5, "y_m": -2.25,
                                                   "floor_id": "main", "color": "#ff0000", **more})


def _rec(mdl, eid="light.island_pendant"):
    return mdl.light_positions_m()[eid]


def test_the_commands_are_registered_and_the_schema_takes_z_m() -> None:
    from custom_components.padspan_ha import websocket as WSM
    src = open(WSM.__file__, encoding="utf-8").read()
    assert "async_register_command(hass, ws_fabric_light_height_set)" in src
    assert "async_register_command(hass, ws_fabric_beacon_height_set)" in src
    for handler, idk in ((ws_fabric_light_position_set, "entity_id"), (ws_fabric_beacon_position_set, "key")):
        assert _wire(handler, {idk: "x", "x_m": 1, "y_m": 2, "z_m": None})["z_m"] is None
        assert _wire(handler, {idk: "x", "x_m": 1, "y_m": 2, "z_m": "2.5"})["z_m"] == 2.5
    assert _wire(ws_fabric_light_height_set, {"heights": {"light.a": "1.5", "light.b": None}})["heights"] == {
        "light.a": 1.5, "light.b": None}
    with pytest.raises(vol.Invalid):
        _wire(ws_fabric_light_height_set, {"entity_id": "light.a", "z_m": 1, "x_m": 2})


# ═══ reading a record with a height ══════════════════════════════════════════

def test_telemetry_and_the_bright_import_read_a_record_with_a_height() -> None:
    """Nothing that reads the records chokes on the new key (an older PadSpan
    re-saving a device simply drops it: it never sends one)."""
    from custom_components.padspan_ha.bright_import import target_contents
    fab = {"light_positions_m": {"light.a": {"x_m": 1.0, "y_m": 2.0, "floor_id": "main", "z_m": 2.4}}}
    assert target_contents(fab, {}, {}) == ["1 placed light"]


# ═══ backups and restores keep it ════════════════════════════════════════════

def test_a_backup_and_its_restore_keep_the_heights(monkeypatch) -> None:
    from custom_components.padspan_ha import ws_backup
    from tests.test_house3d_store import _capture_backups
    box = _capture_backups(monkeypatch)
    mdl = _mdl()
    h = _hass(mdl)
    h.async_add_executor_job = AsyncMock(return_value=False)
    _place(h, z_m=1.65)
    _call(ws_fabric_beacon_position_set, h, {"key": "ble:aa", "x_m": 1.0, "y_m": 1.0, "z_m": 0.9})
    saved = {}

    class _St:
        def __init__(self, _h, _v, key):
            self.key = key

        async def async_load(self):
            return copy.deepcopy(saved.get(self.key))

        async def async_save(self, data):
            saved[self.key] = copy.deepcopy(data)

    import homeassistant.helpers.storage as _hs
    monkeypatch.setattr(_hs, "Store", _St)
    _run(ws_backup.ws_store_backup_create(h, MagicMock(), {"id": 1}))
    bk = box["backups"][-1]
    assert bk["stores"][FABRIC_STORE_KEY]["light_heights_m"]["light.island_pendant"] == 1.65
    _call(ws_fabric_light_height_set, h, {"entity_id": "light.island_pendant", "z_m": None})
    _call(ws_fabric_beacon_height_set, h, {"key": "ble:aa", "z_m": None})
    assert mdl.light_positions_m()["light.island_pendant"]["z_m"] is None
    _run(ws_backup.ws_store_backup_restore(h, MagicMock(), {"id": 2, "backup_id": bk["id"],
                                                            "store_keys": [FABRIC_STORE_KEY]}))
    assert saved[FABRIC_STORE_KEY]["light_heights_m"]["light.island_pendant"] == 1.65
    assert mdl.light_positions_m()["light.island_pendant"]["z_m"] == 1.65, "in memory too"
    assert mdl.beacon_positions_m()["ble:aa"]["z_m"] == 0.9


# ═══ presence and positioning: exactly as before ═════════════════════════════

def test_nothing_that_computes_presence_reads_a_device_record() -> None:
    """The placement records are the Atlas's and Live Aboard's: no module that
    places a person or a tag reads them, so a height on one cannot move
    anybody."""
    from pathlib import Path
    cc = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"
    for name in ("presence_coordinator.py", "calibration_store.py", "snapshot_builder.py", "trilateration.py",
                 "floor_detect.py", "adaptive_store.py"):
        p = cc / name
        if p.exists():
            assert "light_positions_m" not in p.read_text(encoding="utf-8"), name
    # A pinned beacon's own height is read where presence reads the pins (T0389, the operator asked for a height on
    # each pinned beacon): it moves that beacon's own solve and its automatic points only, never another device.
    # tests/test_pin_height.py runs both. The place where it is kept for that use is _pin_heights, keyed by the pin.
    src = (cc / "presence_coordinator.py").read_text(encoding="utf-8")
    pins = src[src.index("_model.beacon_positions_m().items()"):][:900]
    assert '"z_m": _bk_pos.get("z_m")' in pins and math.isfinite(1.0)
    assert "self._pin_heights.get(key, _dev_h)" in src


# ═══ review 2026-10-05: rolling back, Default, Auto position ═════════════════
# An older PadSpan (0.38.101, 0.38.104) copies a placement record WHOLE into
# its Mapping draft and sends it back through a schema with no z_m, which
# refuses it. So a stored placement record never carries a height: heights
# sit beside the records in the same fabric file (light_heights_m), and the
# model hands each record over with its height in it, as before.

def _old_schema_without_z():
    """fabric_light_position_set's schema as an older PadSpan has it."""
    return vol.Schema({vol.Required("id"): int, **{k: v for k, v in ws_fabric_light_position_set.ws_schema.items()
                                                     if str(k) != "z_m"}})


def test_a_stored_record_never_carries_a_height_so_an_older_padspan_can_save_it() -> None:
    mdl = _mdl()
    h = _hass(mdl)
    _place(h, z_m=1.65)
    _call(ws_fabric_light_height_set, h, {"entity_id": "light.island_pendant", "z_m": 1.7})
    stored = mdl.fabric.data["light_positions_m"]["light.island_pendant"]
    assert "z_m" not in stored and mdl.fabric.data["light_heights_m"] == {"light.island_pendant": 1.7}
    assert _rec(mdl)["z_m"] == 1.7, "the model still hands the record over with its height"
    # What an older Mapping sends back after a rollback: the stored record, whole.
    _old_schema_without_z()({"id": 1, "type": "padspan_ha/fabric_light_position_set",
                             "entity_id": "light.island_pendant", **stored})
    _call(ws_fabric_beacon_position_set, h, {"key": "ble:aa", "x_m": 1.0, "y_m": 1.0, "z_m": 0.9})
    assert "z_m" not in mdl.fabric.data["beacon_positions_m"]["ble:aa"]
    assert mdl.beacon_positions_m()["ble:aa"]["z_m"] == 0.9


def test_a_beacon_removed_takes_its_height_and_reset_spatial_keeps_the_lights(monkeypatch) -> None:
    """Reset Spatial Model clears the beacons and their heights with them;
    placed lights and devices (and so their heights) it keeps, as its own
    warning says ("lights ... are NOT touched")."""
    from custom_components.padspan_ha import ws_fabric
    from custom_components.padspan_ha.websocket import ws_fabric_reset_spatial
    mdl = _mdl()
    h = _hass(mdl)
    _place(h, z_m=2.1)
    _call(ws_fabric_beacon_position_set, h, {"key": "ble:aa", "x_m": 1.0, "y_m": 1.0, "floor_id": "main", "z_m": 0.9})
    assert mdl.fabric.data["beacon_heights_m"] == {"ble:aa": 0.9}

    async def _backup(*_a, **_k):
        return "bk_test"
    monkeypatch.setattr(ws_fabric, "_auto_backup", _backup)
    conn = MagicMock()
    _run(ws_fabric_reset_spatial(h, conn, {"id": 1}))
    assert not conn.send_error.called
    assert mdl.fabric.data["beacon_positions_m"] == {} and mdl.fabric.data["beacon_heights_m"] == {}
    assert _rec(mdl)["z_m"] == 2.1
