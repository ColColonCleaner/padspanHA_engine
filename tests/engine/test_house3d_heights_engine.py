# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard's heights onto the placement records, in the engine (house3d_heights.py).

The cases came from the legacy file tests/test_house3d_heights.py, which ran the copy on a stand-in for Home
Assistant's store on disk. A case here runs it on the engine's database, with the real fabric store, the real model
store and the real store of Live Aboard's file. The file on disk is the store's rows, a restart is a new set of
store objects on the same database, the safety backup is the engine's request to the bridge, and "at Pro" is the
bridge's licence answer. The last three cases are new, and each docstring says so.

Held with the bridge, in the legacy file: the settings command that starts the copy when a person turns Live Aboard
on.
"""
from __future__ import annotations

import copy
import logging
import sqlite3
from types import SimpleNamespace

import pytest

from padspan_engine import commands, licence, start
from padspan_engine import fabric_store as FS
from padspan_engine import house3d_heights as M
from padspan_engine import quiet_errors as Q
from padspan_engine.const import (DATA_FABRIC, DATA_HOUSE3D, DATA_MODEL, DATA_SETTINGS, DOMAIN, FABRIC_STORE_KEY,
                                  HOUSE3D_STORE_KEY)
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.fabric_store import FabricStore
from padspan_engine.model_store import ModelStore
from padspan_engine.storage import db, stored

_FILE = {
    "schema": 1,
    "lights": {"light.island_pendant": {"z_m": 1.6, "kind": "pendant"},
               "light.hall_sconce": {"z_m": 2.0},
               "light.unplaced_lamp": {"z_m": 0.75, "kind": "lamp"}},
    "devices": {"sensor.lounge_temperature": {"z_m": 1.2},
                "ble:aa:bb": {"recipe": {"kind": "tag", "params": {}, "colors": []}, "z_m": 0.9}},
    "pieces": {}, "openings": {}, "figures": {}, "library": {},
}
_RECORDS = {
    "light.island_pendant": {"x_m": 3.0, "y_m": 1.0, "floor_id": "main", "color": "#fbbf24"},
    "light.hall_sconce": {"x_m": 6.0, "y_m": 0.2, "floor_id": "main"},
    "sensor.lounge_temperature": {"x_m": 1.0, "y_m": 2.0, "floor_id": "main"},
}
_FABRIC = {"floors": {}, "history": [], "scanner_positions_m": {"aa:01": {"x_m": 1, "y_m": 1, "z_m": 2.2, "floor_id": "main"}},
           "beacon_positions_m": {}, "rf_barriers_m": [], "light_positions_m": _RECORDS,
           "light_heights_m": {"light.hall_sconce": 2.4}}       # the sconce's height already on its record
PRO = {"tier": "pro", "addons": list(licence.ADDONS)}
BACKUP_ID = "bk_0000000000000001"


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def _boot(engine: Engine) -> Engine:
    """The engine starting: the fabric and the model read from the database afresh, and Live Aboard's file is not
    loaded."""
    mdl = ModelStore(engine)
    await mdl.async_setup()
    fab = FabricStore(engine)
    await fab.async_setup()
    mdl.attach_fabric(fab)
    engine.data[DOMAIN][DATA_MODEL] = mdl
    engine.data[DOMAIN][DATA_FABRIC] = fab
    engine.data[DOMAIN].pop(DATA_HOUSE3D, None)
    return engine


@pytest.fixture
async def house(database, tmp_path) -> Engine:
    """Live Aboard on at Pro, its file in the database, and a real fabric in the database. The bridge makes a backup
    for each request."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data={"atlas_3d_enabled": True})}
    licence.take_input(engine, PRO)
    engine.bridge.handler = lambda kind, data: messages.Result(ok=True, result=BACKUP_ID)
    await stored.Store(database, HOUSE3D_STORE_KEY).async_save(copy.deepcopy(_FILE))
    await stored.Store(database, FABRIC_STORE_KEY).async_save(copy.deepcopy(_FABRIC))
    return await _boot(engine)


