# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The larger stores as tables of entities: each store goes in and comes back exactly.

The cases on the rule use made-up stores. The last cases import each store of
the repository's synthetic upgrade fixture, a made-up house, and export it.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from padspan_engine.storage import db, entity_tables, importer
from padspan_engine.storage.entity_tables import ROOT, Collection, CollectionMapper
from padspan_engine.storage.tables_generated import ENGINE_STORES

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests_ha" / "upgrade_fixtures" / "v0.38.231.json"
POINTS = "padspan_ha.calibration"


@pytest.fixture
def conn(tmp_path):
    connection = db.open_database(tmp_path / db.DATABASE_NAME)
    yield connection
    connection.close()


def _round_trip(conn, name: str, data):
    mapper = importer.mappers()[name]
    with conn:
        mapper.write(conn, data)
    return mapper.read(conn)


def _point(point_id: str, room: str, **more) -> dict:
    return {"id": point_id, "room": room, "floor_id": "ground", "x_m": 1.5, "scanner_readings": [{"source": "s1", "mean_rssi": -60.5}], **more}


def test_a_list_of_entities_with_ids_becomes_one_row_for_each_with_its_columns(conn) -> None:
    data = {"points": [_point("p2", "Kitchen"), _point("p1", "Hall", walk_id="w1")], "model": {"n": 2}}
    assert _round_trip(conn, POINTS, data) == data
    rows = conn.execute("SELECT key, ord, room, floor_id FROM calibration_points ORDER BY ord").fetchall()
    assert rows == [("p2", 0, "Kitchen", "ground"), ("p1", 1, "Hall", "ground")]


def test_the_rest_of_a_store_is_one_json_value_and_a_missing_key_stays_missing(conn) -> None:
    data = {"model": {"k": [1, None, {"deep": True}]}, "room_walk": None}
    back = _round_trip(conn, POINTS, data)
    assert back == data and "points" not in back
    assert conn.execute("SELECT COUNT(*) FROM calibration_points").fetchone() == (0,)


def test_an_empty_list_comes_back_as_an_empty_list(conn) -> None:
    assert _round_trip(conn, POINTS, {"points": []}) == {"points": []}


def test_a_list_keeps_its_order_and_an_optional_field_stays_optional(conn) -> None:
    data = {"points": [_point(f"p{n}", "Hall") for n in (5, 3, 9, 1)]}
    data["points"][2]["source"] = "auto"
    back = _round_trip(conn, POINTS, data)
    assert [p["id"] for p in back["points"]] == ["p5", "p3", "p9", "p1"]
    assert "source" in back["points"][2] and "source" not in back["points"][0]


def test_a_list_with_a_repeated_id_or_an_item_with_no_id_is_keyed_by_place_and_loses_nothing(conn) -> None:
    for points in ([_point("same", "Hall"), _point("same", "Kitchen")], [_point("p1", "Hall"), {"room": "no id"}], [_point("p1", "Hall"), "text"]):
        assert _round_trip(conn, POINTS, {"points": points}) == {"points": points}
        keys = [row[0] for row in conn.execute("SELECT key FROM calibration_points ORDER BY ord")]
        assert keys == ["000000000", "000000001"]


def test_a_value_that_is_no_collection_stays_in_the_rest(conn) -> None:
    for value in ("text", 5, None, True):
        data = {"points": value, "model": {}}
        assert _round_trip(conn, POINTS, data) == data
        assert conn.execute("SELECT COUNT(*) FROM calibration_points").fetchone() == (0,)


def test_an_object_by_key_becomes_one_row_for_each_key(conn) -> None:
    data = {"devices": {"ps_a": {"label": "Keys", "device_type": "tag", "identities": []}, "ps_b": {"label": "Phone", "device_type": "phone"}},
            "version": 3}
    assert _round_trip(conn, "padspan_ha.devices", data) == data
    assert conn.execute("SELECT key, label, device_type FROM devices ORDER BY ord").fetchall() == [("ps_a", "Keys", "tag"), ("ps_b", "Phone", "phone")]


def test_a_store_whose_data_is_the_collection_itself_goes_in_and_comes_back(conn) -> None:
    history = [{"device": "02:00:00:5A:5A:01", "from": None, "to": "Hall", "ts": 10.5}, {"device": "02:00:00:5A:5A:01", "from": "Hall", "to": "Kitchen", "ts": 20.0}]
    assert _round_trip(conn, "padspan_ha.movement_history", history) == history
    assert conn.execute('SELECT ts, "to" FROM movement_history ORDER BY ord').fetchall() == [(10.5, "Hall"), (20.0, "Kitchen")]
    labels = {"02:00:00:5A:5A:01": {"label": "Keys", "tagged_at": "2026-01-01"}, "02:00:00:5A:5A:02": {"label": "Bag"}}
    assert _round_trip(conn, "padspan_ha.objects", labels) == labels
    assert _round_trip(conn, "padspan_ha.objects", {}) == {}
    assert _round_trip(conn, "padspan_ha.movement_history", []) == []


def test_a_root_collection_that_is_no_collection_comes_back_as_it_was(conn) -> None:
    assert _round_trip(conn, "padspan_ha.objects", None) is None
    assert _round_trip(conn, "padspan_ha.objects", "text") == "text"
    assert _round_trip(conn, "padspan_ha.objects", 5) == 5
    assert conn.execute("SELECT COUNT(*) FROM objects").fetchone() == (0,)


