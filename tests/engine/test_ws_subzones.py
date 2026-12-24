# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The five sub-zone commands, of the engine's side (ws_subzones.py).

The first four cases came from the legacy file tests/test_subzones.py, which called each websocket handler with a
connection and a stand-in for Home Assistant's store. A case here calls the command through `commands.run` on the
engine's database, and it asserts on the reply what the legacy case asserted on the connection. The legacy handler
took a removed sub-zone's two entities out of Home Assistant's entity registry. The engine asks the bridge for that,
so a case here reads the request. Each other case is new, and its docstring says so.
"""
from __future__ import annotations

import logging
import re
from types import SimpleNamespace

import pytest

from padspan_engine import commands
from padspan_engine import house3d_store as H
from padspan_engine import quiet_errors as Q
from padspan_engine import subzones as SZ
from padspan_engine import ws_subzones as WS
from padspan_engine.const import DATA_FABRIC, DATA_SETTINGS, DATA_SUBZONES, DOMAIN, HOUSE3D_STORE_KEY, SUBZONES_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import db, stored

LIST, ADD, UPDATE, REMOVE, FROM_PIECE = (f"padspan_ha/{name}" for name in (
    "subzones_list", "subzone_add", "subzone_update", "subzone_remove", "subzone_from_piece"))
BED = {"name": "Bed", "floor_id": "main", "type": "poly",
       "points_m": [[0, 0], [2, 0], [2, 2], [0, 2]], "enter_m": 0.1, "leave_m": 0.3, "dwell_s": 5.0}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _engine(database, tmp_path, on: bool = True, answer: messages.Result | None = None) -> Engine:
    """An engine with the sub-zone switch as `on`, a solver's result with one labelled tag, and a bridge that gives
    `answer` for each request, or a true result."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    tag = {"kind": "private_ble", "user_label": "Alex", "x_m": 1, "y_m": 1, "floor_id": "main", "age_s": 1.0}
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data={"subzones_enabled": on}),
                           "presence_coordinator": SimpleNamespace(data={"k": tag})}
    engine.bridge.handler = lambda kind, data: answer or messages.Result(ok=True, result=True)
    return engine


def _result(reply: messages.Reply):
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


def _refused(reply: messages.Reply) -> tuple[str, str]:
    assert not reply.ok, f"the command sent a result: {reply.result}"
    return reply.code, reply.error


async def _saved(engine: Engine):
    """What the engine's database holds for the sub-zone store."""
    return await stored.Store(engine.database, SUBZONES_STORE_KEY).async_load()


async def test_writes_refused_while_off(database, tmp_path) -> None:
    engine = _engine(database, tmp_path, on=False)
    for name, data in ((ADD, {"zone": BED}), (REMOVE, {"zone_id": "sz_1"}), (FROM_PIECE, {"piece_id": "fur_00000000"})):
        assert _refused(await commands.run(engine, name, data)) == (WS.OFF_CODE, WS.OFF_MESSAGE)
    assert _result(await commands.run(engine, LIST, {})) == {"enabled": False, "zones": []}
    assert await _saved(engine) is None, "a refused write and a read leave the store unwritten"
    assert engine.bridge.asked == []


async def test_add_list_update_remove(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN][DATA_FABRIC] = SimpleNamespace(rooms_flat=lambda: {
        "Bedroom": {"type": "poly", "floor_id": "main", "points_m": [[-1, -1], [4, -1], [4, 4], [-1, 4]]}})
    added = _result(await commands.run(engine, ADD, {"zone": BED}))
    zid = added["zone"]["id"]
    assert re.fullmatch(r"sz_[0-9a-f]{8}", zid) and added["zone"]["room"] == "Bedroom"
    assert list((await _saved(engine))["zones"]) == [zid]
    assert added["enabled"] is True and [z["id"] for z in added["zones"]] == [zid]
    out = _result(await commands.run(engine, UPDATE, {"zone_id": zid, "zone": {"name": "Couch", "dwell_s": 2}}))
    assert out["zone"]["name"] == "Couch" and out["zone"]["points_m"] == BED["points_m"]
    out = _result(await commands.run(engine, UPDATE, {"zone_id": zid, "zone": {"type": "circle", "cx_m": 1, "cy_m": 1, "r_m": 1}}))
    assert out["zone"]["type"] == "circle" and "points_m" not in out["zone"]
    assert engine.bridge.asked == [], "no write but the removal asks the bridge"
    out = _result(await commands.run(engine, REMOVE, {"zone_id": zid}))
    assert out["removed"] == zid and out["zones"] == [] and await _saved(engine) == {"zones": {}}
    # The legacy handler removed the two entities itself. The engine names the sub-zone, and the bridge removes them.
    assert [(request.type, request.data) for request in engine.bridge.asked] == [("subzone_entities_remove", {"zone_id": zid})]