@pytest.fixture
def saves(monkeypatch) -> list:
    """The legacy name of each store that a save writes, in order, from the moment that a case asks for it."""
    written: list = []
    real = stored.Store.async_save

    async def _counted(self, data):
        written.append(self.key)
        await real(self, data)

    monkeypatch.setattr(stored.Store, "async_save", _counted)
    return written


async def _rows(engine: Engine, key: str = HOUSE3D_STORE_KEY) -> dict:
    return await stored.Store(engine.database, key).async_load()


async def _heights(engine: Engine) -> dict:
    return (await _rows(engine, FABRIC_STORE_KEY)).get("light_heights_m", {})


async def _gone(engine: Engine) -> list:
    return (await _rows(engine, FABRIC_STORE_KEY)).get("light_heights_gone", [])


def _backups(engine: Engine) -> list[dict]:
    return [request.data for request in engine.bridge.asked if request.type == "auto_backup"]


async def test_heights_are_copied_onto_the_records_and_the_file_keeps_its_own(house, saves, caplog) -> None:
    caplog.set_level(logging.INFO)
    file_before = await _rows(house)
    got = await M.async_move_heights(house)
    assert got == {"copied": 2}
    assert await _heights(house) == {"light.hall_sconce": 2.4, "light.island_pendant": 1.6, "sensor.lounge_temperature": 1.2}, \
        "a record that has a height keeps it: the record wins"
    fabric = await _rows(house, FABRIC_STORE_KEY)
    assert fabric["light_positions_m"] == _RECORDS, "x, y, floor and looks exactly as they were"
    mdl = house.data[DOMAIN][DATA_MODEL]
    assert mdl.light_positions_m()["light.island_pendant"]["z_m"] == 1.6
    assert await _rows(house) == file_before, "Live Aboard's file is never stripped: an older PadSpan still reads its heights"
    assert saves == [FABRIC_STORE_KEY], "one write: the records"
    assert fabric["scanner_positions_m"]["aa:01"]["z_m"] == 2.2, "scanners untouched"
    assert fabric["history"][-1]["op"] == "migration:house3d_heights"
    assert any("onto their placement records" in r.getMessage() for r in caplog.records), "logged"


async def test_a_safety_backup_comes_before_the_first_write_and_holds_the_records_as_they_were(house) -> None:
    """The bridge takes the fabric's part at the request. At that moment the database still holds the records as
    they were, so the backup holds them."""
    at_the_request: list = []

    def _bridge(kind, data):
        row = house.database.execute("SELECT updated_at FROM json_rows WHERE name = ?", (FABRIC_STORE_KEY,)).fetchone()
        at_the_request.append((kind, row))
        return messages.Result(ok=True, result=BACKUP_ID)

    house.engine_row = house.database.execute("SELECT updated_at FROM json_rows WHERE name = ?", (FABRIC_STORE_KEY,)).fetchone()
    house.bridge.handler = _bridge
    await M.async_move_heights(house)
    asked = _backups(house)
    assert len(asked) == 1 and asked[0]["store_keys"] == [FABRIC_STORE_KEY]
    assert "Live Aboard" in asked[0]["note"]
    assert at_the_request == [("auto_backup", house.engine_row)], "taken before the write"
    assert (await _rows(house, FABRIC_STORE_KEY))[M.BACKUP_MARK] == BACKUP_ID


async def test_no_backup_no_move(house, saves) -> None:
    house.bridge.handler = lambda kind, data: messages.Result(ok=False, error="the bridge made no backup")
    assert await M.async_move_heights(house) == {"copied": 0}
    assert saves == [] and await _heights(house) == {"light.hall_sconce": 2.4}


async def test_a_second_run_finds_nothing_to_do_and_writes_nothing(house, saves) -> None:
    await M.async_move_heights(house)
    before = (await _rows(house), await _rows(house, FABRIC_STORE_KEY))
    saves.clear()
    assert await M.async_move_heights(house) == {"copied": 0}
    await _boot(house)
    saves.clear()
    assert await M.async_move_heights(house) == {"copied": 0}, "after a restart too"
    assert saves == [] and (await _rows(house), await _rows(house, FABRIC_STORE_KEY)) == before
    assert len(_backups(house)) == 1


