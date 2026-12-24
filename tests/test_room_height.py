# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A room's own height, for Live Aboard (room_meta[room].height_m).

Height was per HA floor only, so a double-height living room made every wall
on its floor rise through the floor above. A room may now carry its own
height: metres from its floor to the top of its space (the measure of a
floor's floor_to_floor_m); none means its floor's, exactly as before. Held
here:
- the value: a finite number, kept 1.5 m to ROOM_HEIGHT_MAX_M (30 m); anything else none;
- padspan_ha/room_height_set: its schema (an undeclared key refused, null
  clears), a room not on the map refused, a drawn room with no room_meta
  entry given one (the fabric's floor), set and cleared;
- model_update (the settings page's colour editor) keeps a stored height it
  was not sent; only an explicit null clears it;
- a load keeps it, model_get hands it over (room_meta), a backup and its
  restore keep it;
- positioning never reads it: the floors' elevations are what they were.

The rule that the house model's read hands over room_meta (ws_model.model_get) is in tests/engine/test_room_height.py.
The engine holds the body of room_height_set, so that file also holds the cases of the handler: a height set and
cleared, a drawn room with no entry, each refusal, and a split level. This file keeps the command's schema, which
stays with the bridge, and the backup case.
"""

from __future__ import annotations

import asyncio
import copy
import math
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
import voluptuous as vol

from custom_components.padspan_ha.const import DATA_FABRIC, DATA_MODEL, DATA_SETTINGS, DOMAIN, MAPS_STORE_KEY, MODEL_STORE_KEY
from custom_components.padspan_ha.fabric_store import FabricStore
from custom_components.padspan_ha.model_store import ModelStore
from custom_components.padspan_ha.websocket import ws_room_height_set


def _fab() -> FabricStore:
    f = FabricStore.__new__(FabricStore)
    f.hass = MagicMock()
    f.store = AsyncMock()
    f.store.async_save = AsyncMock()
    f.data = {"floors": {"g": {"committed": False, "rooms": {
        "Living": {"type": "poly", "floor_id": "g", "points_m": [[0, 0], [6, 0], [6, 8], [0, 8]]},
        "Kitchen": {"type": "poly", "floor_id": "g", "points_m": [[6, 0], [12, 0], [12, 8], [6, 8]]}}},
        "u": {"committed": False, "rooms": {
            "Gallery": {"type": "poly", "floor_id": "u", "points_m": [[6, 0], [12, 0], [12, 8], [6, 8]]}}}},
        "history": [], "scanner_positions_m": {}, "beacon_positions_m": {}, "rf_barriers_m": [], "light_positions_m": {}}
    return f


def _mdl() -> ModelStore:
    m = ModelStore.__new__(ModelStore)
    m.hass = MagicMock()
    m.store = AsyncMock()
    m.store.async_save = AsyncMock()
    m.data = {"floors": [{"id": "g", "name": "Ground", "level": 0, "floor_to_floor_m": 2.8},
                         {"id": "u", "name": "Upstairs", "level": 1}],
              "room_meta": {"Kitchen": {"floor_id": "g", "color": "#112233"}},
              "map_transforms": {}}
    m.fabric = _fab()
    return m


def _hass(mdl):
    h = MagicMock()
    h.data = {DOMAIN: {DATA_MODEL: mdl, DATA_FABRIC: mdl.fabric, DATA_SETTINGS: SimpleNamespace(data={})}}
    return h


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _wire(msg):
    """The message as Home Assistant hands it over: through the command's own schema."""
    return vol.Schema({vol.Required("id"): int, **ws_room_height_set.ws_schema})(
        {"id": 1, "type": "padspan_ha/room_height_set", **msg})


# ═══ room_height_set ═════════════════════════════════════════════════════════

def test_the_schema_takes_a_number_or_null_and_nothing_else() -> None:
    assert _wire({"room": "Living", "height_m": "5.6"})["height_m"] == 5.6
    assert _wire({"room": "Living", "height_m": None})["height_m"] is None
    for bad in ({"height_m": 5.6}, {"room": "", "height_m": 5.6},
                {"room": "Living", "height_m": 5.6, "floor_id": "g"}, {"room": "Living", "height_m": "tall"}):
        with pytest.raises(vol.Invalid):
            _wire(bad)


def test_the_schema_passes_a_nan_which_the_engines_handler_refuses() -> None:
    """The schema coerces the text "nan" to the float, and the engine's handler refuses it
    (tests/engine/test_room_height.py)."""
    assert math.isnan(_wire({"room": "Kitchen", "height_m": "nan"})["height_m"])


def test_a_backup_and_its_restore_keep_it(monkeypatch) -> None:
    from custom_components.padspan_ha import ws_backup
    from tests.test_house3d_store import _capture_backups
    box = _capture_backups(monkeypatch)
    mdl = _mdl()
    h = _hass(mdl)
    h.async_add_executor_job = AsyncMock(return_value=False)
    assert _run(mdl.async_set_room_height("Kitchen", 5.6))[0]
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
    assert bk["stores"][MODEL_STORE_KEY]["room_meta"]["Kitchen"]["height_m"] == 5.6
    assert _run(mdl.async_set_room_height("Kitchen", None))[0]
    assert "height_m" not in mdl.room_meta()["Kitchen"]
    # Model with Maps (a restore refuses one without the other: map placements).
    keys = [MODEL_STORE_KEY] + ([MAPS_STORE_KEY] if MAPS_STORE_KEY in bk["stores"] else [])
    conn = MagicMock()
    _run(ws_backup.ws_store_backup_restore(h, conn, {"id": 2, "backup_id": bk["id"], "store_keys": keys}))
    assert not conn.send_error.called, conn.send_error.call_args
    assert saved[MODEL_STORE_KEY]["room_meta"]["Kitchen"]["height_m"] == 5.6
    assert mdl.room_meta()["Kitchen"]["height_m"] == 5.6, "in memory too"