def test_an_entity_that_is_no_object_has_no_column_value_and_comes_back(conn) -> None:
    data = {"room_adjacency": {"Hall": ["Kitchen", "Office"], "Kitchen": ["Hall"]}, "room_meta": {"Hall": {"floor_id": "ground", "color": "#fff"}}}
    assert _round_trip(conn, "padspan_ha.model", data) == data


def test_a_column_takes_a_number_or_a_text_and_a_truth_value_as_0_or_1(conn) -> None:
    data = {"k1": {"kind": "ble", "identified": True, "_last_seen_ts": 12.5, "name": {"nested": 1}}}
    assert _round_trip(conn, "padspan_ha.object_history", data) == data
    assert conn.execute('SELECT kind, identified, "_last_seen_ts", name FROM object_history').fetchall() == [("ble", 1, 12.5, None)]


def test_a_second_write_replaces_the_first(conn) -> None:
    _round_trip(conn, POINTS, {"points": [_point("p1", "Hall"), _point("p2", "Hall")]})
    assert _round_trip(conn, POINTS, {"points": [_point("p3", "Office")]}) == {"points": [_point("p3", "Office")]}
    assert conn.execute("SELECT key FROM calibration_points").fetchall() == [("p3",)]


def test_one_entity_changes_in_its_row_and_the_store_comes_back_with_that_change(conn) -> None:
    mapper = importer.mappers()[POINTS]
    _round_trip(conn, POINTS, {"points": [_point("p1", "Hall"), _point("p2", "Kitchen")], "model": {"n": 2}})
    changed = _point("p2", "Office")
    with conn:
        conn.execute("UPDATE calibration_points SET doc = ?, room = ? WHERE key = 'p2'", (json.dumps(changed), "Office"))
    assert mapper.read(conn) == {"points": [_point("p1", "Hall"), changed], "model": {"n": 2}}


def test_a_store_that_was_never_written_reads_as_none(conn) -> None:
    assert importer.mappers()[POINTS].read(conn) is None


def test_each_table_form_store_of_the_design_table_has_a_spec_and_no_table_is_used_twice() -> None:
    assert set(entity_tables.SPECS) == {name for name, form in ENGINE_STORES.items() if form == "tables"}
    tables = [spec.table for specs in entity_tables.SPECS.values() for spec in specs]
    assert len(tables) == len(set(tables))
    for specs in entity_tables.SPECS.values():
        fields = [spec.field for spec in specs]
        assert len(fields) == len(set(fields))
        assert ROOT not in fields or len(specs) == 1
        for spec in specs:
            assert not set(spec.indexes) & {"key", "ord", "doc"}, spec


def test_a_spec_can_be_made_for_a_test_table(conn) -> None:
    conn.execute("CREATE TABLE things (key TEXT PRIMARY KEY, ord INTEGER NOT NULL, doc TEXT NOT NULL) WITHOUT ROWID")
    mapper = CollectionMapper("padspan_ha.things", (Collection("things", "things", "id"),))
    data = {"things": [{"id": "a"}, {"id": "b"}], "extra": 1}
    with conn:
        mapper.write(conn, data)
    assert mapper.read(conn) == data


FIXTURE_STORES = sorted(json.loads(FIXTURE.read_text(encoding="utf-8"))["storage"])


@pytest.mark.parametrize("name", [n for n in FIXTURE_STORES if n in ENGINE_STORES])
def test_each_engine_store_of_the_synthetic_house_imports_and_exports_equal(conn, tmp_path, name) -> None:
    store = json.loads(FIXTURE.read_text(encoding="utf-8"))["storage"][name]
    folder = tmp_path / ".storage"
    folder.mkdir()
    (folder / name).write_text(json.dumps(store), encoding="utf-8")
    outcome = importer.import_store(conn, folder / name, importer.mappers()[name])
    assert outcome.action == importer.IMPORTED, outcome
    assert importer.export_store(conn, name) == store["data"]


def test_the_settings_of_the_synthetic_house_export_as_their_engine_part(conn, tmp_path) -> None:
    store = json.loads(FIXTURE.read_text(encoding="utf-8"))["storage"][importer.SETTINGS_STORE]
    folder = tmp_path / ".storage"
    folder.mkdir()
    (folder / importer.SETTINGS_STORE).write_text(json.dumps(store), encoding="utf-8")
    assert importer.import_store(conn, folder / importer.SETTINGS_STORE, importer.mappers()[importer.SETTINGS_STORE]).action == importer.IMPORTED
    assert importer.export_store(conn, importer.SETTINGS_STORE) == importer.engine_part_of_settings(store["data"])


def test_the_whole_synthetic_house_imports_twice_with_no_change(conn, tmp_path) -> None:
    storage = json.loads(FIXTURE.read_text(encoding="utf-8"))["storage"]
    folder = tmp_path / ".storage"
    folder.mkdir()
    for name, store in storage.items():
        (folder / name).write_text(json.dumps(store), encoding="utf-8")
    first = {o.name: o.action for o in importer.import_all(conn, folder)}
    present = [n for n in storage if n in importer.mappers()]
    assert all(first[n] == importer.IMPORTED for n in present)
    assert all(action in (importer.IMPORTED, importer.MISSING) for action in first.values())
    dump = "\n".join(conn.iterdump())
    second = {o.name: o.action for o in importer.import_all(conn, folder)}
    assert all(second[n] == importer.UNCHANGED for n in present)
    assert "\n".join(conn.iterdump()) == dump
