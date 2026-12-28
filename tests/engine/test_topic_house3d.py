# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `house3d`: the 3D house of Live Aboard, one content for each role (topics.py).

Each case is new. The legacy read `house3d_get` answered each user, and Live Aboard read it when its view opened and
after each change of its own. The topic's state is one entity `house3d` with the fields of that read that the engine
makes. The two fields of a robot vacuum's map come from a module of the bridge, and the topic table gives them to
the bridge (`by the bridge`). The engine makes the state at the topic's first stream, after each command that changed
something, and at most once in 30s after a poll (topics.PREPARE_EVERY_S, topics.PREPARE_AFTER_A_COMMAND, process.py).

The cases with a stream run a real frame loop with the stores that the engine's start makes. The other cases make an
engine on its own database, as the cases of the 3D house's commands do (tests/engine/house3d_commands.py). The rules
of the file, of the scanned plans' furniture and of the model library are in the test files of those modules.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
from types import SimpleNamespace

import pytest

from padspan_engine import house3d_models, house3d_store, licence, quiet_errors, topics, ws_house3d_import
from padspan_engine.const import DATA_HOUSE3D, DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN, FREE_BASICS_FROM_TS, HOUSE3D_STORE_KEY
from padspan_engine.contract import messages
from padspan_engine.contract.frames import Kind
from padspan_engine.storage import db, stored
from tests.engine.house3d_commands import BACKUP_ID, PRO, _engine, _seed
from tests.engine.test_process_streams import TABLE, Loop, _run

MEMBER = messages.Subscribe(topic="house3d", client_class="desktop", role="member")
ADMINISTRATOR = messages.Subscribe(topic="house3d", client_class="desktop", role="administrator")
ROW = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]["house3d"]
TOKEN = "made-up-owner-token"
# A 3D file with one piece that names a furniture model, and one shared piece with its owner token.
FILE = {**house3d_store.empty(),
        "pieces": {"fur_00000001": {"id": "fur_00000001", "label": "Example chair",
                                    "recipe": {"kind": "model", "params": {"model": "Test-Lib/1"}}}},
        "library": {"submissions": {"sub_1": {"owner_token": TOKEN, "label": "Example chair"}}}}
CHAIR = {"key": "Test-Lib/1", "model": "chair/chair.obj", "rotation": 0, "width_m": 0.5, "depth_m": 0.5, "height_m": 0.9,
         "name": "Chair", "creator": "Example", "license": "CC0-1.0", "not_for_the_view": 1}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _catalog(engine) -> None:
    """A model library with two models. The 3D file names the first one."""
    folder = house3d_models.models_dir(house3d_models._config_dir(engine)) / "Test-Lib"
    folder.mkdir(parents=True)
    (folder / "catalog.json").write_text(json.dumps({"items": [CHAIR, {**CHAIR, "key": "Test-Lib/2"}]}), encoding="utf-8")


def _scan(engine) -> None:
    """One scanned plan with a table, and a place for the plan in the house."""
    table = {"recipe": {"kind": "table", "width_m": 1.2, "depth_m": 0.8, "height_m": 0.75}, "at": [0.5, 0.5], "label": "Table"}
    engine.data[DOMAIN][DATA_MAPS] = SimpleNamespace(list_maps=lambda: [{"id": "m1", "kind": "scan", "scan": {"furniture": [table]}}])
    engine.data[DOMAIN][DATA_MODEL] = SimpleNamespace(map_transform=lambda map_id: {"rotation_rad": 0.0},
                                                      map_frac_to_metres=lambda fx, fy, map_id: (4.0 * fx, 3.0 * fy))


async def _fields(engine) -> dict:
    """The entity's fields after a new prepare of the topic."""
    await topics.PREPARE["house3d"](engine)
    state = topics.state(engine, "house3d", "member")
    assert list(state) == ["house3d"]
    return state["house3d"]


def test_each_role_gets_one_entity_with_the_fields_that_the_engine_makes(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=1)
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=2)
        member = (await loop.until(lambda: loop.sent(1)))[0]
        administrator = (await loop.until(lambda: loop.sent(2)))[0]
        assert member[0] == administrator[0] == "SNAPSHOT"
        assert list(member[3]["entities"]) == ["house3d"] == list(administrator[3]["entities"])
        fields = member[3]["entities"]["house3d"]
        assert fields == administrator[3]["entities"]["house3d"]
        # A house with nothing in 3D: the empty file, which this version can write, and no furniture to draw.
        assert fields == {"enabled": house3d_store.enabled(engine), "data": house3d_store.empty(), "writable": True,
                          "counts": {section: 0 for section in house3d_store.SECTIONS}}

    _run(tmp_path, database, steps)
    # The table: each field of the legacy read is in the stream, or the bridge serves it.
    assert ROW["access"] == "each role" and ROW["side"] == "engine"
    assert ROW["streams"] == {"each role": ["counts", "data", "enabled", "models", "scan_pieces", "writable"]}
    assert ROW["by the bridge"]["padspan_ha/house3d_get"]["fields"] == ["robot_map", "robot_pieces"]
    assert "house3d" not in topics.BY_ROLE and "house3d" not in topics.ADMINISTRATOR_ONLY and topics.NOT_YET == ()