async def test_default_chosen_after_the_move_is_never_undone(house) -> None:
    """Review finding 7: Default (null) is a decided height; the file's copy
    never comes back over it."""
    await M.async_move_heights(house)
    mdl = house.data[DOMAIN][DATA_MODEL]
    assert await mdl.async_set_light_heights({"light.island_pendant": None}) == []
    assert await M.async_move_heights(await _boot(house)) == {"copied": 0}
    assert (await _heights(house))["light.island_pendant"] is None
    assert house.data[DOMAIN][DATA_MODEL].light_positions_m()["light.island_pendant"]["z_m"] is None


async def test_a_device_placed_after_the_move_is_copied_at_the_next_start_with_no_new_backup(house) -> None:
    await M.async_move_heights(house)
    fab = house.data[DOMAIN][DATA_FABRIC]
    await fab.async_spatial_update(set_lights={"light.unplaced_lamp": {"x_m": 2.0, "y_m": 2.0, "floor_id": "main"}})
    assert await M.async_move_heights(await _boot(house)) == {"copied": 1}
    assert (await _heights(house))["light.unplaced_lamp"] == 0.75
    assert len(_backups(house)) == 1, "only the first move takes a backup"


async def test_a_height_set_while_the_backup_is_written_is_never_overwritten(house) -> None:
    """Re-review finding 4: the backup awaits the bridge; a height set (or
    Default chosen) on the Atlas meanwhile stays, the file's older one is
    not copied over it."""
    mdl = house.data[DOMAIN][DATA_MODEL]
    real_ask = house.bridge.ask

    async def _meanwhile(request_type, data=None, timeout_s=None):
        result = await real_ask(request_type, data, timeout_s)
        assert await mdl.async_set_light_heights({"light.island_pendant": 1.9, "sensor.lounge_temperature": None}) == []
        return result

    house.bridge.ask = _meanwhile
    await M.async_move_heights(house)
    assert len(_backups(house)) == 1
    assert await _heights(house) == {"light.hall_sconce": 2.4, "light.island_pendant": 1.9, "sensor.lounge_temperature": None}


async def test_the_safety_backup_is_taken_once_however_long_the_history_grows(house) -> None:
    """Re-review finding 5: the history keeps only the last 200 changes, and
    every placement saved adds one; a later copy must not take another
    automatic backup (the automatic ones are capped, and would push out
    "Before Reset Spatial Model" or the Bright import's)."""
    await M.async_move_heights(house)
    fab = house.data[DOMAIN][DATA_FABRIC]
    for i in range(FS._HISTORY_CAP + 5):
        await fab.async_spatial_update(set_lights={"light.hall_sconce": {"x_m": 6.0 + i / 1000, "y_m": 0.2, "floor_id": "main"}})
    assert not any(e.get("op") == M.MOVE_OP for e in fab.data["history"]), "the copy's own entry has aged out"
    await fab.async_spatial_update(set_lights={"light.unplaced_lamp": {"x_m": 2.0, "y_m": 2.0, "floor_id": "main"}})
    assert await M.async_move_heights(await _boot(house)) == {"copied": 1}
    assert len(_backups(house)) == 1, "only the first copy takes a backup"
    assert (await _rows(house, FABRIC_STORE_KEY))[M.BACKUP_MARK] == BACKUP_ID


async def test_a_fabric_only_restore_of_an_older_backup_gets_its_heights_back(house) -> None:
    """Review finding 5: the file still has them, so the next start copies
    them again onto the restored records."""
    await M.async_move_heights(house)
    await stored.Store(house.database, FABRIC_STORE_KEY).async_save(copy.deepcopy(_FABRIC))   # the restore: records as before the move
    assert await M.async_move_heights(await _boot(house)) == {"copied": 2}
    assert (await _heights(house))["light.island_pendant"] == 1.6