async def test_from_piece(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    piece = {"id": "fur_0000abcd", "label": "Our bed", "floor_id": "main", "x_m": 1, "y_m": 1, "rotation": 0,
             "recipe": {"kind": "bed", "params": {}, "colors": [], "width_m": 1.6, "depth_m": 2.0, "height_m": 0.5}}
    await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save({**H.empty(), "pieces": {"fur_0000abcd": piece}})
    z = _result(await commands.run(engine, FROM_PIECE, {"piece_id": "fur_0000abcd"}))["zone"]
    assert z["name"] == "Our bed" and z["piece_id"] == "fur_0000abcd" and len(z["points_m"]) == 4
    assert SZ.depth_m(z, 1, 1) == pytest.approx(0.8)
    assert _refused(await commands.run(engine, FROM_PIECE, {"piece_id": "fur_ffffffff"})) == (
        "not_found", "That piece of furniture isn't there any more.")
    # New: the name that the command gives goes before the piece's label.
    named = _result(await commands.run(engine, FROM_PIECE, {"piece_id": "fur_0000abcd", "name": "Guest bed"}))["zone"]
    assert named["name"] == "Guest bed"


async def test_own_sensors_refused(database, tmp_path) -> None:
    """A sub-zone fed by PadSpan's own occupied sensor would hold itself on. The engine reads the entity's platform
    from its view of Home Assistant's entity registry."""
    engine = _engine(database, tmp_path)
    engine.entities.replace([{"entity_id": "binary_sensor.padspan_sofa_occupied", "platform": DOMAIN},
                             {"entity_id": "binary_sensor.fp2_sofa", "platform": "example_radar"}])
    assert WS._own_sensor(engine, "binary_sensor.padspan_sofa_occupied") is True
    assert WS._own_sensor(engine, "binary_sensor.fp2_sofa") is False
    assert WS._own_sensor(engine, "binary_sensor.not_in_the_registry") is False
    assert _refused(await commands.run(engine, ADD, {"zone": {**BED, "sensor": "binary_sensor.padspan_sofa_occupied"}})) == (
        "invalid", "A sub-zone's presence sensor can't be one of PadSpan's own sensors.")
    assert await _saved(engine) is None
    assert _result(await commands.run(engine, ADD, {"zone": {**BED, "sensor": "binary_sensor.fp2_sofa"}}))["zone"]["sensor"] == "binary_sensor.fp2_sofa"


async def test_a_sub_zone_that_is_not_there_is_refused_and_asks_the_bridge_for_nothing(database, tmp_path) -> None:
    """New: an update and a removal of an id that the store does not hold get the legacy code and sentence, and the
    removal sends no request."""
    engine = _engine(database, tmp_path)
    gone = ("not_found", "That sub-zone isn't there any more.")
    assert _refused(await commands.run(engine, UPDATE, {"zone_id": "sz_00000000", "zone": {"name": "Desk"}})) == gone
    assert _refused(await commands.run(engine, REMOVE, {"zone_id": "sz_00000000"})) == gone
    assert engine.bridge.asked == [] and await _saved(engine) is None


async def test_a_zone_that_cannot_be_stored_gets_the_stores_sentence(database, tmp_path) -> None:
    """New: the store's own sentence reaches the person, under the code `invalid`, and nothing is written."""
    engine = _engine(database, tmp_path)
    code, message = _refused(await commands.run(engine, ADD, {"zone": {**BED, "points_m": [[0, 0], [1, 1]]}}))
    with pytest.raises(SZ.ZoneError) as caught:
        SZ.normalise_zone("sz_1", {**BED, "points_m": [[0, 0], [1, 1]]})
    assert (code, message) == ("invalid", str(caught.value)) and message
    assert await _saved(engine) is None


async def test_a_bridge_that_does_not_remove_the_entities_is_logged_and_counted_and_the_removal_holds(database, tmp_path, caplog) -> None:
    """New: the sub-zone is gone from the store before the engine asks the bridge. A bridge that gives no true result
    leaves the two entities in Home Assistant, and the command still gives its result."""
    engine = _engine(database, tmp_path, answer=messages.Result(ok=False, error="no result in time"))
    zid = _result(await commands.run(engine, ADD, {"zone": BED}))["zone"]["id"]
    with caplog.at_level(logging.WARNING, logger="padspan_engine.ws_subzones"):
        out = _result(await commands.run(engine, REMOVE, {"zone_id": zid}))
    assert out == {"removed": zid, "enabled": True, "zones": []} and await _saved(engine) == {"zones": {}}
    assert Q.COUNTS["ws_subzones:entities_remove"] == 1
    assert zid in caplog.text and "no result in time" in caplog.text
    # A bridge that removes them is not counted.
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN].pop(DATA_SUBZONES, None)
    zid = _result(await commands.run(engine, ADD, {"zone": BED}))["zone"]["id"]
    _result(await commands.run(engine, REMOVE, {"zone_id": zid}))
    assert Q.COUNTS["ws_subzones:entities_remove"] == 1


async def test_the_list_names_who_is_in_each_sub_zone(database, tmp_path, monkeypatch) -> None:
    """New: the list gives each sub-zone with the people whom the monitor holds for it."""
    engine = _engine(database, tmp_path)
    zid = _result(await commands.run(engine, ADD, {"zone": BED}))["zone"]["id"]
    monkeypatch.setattr(SZ.SubzoneMonitor, "current", lambda self, eng, coord: {zid: ["Alex"]})
    listed = _result(await commands.run(engine, LIST, {}))
    assert listed["enabled"] is True and [(z["id"], z["people"]) for z in listed["zones"]] == [(zid, ["Alex"])]


async def test_a_command_without_its_field_is_a_fault_of_the_bridge(database, tmp_path) -> None:
    """New: the bridge's schema requires each field below, so a command without one is refused as a fault."""
    engine = _engine(database, tmp_path)
    for name, data in ((ADD, {}), (ADD, {"zone": "Bed"}), (UPDATE, {"zone": {}}), (UPDATE, {"zone_id": "sz_1"}),
                       (REMOVE, {}), (FROM_PIECE, {})):
        assert _refused(await commands.run(engine, name, data))[0] == commands.INVALID, (name, data)