async def test_the_file_has_no_owner_token_and_a_guide_is_there_only_when_it_holds_something(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    await _seed(engine, FILE)
    fields = await _fields(engine)
    assert sorted(fields) == ["counts", "data", "enabled", "writable"], "no model library and no scanned plan"
    store = engine.data[DOMAIN][DATA_HOUSE3D]
    assert store.data["library"]["submissions"]["sub_1"]["owner_token"] == TOKEN, "the token stays in the file"
    assert TOKEN not in json.dumps(fields) and fields["data"]["library"]["submissions"]["sub_1"] == {"label": "Example chair"}
    assert fields["data"]["pieces"] == store.data["pieces"] and fields["counts"] == store.counts() and fields["counts"]["pieces"] == 1
    assert fields["enabled"] is True and fields["writable"] is True

    _catalog(engine)
    _scan(engine)
    fields = await _fields(engine)
    assert sorted(fields) == ROW["streams"]["each role"]
    assert fields["models"] == {"url": house3d_models.MODELS_URL,
                                "items": {"Test-Lib/1": {key: CHAIR.get(key) for key in house3d_models._ITEM_KEYS}}}
    assert list(fields["scan_pieces"]) == ["scan_m1_0"] and fields["scan_pieces"] == ws_house3d_import.scan_pieces(engine)
    assert (fields["scan_pieces"]["scan_m1_0"]["x_m"], fields["scan_pieces"]["scan_m1_0"]["y_m"]) == (2.0, 1.5)
    assert not {"robot_pieces", "robot_map"} & set(fields)


async def test_the_switch_and_a_newer_file_show_in_their_fields(database, tmp_path) -> None:
    engine = _engine(database, tmp_path, on=False)
    await _seed(engine, {**FILE, "schema": house3d_store.SCHEMA + 1})
    fields = await _fields(engine)
    assert fields["enabled"] is False and fields["writable"] is False
    assert fields["data"]["schema"] == house3d_store.SCHEMA + 1 and fields["counts"]["pieces"] == 1, "the file goes out as it is"


async def test_the_scanned_plans_furniture_follows_the_gate_of_advanced_map_creation(database, tmp_path, monkeypatch) -> None:
    engine = _engine(database, tmp_path, answer=None)
    _scan(engine)
    assert licence.addon_on_sale(topics.SCAN_PIECES_ADDON) is False, "the tests' day is before the sale"
    assert "scan_pieces" in await _fields(engine), "free for each house while the add-on is not on sale"
    monkeypatch.setattr(licence, "_clock", lambda: float(FREE_BASICS_FROM_TS))
    assert "scan_pieces" not in await _fields(engine), "on sale, and the bridge's answer does not name the add-on"
    licence.take_input(engine, {"tier": "free", "addons": ["maps"]})
    assert list((await _fields(engine))["scan_pieces"]) == ["scan_m1_0"]


async def test_an_error_in_a_guide_costs_that_field_alone(database, tmp_path, monkeypatch) -> None:
    engine = _engine(database, tmp_path)
    await _seed(engine, FILE)
    _catalog(engine)
    _scan(engine)
    before = dict(quiet_errors.COUNTS)

    def _fails(*_args):
        raise RuntimeError("a made-up fault")

    with monkeypatch.context() as patch:
        patch.setattr(ws_house3d_import, "scan_pieces", _fails)
        fields = await _fields(engine)
    assert sorted(fields) == ["counts", "data", "enabled", "models", "writable"]
    assert quiet_errors.COUNTS["topics:house3d_scan_pieces"] == before.get("topics:house3d_scan_pieces", 0) + 1
    with monkeypatch.context() as patch:
        patch.setattr(house3d_models, "models_for", _fails)
        fields = await _fields(engine)
    assert sorted(fields) == ["counts", "data", "enabled", "scan_pieces", "writable"]
    assert quiet_errors.COUNTS["topics:house3d_models"] == before.get("topics:house3d_models", 0) + 1
    assert sorted(await _fields(engine)) == ROW["streams"]["each role"]


async def test_the_state_is_empty_before_a_prepare_and_after_a_release(database, tmp_path) -> None:
    """The topic's function gives the state that the last prepare made, the same object for each role until the next
    one, and nothing before the first prepare or after the release. The release keeps the store."""
    engine = _engine(database, tmp_path)
    assert topics.state(engine, "house3d", "member") == {}
    await topics.PREPARE["house3d"](engine)
    first = topics.state(engine, "house3d", "member")
    assert list(first) == ["house3d"] and topics.state(engine, "house3d", "administrator") is first
    await topics.PREPARE["house3d"](engine)
    assert topics.state(engine, "house3d", "member") is not first
    topics.RELEASE["house3d"](engine)
    assert topics.state(engine, "house3d", "member") == {} and topics._HOUSE3D_STATE not in engine.data[DOMAIN]
    assert DATA_HOUSE3D in engine.data[DOMAIN]
    assert topics.PREPARE_EVERY_S["house3d"] == 30.0 and "house3d" in topics.PREPARE_AFTER_A_COMMAND


def test_a_file_that_the_store_cannot_read_gives_a_resync_and_the_next_subscribe_a_snapshot(database, tmp_path, monkeypatch) -> None:
    real = stored.Store.async_load

    async def _fails(self):
        if self.key == HOUSE3D_STORE_KEY:
            raise sqlite3.OperationalError("disk I/O error")
        return await real(self)

    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save(dict(FILE))
        engine.data[DOMAIN].pop(DATA_HOUSE3D, None)
        monkeypatch.setattr(stored.Store, "async_load", _fails)
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=1)
        first = (await loop.until(lambda: loop.sent(1)))[0]
        assert (first[0], first[3]["reason"]) == ("RESYNC", "not_ready")
        assert 1 not in loop.process.streams and DATA_HOUSE3D not in engine.data[DOMAIN], "nothing kept"
        monkeypatch.setattr(stored.Store, "async_load", real)
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=1)
        second = (await loop.until(lambda: len(loop.sent(1)) == 2 and loop.sent(1)))[1]
        assert second[0] == "SNAPSHOT" and second[3]["entities"]["house3d"]["counts"]["pieces"] == 1

    _run(tmp_path, database, steps)


