# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the engine does with its stored data at a start: the copy of the originals, the import, and the report.

Each case uses a made-up config folder with every engine store, a Traceback
segment and a capture session.
"""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

from padspan_engine.storage import db, importer, startup
from padspan_engine.storage.tables_generated import ENGINE_STORES

SEGMENT = "padspan_ha.traceback_segments/20260101.jsonl"
CAPTURE = "padspan_ha.capture_sessions/session-a.jsonl"


def _hashes(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


def _start(config: Path, data_dir: Path) -> tuple[startup.Report, str]:
    conn = startup.open_database(data_dir)
    try:
        report = startup.take_legacy_data(conn, config, data_dir)
        return report, "\n".join(conn.iterdump())
    finally:
        conn.close()


def test_the_first_start_imports_each_engine_store_the_settings_and_both_folders(synthetic_config, tmp_path) -> None:
    report, _dump = _start(synthetic_config, tmp_path / "data")
    told = report.as_dict()
    assert sorted(told["imported"]) == sorted([*ENGINE_STORES, importer.SETTINGS_STORE, SEGMENT, CAPTURE])
    assert told["failed"] == [] and told["changed"] == [] and told["unchanged"] == 0 and told["missing"] == 0
    assert told["healthy"] is True and told["journal_mode"] in ("wal", "delete") and len(told["database_id"]) == 32


def test_no_licence_key_of_the_legacy_settings_reaches_the_database(synthetic_config, tmp_path) -> None:
    """The licence belongs to the bridge. The legacy settings file holds the licence key as `forensics_license_key`,
    and the made-up config folder holds a made-up key there."""
    path = synthetic_config / ".storage" / importer.SETTINGS_STORE
    document = json.loads(path.read_text(encoding="utf-8"))
    key = document["data"]["forensics_license_key"]
    assert len(key) > 10, "the fixture holds no licence key, so this case would prove nothing"
    document["data"].update({"license_refused_keys": ["0" * 64], "report_locked_key": "1" * 64, "a_new_licence_fact": key})
    path.write_text(json.dumps(document), encoding="utf-8")
    _report, dump = _start(synthetic_config, tmp_path / "data")
    assert key not in dump and "0" * 64 not in dump and "1" * 64 not in dump
    conn = startup.open_database(tmp_path / "data")
    try:
        stored = importer.export_store(conn, importer.SETTINGS_STORE)
    finally:
        conn.close()
    assert len(stored) > 100 and "kalman_q" in stored
    assert [name for name in stored if "licen" in name or name == "report_locked_key"] == []
    assert importer.belongs_to_the_bridge("forensics_license_key") and not importer.belongs_to_the_bridge("kalman_q")


def test_the_originals_are_copied_once_and_no_original_changes(synthetic_config, tmp_path) -> None:
    storage = synthetic_config / ".storage"
    before = _hashes(storage)
    report, _dump = _start(synthetic_config, tmp_path / "data")
    stores = sorted(p.name for p in storage.glob("padspan_ha.*") if p.is_file())
    assert report.originals_copied == len(stores)
    for name in stores:
        assert gzip.decompress((tmp_path / "data" / "pre-import" / f"{name}.gz").read_bytes()) == (storage / name).read_bytes()
    again, _dump = _start(synthetic_config, tmp_path / "data")
    assert again.originals_copied == 0
    assert _hashes(storage) == before


def test_a_second_start_imports_nothing_and_leaves_the_database_as_it_was(synthetic_config, tmp_path) -> None:
    first, dump = _start(synthetic_config, tmp_path / "data")
    second, dump_again = _start(synthetic_config, tmp_path / "data")
    told = second.as_dict()
    assert told["imported"] == [] and told["unchanged"] == len(first.as_dict()["imported"])
    assert told["database_id"] == first.database_id
    assert dump_again == dump


def test_a_file_that_changed_after_its_import_is_named_and_ignored(synthetic_config, tmp_path) -> None:
    _first, dump = _start(synthetic_config, tmp_path / "data")
    path = synthetic_config / ".storage" / "padspan_ha.guests"
    store = json.loads(path.read_text(encoding="utf-8"))
    store["data"]["changed_by_hand"] = True
    path.write_text(json.dumps(store), encoding="utf-8")
    second, dump_again = _start(synthetic_config, tmp_path / "data")
    assert second.as_dict()["changed"] == ["padspan_ha.guests"] and dump_again == dump


def test_a_file_that_is_no_store_is_named_with_its_reason_and_the_others_import(synthetic_config, tmp_path) -> None:
    (synthetic_config / ".storage" / "padspan_ha.guests").write_text("{not json", encoding="utf-8")
    told = _start(synthetic_config, tmp_path / "data")[0].as_dict()
    assert told["failed"] == [{"name": "padspan_ha.guests", "reason": "the file is no JSON"}]
    assert "padspan_ha.calibration" in told["imported"] and "padspan_ha.guests" not in told["imported"]


def test_a_lost_database_takes_the_files_again_with_the_same_data(synthetic_config, tmp_path) -> None:
    data_dir = tmp_path / "data"
    first, _dump = _start(synthetic_config, data_dir)
    conn = startup.open_database(data_dir)
    exported = {name: importer.export_store(conn, name) for name in ENGINE_STORES}
    conn.close()
    for path in data_dir.glob(f"{db.DATABASE_NAME}*"):
        path.unlink()
    second, _dump = _start(synthetic_config, data_dir)
    assert sorted(second.as_dict()["imported"]) == sorted(first.as_dict()["imported"])
    assert second.database_id != first.database_id and second.originals_copied == 0
    conn = startup.open_database(data_dir)
    assert {name: importer.export_store(conn, name) for name in ENGINE_STORES} == exported
    conn.close()


def test_a_config_folder_with_no_storage_gives_a_report_with_no_outcome(tmp_path) -> None:
    report, _dump = _start(tmp_path / "empty", tmp_path / "data")
    assert report.outcomes == () and report.healthy and report.as_dict()["imported"] == []
    assert not (tmp_path / "data" / "pre-import").exists()


def test_a_note_of_an_import_reaches_the_report(synthetic_config, tmp_path) -> None:
    segment = synthetic_config / ".storage" / SEGMENT
    segment.write_text(segment.read_text(encoding="utf-8") + "{not json\n", encoding="utf-8")
    told = _start(synthetic_config, tmp_path / "data")[0].as_dict()
    assert told["notes"] == [{"name": SEGMENT, "note": "1 lines that are no frame"}]
