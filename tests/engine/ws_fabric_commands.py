# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The house and the helpers of the ported legacy cases of the commands of the fabric (ws_fabric.py in the engine
package). This module holds no test.

A legacy case made a stand-in for Home Assistant with a model store and a fabric store on fake stores, called the
websocket handler with a connection, and read the stores. A ported case makes an engine on its own database in
`tmp_path`, with each store that the engine's start makes, runs the command through `commands.run`, and reads the
same stores. `call` gives the result, or `{"error": code, "message": sentence}`, as the legacy `_call` helpers did.

The engine holds no licence key. A legacy case gave the settings a key, or no key, and its port gives the engine the
bridge's answer for that key in the input `features` (`ANSWERS`). A legacy case with no key gives no answer, so the
engine runs at the tier `free` with no add-on. The automatic backup is the engine's request to the bridge, and the
bridge in the house answers each request with `BACKUP_ID`.
"""
from __future__ import annotations

from typing import Any

import pytest

from padspan_engine import commands, licence, start
from padspan_engine.const import DATA_CALIBRATION, DATA_FABRIC, DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import db, stored

P = "padspan_ha/"
SCANNER_REMOVE = P + "fabric_scanner_remove"
LIGHT_SET = P + "fabric_light_position_set"
LIGHT_HEIGHT = P + "fabric_light_height_set"
LIGHT_REMOVE = P + "fabric_light_remove"
BEACON_SET = P + "fabric_beacon_position_set"
BEACON_HEIGHT = P + "fabric_beacon_height_set"
BEACON_REMOVE = P + "fabric_beacon_remove"
ROOM_ADD = P + "fabric_room_add"
ROOM_REMOVE = P + "fabric_room_remove"
SYNC_MODE = P + "fabric_sync_mode_set"
SCANNER_SET = P + "fabric_scanner_position_set"
ELEVEN = (SCANNER_REMOVE, LIGHT_SET, LIGHT_HEIGHT, LIGHT_REMOVE, BEACON_SET, BEACON_HEIGHT, BEACON_REMOVE, ROOM_ADD,
          ROOM_REMOVE, SYNC_MODE, SCANNER_SET)
SCANNER_Z = P + "fabric_scanner_z_set"
FLOOR_ELEVATIONS = P + "fabric_floor_elevations_set"
CORRECT_ROOM = P + "fabric_correct_room"
ROOMS_MERGE = P + "fabric_rooms_merge"
TRUTH_CANDIDATES = P + "fabric_truth_candidates"
ROOMS_RECONCILE = P + "fabric_rooms_reconcile"
BARRIER_SET = P + "fabric_rf_barrier_set"
BARRIER_REMOVE = P + "fabric_rf_barrier_remove"
RAILS_STAMP = P + "fabric_rf_barrier_rails_stamp"
OPEN_EDGES = P + "fabric_open_edges_apply"
TRANSFORM_SET = P + "fabric_map_transform_set"
REANCHOR = P + "fabric_map_reanchor"
RESYNC = P + "fabric_resync"
RESET_SPATIAL = P + "fabric_reset_spatial"
RECEIVERS_TO_ROOMS = P + "receivers_to_rooms"
# The commands of the second part whose handler has its command's name.
FOURTEEN = (SCANNER_Z, FLOOR_ELEVATIONS, CORRECT_ROOM, ROOMS_MERGE, TRUTH_CANDIDATES, ROOMS_RECONCILE, BARRIER_SET,
            BARRIER_REMOVE, RAILS_STAMP, OPEN_EDGES, TRANSFORM_SET, REANCHOR, RESYNC, RESET_SPATIAL)
# The commands of the second part. The handler of receivers_to_rooms is the function receivers_to_rooms_command,
# because the pure rule of the command holds the name receivers_to_rooms in the same module.
FIFTEEN = (*FOURTEEN, RECEIVERS_TO_ROOMS)

BACKUP_ID = "bk_1"
PRO = {"tier": "pro", "addons": list(licence.ADDONS)}
# The bridge's answer for each kind of key of a legacy case. "free" is an install with no key: no answer.
ANSWERS: dict[str, dict | None] = {
    "pro": PRO,
    "free": None,
    "bright": {"tier": "bright", "addons": []},
    "lighting": {"tier": "free", "addons": ["lighting"]},
    "audio": {"tier": "free", "addons": ["audio"]},
}


@pytest.fixture
def opened():
    """Each database that a case opens, closed after the case."""
    held: list = []
    yield held
    stored.Store.waiting.clear()
    for connection in held:
        connection.close()


async def make_house(opened: list, folder, who: str = "pro") -> Engine:
    """A new engine on its own database in `folder`, with each store of the engine's start, the bridge's licence
    answer for the key `who`, and a bridge that makes a backup for each request."""
    connection = db.open_database(folder / "data" / db.DATABASE_NAME)
    opened.append(connection)
    (folder / "config" / ".storage").mkdir(parents=True, exist_ok=True)
    engine = Engine(database=connection, data_dir=folder / "data", config_dir=folder / "config")
    started = await start.start(engine)
    assert started.failed == {}, started.failed
    tier(engine, who)
    engine.bridge.handler = lambda kind, data: messages.Result(ok=True, result=BACKUP_ID)
    return engine


@pytest.fixture
async def house(opened, tmp_path) -> Engine:
    """The house at Pro."""
    return await make_house(opened, tmp_path)


def tier(engine: Engine, who: str) -> None:
    """The bridge's answer for the legacy case's key `who` (ANSWERS), in place of the answer the engine had."""
    answer = ANSWERS[who]
    if answer is None:
        engine.data[DOMAIN].pop(licence.FEATURES, None)
    else:
        licence.take_input(engine, answer)


async def call(engine: Engine, name: str, **data: Any) -> dict:
    """The command's result, or {"error": code, "message": sentence} for a refusal."""
    reply = await commands.run(engine, name, data)
    if not reply.ok:
        return {"error": reply.code, "message": reply.error}
    return reply.result


def model(engine: Engine):
    return engine.data[DOMAIN][DATA_MODEL]


def fabric(engine: Engine):
    return engine.data[DOMAIN][DATA_FABRIC]


def maps(engine: Engine):
    return engine.data[DOMAIN][DATA_MAPS]


def calibration(engine: Engine):
    return engine.data[DOMAIN][DATA_CALIBRATION]


def saves(monkeypatch) -> list[str]:
    """The key of each store that `Store.async_save` writes from now on, in order: the legacy count of a store's
    saves."""
    keys: list[str] = []
    real = stored.Store.async_save

    async def _save(self, data):
        keys.append(self.key)
        return await real(self, data)

    monkeypatch.setattr(stored.Store, "async_save", _save)
    return keys


def backups(engine: Engine) -> list[dict]:
    """The data of each request `auto_backup` that the engine sent the bridge, in order."""
    return [request.data for request in engine.bridge.asked if request.type == "auto_backup"]


def counting(engine: Engine) -> dict[str, int]:
    """The counts of the usage report from now on: the setting telemetry_enabled on, and the counts emptied. A legacy
    case counted each call of the module's `_bump`."""
    engine.data[DOMAIN][DATA_SETTINGS].data["telemetry_enabled"] = True
    engine.counts.clear()
    return engine.counts


def no_backup(engine: Engine) -> None:
    """A bridge that makes no backup: its answer to each request is a failure."""
    engine.bridge.handler = lambda kind, data: messages.Result(ok=False, error="no backup was made")