def test_the_engine_makes_the_state_after_a_command_that_changed_something_and_not_at_each_poll(database, tmp_path, monkeypatch) -> None:
    """The first stream gets a state. A poll of the solver within the interval and a read command make none. A save
    of the 3D house makes one at once, and its delta holds the fields that changed. After the interval, a poll makes
    one more, and the same content sends no delta."""
    made: list = []
    real = topics.PREPARE["house3d"]

    async def counted(engine):
        made.append(1)
        await real(engine)
    monkeypatch.setitem(topics.PREPARE, "house3d", counted)

    async def steps(loop: Loop) -> None:
        await loop.init()
        process, engine = loop.process, loop.process.engine
        await engine.data[DOMAIN][DATA_SETTINGS].async_set(atlas_3d_enabled=True)
        licence.take_input(engine, PRO)
        engine.bridge.handler = lambda kind, data: messages.Result(ok=True, result=BACKUP_ID)
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=1)
        snapshot = (await loop.until(lambda: loop.sent(1)))[0]
        assert len(made) == 1 and snapshot[3]["entities"]["house3d"]["enabled"] is True

        await process._prepare_open_topics()
        await process._prepare_open_topics()
        assert len(made) == 1
        loop.put(Kind.COMMAND, messages.Command(type="padspan_ha/house3d_models", data={}), stream=7)
        assert (await loop.until(lambda: loop.replies(7)))[0]["ok"] is True
        await asyncio.sleep(0.2)
        assert len(made) == 1 and len(loop.sent(1)) == 1

        edit = messages.Command(type="padspan_ha/house3d_edit", data={"lights": {"light.kitchen": {"z_m": 2.0}}})
        loop.put(Kind.COMMAND, edit, stream=8)
        assert (await loop.until(lambda: loop.replies(8)))[0]["ok"] is True
        delta = (await loop.until(lambda: len(loop.sent(1)) == 2 and loop.sent(1)))[1]
        changed = delta[3]["upserts"]["house3d"]
        assert delta[0] == "DELTA" and sorted(changed) == ["counts", "data"]
        assert changed["data"]["lights"]["light.kitchen"]["z_m"] == 2.0 and changed["counts"]["lights"] == 1
        assert len(made) == 2 and process.polls["done"] == 0

        await process._prepare_open_topics()
        assert len(made) == 2
        process._made_at["house3d"] -= topics.PREPARE_EVERY_S["house3d"] + 1.0
        await process._prepare_open_topics()
        await asyncio.sleep(0.2)
        assert len(made) == 3 and len(loop.sent(1)) == 2

    _run(tmp_path, database, steps)