async def test_a_record_that_could_not_be_saved_is_tried_again(house, monkeypatch) -> None:
    """The legacy case lost the fabric's write without an error, as Home Assistant's store does, and the read back
    found it. The engine's store raises when its write fails. The start's step catches that, and a later start
    copies the heights."""
    real = stored.Store.async_save

    async def _fails(self, data):
        if self.key == FABRIC_STORE_KEY:
            raise sqlite3.OperationalError("database or disk is full")
        await real(self, data)

    with monkeypatch.context() as patch:
        patch.setattr(stored.Store, "async_save", _fails)
        with pytest.raises(sqlite3.OperationalError):
            await M.async_move_heights(house)
        await _boot(house)
        assert await start.move_heights(house) is None
    assert await _heights(house) == {"light.hall_sconce": 2.4}
    assert await M.async_move_heights(await _boot(house)) == {"copied": 2}, "a later start moves them"


@pytest.mark.parametrize("why", ["off", "below_pro", "no_file", "newer"])
async def test_off_below_pro_no_file_or_a_newer_file_nothing_is_read_or_written(house, saves, why) -> None:
    if why == "off":
        house.data[DOMAIN][DATA_SETTINGS].data["atlas_3d_enabled"] = False
    elif why == "below_pro":
        licence.take_input(house, {"tier": "bright", "addons": ["maps"]})
    elif why == "no_file":
        await stored.Store(house.database, HOUSE3D_STORE_KEY).async_remove()
    else:
        await stored.Store(house.database, HOUSE3D_STORE_KEY).async_save({**copy.deepcopy(_FILE), "schema": 2})
        saves.clear()
    before = await _rows(house, FABRIC_STORE_KEY)
    assert await M.async_move_heights(house) == {"copied": 0}
    assert saves == [] and await _rows(house, FABRIC_STORE_KEY) == before and _backups(house) == []
    if why in ("off", "below_pro", "no_file"):
        assert DATA_HOUSE3D not in house.data[DOMAIN], "not even read"


async def test_an_unreadable_file_is_left_alone(house, saves, monkeypatch) -> None:
    real = stored.Store.async_load

    async def _fails(self):
        if self.key == HOUSE3D_STORE_KEY:
            raise sqlite3.OperationalError("disk I/O error")
        return await real(self)

    monkeypatch.setattr(stored.Store, "async_load", _fails)
    assert await M.async_move_heights(house) == {"copied": 0}
    assert saves == []


# ═══ gaps review 2026-10-06, finding 1: a height Auto position cleared ═══════
# The file keeps its copy of a height for an older PadSpan. Once a record that
# had its height decided is removed (Auto position), that copy is out of date
# (fabric_store "light_heights_gone"): never copied onto the device's next
# record, until Live Aboard writes it a new height in its file.

async def _auto_position_and_place_again(house: Engine, eid: str = "light.island_pendant") -> None:
    """Auto position (the record and its height go), then the device dropped
    on the map again and saved with no height."""
    mdl = house.data[DOMAIN][DATA_MODEL]
    await mdl.async_remove_light_position_m(eid)
    await mdl.fabric.async_spatial_update(set_lights={eid: dict(_RECORDS[eid])}, op="light_set")


async def test_a_height_auto_position_cleared_is_never_copied_back_from_the_file(house) -> None:
    """The finding's own steps: 1.6 copied from the file, 0.9 set on the
    Atlas, Auto position (it says the 0.90 m was cleared), the pendant dropped
    again and saved: the next start must not bring 1.6 back."""
    assert await M.async_move_heights(house) == {"copied": 2}
    mdl = house.data[DOMAIN][DATA_MODEL]
    assert await mdl.async_set_light_heights({"light.island_pendant": 0.9}) == []
    await _auto_position_and_place_again(house)
    assert await _gone(house) == ["light.island_pendant"], "the file's 1.6 is out of date from the removal on"
    assert await M.async_move_heights(await _boot(house)) == {"copied": 0}
    assert "light.island_pendant" not in await _heights(house), "no height: Live Aboard draws its default"
    assert "z_m" not in (await _boot(house)).data[DOMAIN][DATA_MODEL].light_positions_m()["light.island_pendant"]
    assert (await _rows(house))["lights"]["light.island_pendant"]["z_m"] == 1.6, "the file still keeps its copy for an older PadSpan"


