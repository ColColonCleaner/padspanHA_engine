# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's database and the importer of the legacy store files.

Every store file here is made up. A file's bytes, its hash and the table
`imports` decide what an import does.
"""
from __future__ import annotations

import gzip
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

from padspan_engine.storage import db, entity_tables, importer
from padspan_engine.storage.tables_generated import BRIDGE_SETTINGS, CHOICE_SETTINGS, ENGINE_STORES

ROOT = Path(__file__).resolve().parents[2]
LINKS = "padspan_ha.label_links"


def _store(name: str, data, version: int = 1) -> bytes:
    return json.dumps({"version": version, "minor_version": 1, "key": name, "data": data}).encode("utf-8")


@pytest.fixture
def conn(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    connection.close()


@pytest.fixture
def storage(tmp_path) -> Path:
    folder = tmp_path / ".storage"
    folder.mkdir()
    return folder


def test_a_new_database_has_the_base_tables_the_schema_version_and_an_identifier(conn) -> None:
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"meta", "imports", "json_rows", "settings_choices", "settings_state"} <= tables
    assert db.meta(conn, "schema_version") == str(db.SCHEMA_VERSION)
    assert len(db.meta(conn, "database_id")) == 32
    assert db.quick_check(conn)


def test_the_database_runs_in_wal_mode_on_a_local_folder(conn) -> None:
    assert db.journal_mode(conn) == "wal"


def test_a_second_open_keeps_the_identifier_and_the_data(tmp_path) -> None:
    path = tmp_path / db.DATABASE_NAME
    first = db.open_database(path)
    identifier = db.meta(first, "database_id")
    with first:
        first.execute("INSERT INTO json_rows (name, data, updated_at) VALUES ('x', '1', 0)")
    first.close()
    second = db.open_database(path)
    assert db.meta(second, "database_id") == identifier
    assert second.execute("SELECT data FROM json_rows WHERE name = 'x'").fetchone() == ("1",)
    second.close()


def test_a_file_that_is_no_database_fails_the_quick_check(tmp_path) -> None:
    path = tmp_path / "broken.db"
    path.write_bytes(b"this is no sqlite file, and it is longer than one page header" * 40)
    connection = sqlite3.connect(path)
    assert not db.quick_check(connection)
    connection.close()


def test_a_store_with_no_row_is_imported_and_its_data_comes_back_equal(conn, storage) -> None:
    data = {"links": {"aa": {"to": "bb", "at": 1.5}}, "hints_off": ["cc"], "nested": [1, [2, {"k": None}]]}
    (storage / LINKS).write_bytes(_store(LINKS, data))
    outcome = importer.import_store(conn, storage / LINKS, importer.mappers()[LINKS])
    assert outcome == importer.Outcome(LINKS, importer.IMPORTED)
    assert importer.export_store(conn, LINKS) == data


def test_the_imports_table_records_the_files_hash_size_and_version(conn, storage) -> None:
    raw = _store(LINKS, {"a": 1})
    (storage / LINKS).write_bytes(raw)
    importer.import_store(conn, storage / LINKS, importer.mappers()[LINKS])
    row = conn.execute("SELECT sha256, size, store_version, result FROM imports WHERE name = ?", (LINKS,)).fetchone()
    import hashlib

    assert row == (hashlib.sha256(raw).hexdigest(), len(raw), "1.1", importer.IMPORTED)


def test_a_restart_with_the_same_file_does_nothing_and_never_puts_the_file_over_the_database(conn, storage) -> None:
    (storage / LINKS).write_bytes(_store(LINKS, {"a": 1}))
    mapper = importer.mappers()[LINKS]
    importer.import_store(conn, storage / LINKS, mapper)
    with conn:
        mapper.write(conn, {"a": 2})
    for _ in range(10):
        assert importer.import_store(conn, storage / LINKS, mapper).action == importer.UNCHANGED
    assert importer.export_store(conn, LINKS) == {"a": 2}


def test_a_file_with_another_hash_is_reported_and_leaves_the_database_as_it_was(conn, storage) -> None:
    mapper = importer.mappers()[LINKS]
    (storage / LINKS).write_bytes(_store(LINKS, {"a": 1}))
    importer.import_store(conn, storage / LINKS, mapper)
    (storage / LINKS).write_bytes(_store(LINKS, {"a": "older data from a restored backup"}))
    assert importer.import_store(conn, storage / LINKS, mapper).action == importer.CHANGED
    assert importer.export_store(conn, LINKS) == {"a": 1}


def test_a_lost_database_imports_the_files_again(tmp_path, storage) -> None:
    (storage / LINKS).write_bytes(_store(LINKS, {"a": 1}))
    first = db.open_database(tmp_path / "one.db")
    importer.import_store(first, storage / LINKS, importer.mappers()[LINKS])
    first.close()
    second = db.open_database(tmp_path / "two.db")
    assert importer.import_store(second, storage / LINKS, importer.mappers()[LINKS]).action == importer.IMPORTED
    assert importer.export_store(second, LINKS) == {"a": 1}
    second.close()


def test_a_missing_file_is_named_as_missing_and_records_nothing(conn, storage) -> None:
    assert importer.import_store(conn, storage / LINKS, importer.mappers()[LINKS]).action == importer.MISSING
    assert conn.execute("SELECT COUNT(*) FROM imports").fetchone() == (0,)


@pytest.mark.parametrize(("raw", "reason"), [
    (b"{not json", "the file is no JSON"),
    (b"\xff\xfe\x00", "the file is no JSON"),
    (json.dumps([1, 2]).encode(), "the file is no store"),
    (json.dumps({"version": 1, "key": LINKS}).encode(), "the file is no store"),
    (_store("padspan_ha.other", {}), "the file's key differs from its name"),
    (_store(LINKS, {}, version=2), "the store's version is 2"),
])
def test_a_file_that_the_importer_cannot_take_fails_with_a_reason_and_records_nothing(conn, storage, raw, reason) -> None:
    (storage / LINKS).write_bytes(raw)
    outcome = importer.import_store(conn, storage / LINKS, importer.mappers()[LINKS])
    assert outcome.action == importer.FAILED and reason in outcome.reason
    assert conn.execute("SELECT COUNT(*) FROM imports").fetchone() == (0,)
    assert importer.export_store(conn, LINKS) is None


def test_a_reason_holds_no_value_from_the_file(conn, storage) -> None:
    (storage / LINKS).write_bytes(json.dumps({"version": 1, "key": LINKS, "secret_name": "made-up value"}).encode())
    outcome = importer.import_store(conn, storage / LINKS, importer.mappers()[LINKS])
    assert "made-up value" not in outcome.reason and "secret_name" not in outcome.reason


def test_a_failed_file_imports_after_it_is_repaired(conn, storage) -> None:
    mapper = importer.mappers()[LINKS]
    (storage / LINKS).write_bytes(b"{not json")
    assert importer.import_store(conn, storage / LINKS, mapper).action == importer.FAILED
    (storage / LINKS).write_bytes(_store(LINKS, {"a": 1}))
    assert importer.import_store(conn, storage / LINKS, mapper).action == importer.IMPORTED


def test_the_settings_go_into_choices_and_state_and_the_bridges_keys_stay_out(conn, storage) -> None:
    choice, bridge = sorted(CHOICE_SETTINGS)[0], sorted(BRIDGE_SETTINGS)[0]
    data = {choice: 5, bridge: "the bridge's value", "a_key_that_no_table_knows": {"x": [1, 2]}}
    (storage / importer.SETTINGS_STORE).write_bytes(_store(importer.SETTINGS_STORE, data))
    outcome = importer.import_store(conn, storage / importer.SETTINGS_STORE, importer.mappers()[importer.SETTINGS_STORE])
    assert outcome.action == importer.IMPORTED
    assert conn.execute("SELECT key FROM settings_choices").fetchall() == [(choice,)]
    assert conn.execute("SELECT key FROM settings_state").fetchall() == [("a_key_that_no_table_knows",)]
    exported = importer.export_store(conn, importer.SETTINGS_STORE)
    assert exported == importer.engine_part_of_settings(data)
    assert bridge not in exported


def test_settings_data_that_is_no_object_fails_and_writes_nothing(conn, storage) -> None:
    (storage / importer.SETTINGS_STORE).write_bytes(_store(importer.SETTINGS_STORE, [1, 2]))
    outcome = importer.import_store(conn, storage / importer.SETTINGS_STORE, importer.mappers()[importer.SETTINGS_STORE])
    assert outcome.action == importer.FAILED
    assert conn.execute("SELECT COUNT(*) FROM imports").fetchone() == (0,)


def test_import_all_takes_each_store_that_has_a_mapper_and_a_second_run_changes_nothing(conn, storage) -> None:
    names = sorted(importer.mappers())
    for name in names:
        data = {"k": name} if name != importer.SETTINGS_STORE else {"a_key_that_no_table_knows": name}
        (storage / name).write_bytes(_store(name, data))
    assert [o.action for o in importer.import_all(conn, storage)] == [importer.IMPORTED] * len(names)
    before = conn.execute("SELECT name, sha256, imported_at FROM imports ORDER BY name").fetchall()
    assert [o.action for o in importer.import_all(conn, storage)] == [importer.UNCHANGED] * len(names)
    assert conn.execute("SELECT name, sha256, imported_at FROM imports ORDER BY name").fetchall() == before


def test_each_engine_store_of_the_design_table_has_a_mapper_of_its_form(conn) -> None:
    have = importer.mappers()
    for name, form in ENGINE_STORES.items():
        kind = importer.JsonRowMapper if form == "json_row" else entity_tables.CollectionMapper
        assert isinstance(have[name], kind), name
    assert importer.without_mapper() == []
    assert set(have) == set(ENGINE_STORES) | {importer.SETTINGS_STORE}


def test_the_originals_are_copied_once_compressed_and_stay_in_place(tmp_path, storage) -> None:
    raw = _store(LINKS, {"a": 1})
    (storage / LINKS).write_bytes(raw)
    (storage / "core.config").write_bytes(b"{}")
    data_dir = tmp_path / "data"
    assert importer.copy_originals(storage, data_dir) == [LINKS]
    copy = data_dir / importer.PRE_IMPORT_FOLDER / f"{LINKS}.gz"
    assert gzip.decompress(copy.read_bytes()) == raw
    assert (storage / LINKS).read_bytes() == raw
    (storage / LINKS).write_bytes(_store(LINKS, {"a": 2}))
    assert importer.copy_originals(storage, data_dir) == []
    assert gzip.decompress(copy.read_bytes()) == raw
    assert not (data_dir / importer.PRE_IMPORT_FOLDER / "core.config.gz").exists()


def test_the_tool_writes_the_engines_part_of_made_up_tables_and_its_check_finds_a_stale_module(tmp_path, monkeypatch) -> None:
    spec = importlib.util.spec_from_file_location("engine_tables", ROOT / "tools" / "conversion" / "engine_tables.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    stores = [("lamps", "engine", "store"), ("hints", "engine", "helper"), ("notes", "bridge", "store"), ("old", "engine", "file")]
    settings = [("glow", "engine", "choice"), ("count", "engine", "state"), ("port", "bridge", "choice")]
    (tmp_path / "stores.json").write_text(json.dumps(
        {"stores": [{"name": n, "owner": o, "kind": k, "form": "json_row"} for n, o, k in stores]}), encoding="utf-8")
    (tmp_path / "settings.json").write_text(json.dumps(
        {"settings": [{"key": n, "owner": o, "kind": k} for n, o, k in settings]}), encoding="utf-8")
    module = tmp_path / "tables_generated.py"
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    monkeypatch.setattr(tool, "TABLES", tmp_path)
    monkeypatch.setattr(tool, "TARGET", module)
    assert tool.main(["--check"]) == 1
    assert tool.main([]) == 0
    made: dict = {}
    exec(module.read_text(encoding="utf-8"), made)
    assert made["ENGINE_STORES"] == {"hints": "json_row", "lamps": "json_row"}
    assert (made["BRIDGE_SETTINGS"], made["CHOICE_SETTINGS"]) == ({"port"}, {"glow"})
    assert tool.main(["--check"]) == tool.main(["--check", str(module)]) == 0
    stale = tmp_path / "stale.py"
    stale.write_text(module.read_text(encoding="utf-8").replace("glow", "dim"), encoding="utf-8")
    assert tool.main(["--check", str(stale)]) == 1