async def test_a_record_removed_with_no_height_decided_leaves_the_files_height_live(house) -> None:
    """Auto position took no height (the record had none decided, the view
    drew the file's): nothing is out of date, and the move copies it as ever."""
    mdl = house.data[DOMAIN][DATA_MODEL]
    await mdl.async_remove_light_position_m("light.island_pendant")
    assert await _gone(house) == []
    await mdl.fabric.async_spatial_update(set_lights={"light.island_pendant": dict(_RECORDS["light.island_pendant"])})
    assert await M.async_move_heights(await _boot(house)) == {"copied": 2}
    assert (await _heights(house))["light.island_pendant"] == 1.6


async def test_a_height_live_aboard_writes_after_that_counts_again(house) -> None:
    """The newest height wins: once the cleared device has a new height in
    Live Aboard's file (written while it had no record), the next record gets
    that one."""
    await M.async_move_heights(house)
    mdl = house.data[DOMAIN][DATA_MODEL]
    await mdl.async_remove_light_position_m("light.island_pendant")
    assert await _gone(house) == ["light.island_pendant"]
    reply = await commands.run(house, "padspan_ha/house3d_edit", {"lights": {"light.island_pendant": {"z_m": 1.3, "kind": "pendant"}},
                                                                    "heights_set": ["light.island_pendant"]})
    assert reply.ok, f"{reply.code}: {reply.error}"
    assert reply.result["light_heights_gone"] == []
    assert await _gone(house) == [] and (await _rows(house))["lights"]["light.island_pendant"]["z_m"] == 1.3
    await mdl.fabric.async_spatial_update(set_lights={"light.island_pendant": dict(_RECORDS["light.island_pendant"])})
    assert await M.async_move_heights(await _boot(house)) == {"copied": 1}
    assert (await _heights(house))["light.island_pendant"] == 1.3


async def test_a_read_back_that_fails_counts_nothing_and_a_later_start_tries_again(house, monkeypatch) -> None:
    """New: the copy counts only once the records read back from the database with the heights. A read that fails
    after the write is counted under the module's quiet error site, the copy reports nothing, and a later start
    finds the heights on the records."""
    real = stored.Store.async_load
    state = {"fail": False}

    async def _load(self):
        if state["fail"] and self.key == FABRIC_STORE_KEY:
            raise sqlite3.OperationalError("disk I/O error")
        return await real(self)

    real_update = FabricStore.async_spatial_update

    async def _then_fail(self, **kw):
        out = await real_update(self, **kw)
        state["fail"] = True
        return out

    monkeypatch.setattr(stored.Store, "async_load", _load)
    monkeypatch.setattr(FabricStore, "async_spatial_update", _then_fail)
    assert await M.async_move_heights(house) == {"copied": 0}
    assert Q.COUNTS["house3d_heights:move_heights"] == 1
    state["fail"] = False
    assert (await _heights(house))["light.island_pendant"] == 1.6, "the write itself held"
    assert await M.async_move_heights(await _boot(house)) == {"copied": 0}, "nothing is left to copy"


async def test_the_starts_step_runs_the_copy_and_a_fault_costs_the_start_nothing(house, monkeypatch) -> None:
    """New: the legacy setup ran the copy after the strip of the ignored devices and took a fault as a warning. The
    engine's start has that step as `move_heights`."""
    assert await start.move_heights(house) == {"copied": 2}

    async def _fails(engine):
        raise RuntimeError("a made-up fault of the copy")

    monkeypatch.setattr(M, "async_move_heights", _fails)
    assert await start.move_heights(house) is None


async def test_after_the_start_the_strip_runs_before_the_copy(house, monkeypatch) -> None:
    """New: the engine's process runs one task after the start, with the two steps in the legacy order."""
    order: list = []

    async def _strip(engine):
        order.append("strip")
        return {"pins": 0, "plan_beacons": 0, "points": 0}

    async def _move(engine):
        order.append("heights")
        return {"copied": 0}

    monkeypatch.setattr(start, "strip_ignored", _strip)
    monkeypatch.setattr(start, "move_heights", _move)
    assert await start.after_start(house) == {"strip_ignored": {"pins": 0, "plan_beacons": 0, "points": 0}, "move_heights": {"copied": 0}}
    assert order == ["strip", "heights"]
