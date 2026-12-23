# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The legacy folders of files: the Traceback segments become rows, and the capture sessions are copied.

Every frame and every file here is made up.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from padspan_engine.storage import db, folders, importer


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


def _frame(ts: float, key: str = "02:00:00:5A:5A:01", room: str = "Hall") -> dict:
    return {"ts": ts, "o": [{"k": key, "r": room, "x_m": 1.5, "y_m": 2.0, "f": "ground"}]}


def _segment(storage: Path, day: str, frames: list, extra: str = "") -> Path:
    folder = storage / folders.TRACEBACK_FOLDER
    folder.mkdir(exist_ok=True)
    path = folder / f"{day}.jsonl"
    path.write_text("".join(json.dumps(f, separators=(",", ":")) + "\n" for f in frames) + extra, encoding="utf-8")
    return path


def test_each_frame_of_a_segment_becomes_a_row_and_the_segment_comes_back_in_order(conn, storage) -> None:
    frames = [_frame(100.0), _frame(130.0, room="Kitchen"), _frame(160.5)]
    _segment(storage, "20260101", frames)
    assert folders.import_traceback_segments(conn, storage) == [importer.Outcome("padspan_ha.traceback_segments/20260101.jsonl", importer.IMPORTED)]
    assert folders.export_traceback_segment(conn, "20260101") == frames
    assert conn.execute("SELECT ts FROM traceback_frames ORDER BY ord").fetchall() == [(100.0,), (130.0,), (160.5,)]


def test_a_second_run_takes_no_segment_again_and_a_changed_file_is_reported(conn, storage) -> None:
    path = _segment(storage, "20260101", [_frame(100.0)])
    folders.import_traceback_segments(conn, storage)
    assert [o.action for o in folders.import_traceback_segments(conn, storage)] == [importer.UNCHANGED]
    path.write_text(path.read_text(encoding="utf-8") + json.dumps(_frame(200.0)) + "\n", encoding="utf-8")
    assert [o.action for o in folders.import_traceback_segments(conn, storage)] == [importer.CHANGED]
    assert len(folders.export_traceback_segment(conn, "20260101")) == 1


def test_a_line_that_is_no_frame_is_left_out_and_counted(conn, storage) -> None:
    _segment(storage, "20260102", [_frame(100.0)], extra='{not json\n[1, 2]\n{"o": []}\n\n')
    (outcome,) = folders.import_traceback_segments(conn, storage)
    assert outcome.action == importer.IMPORTED and outcome.reason == "3 lines that are no frame"
    assert folders.export_traceback_segment(conn, "20260102") == [_frame(100.0)]


def test_two_segments_import_in_the_order_of_their_names_and_a_folder_that_is_missing_gives_nothing(conn, storage) -> None:
    assert folders.import_traceback_segments(conn, storage) == []
    _segment(storage, "20260102", [_frame(200.0)])
    _segment(storage, "20260101", [_frame(100.0)])
    names = [o.name for o in folders.import_traceback_segments(conn, storage)]
    assert names == ["padspan_ha.traceback_segments/20260101.jsonl", "padspan_ha.traceback_segments/20260102.jsonl"]


def test_a_file_that_is_no_text_fails_and_records_nothing(conn, storage) -> None:
    folder = storage / folders.TRACEBACK_FOLDER
    folder.mkdir()
    (folder / "20260103.jsonl").write_bytes(b"\xff\xfe\x00\x01")
    (outcome,) = folders.import_traceback_segments(conn, storage)
    assert outcome.action == importer.FAILED
    assert conn.execute("SELECT COUNT(*) FROM imports").fetchone() == (0,)


def test_the_retention_removes_each_frame_older_than_seven_days(conn, storage) -> None:
    now = 1_000_000.0
    old, kept = now - folders.TRACEBACK_KEEP_S - 1, now - folders.TRACEBACK_KEEP_S + 1
    _segment(storage, "20260101", [_frame(old), _frame(kept), _frame(now)])
    folders.import_traceback_segments(conn, storage)
    assert folders.prune_traceback(conn, now) == 1
    assert [f["ts"] for f in folders.export_traceback_segment(conn, "20260101")] == [kept, now]
    assert folders.prune_traceback(conn, now) == 0


def test_each_capture_session_is_copied_once_and_the_original_stays(conn, storage, tmp_path) -> None:
    folder = storage / folders.CAPTURE_FOLDER
    folder.mkdir()
    (folder / "session-a.jsonl").write_bytes(b'{"t":1}\n')
    data_dir = tmp_path / "data"
    assert [o.action for o in folders.copy_capture_sessions(conn, storage, data_dir)] == [importer.IMPORTED]
    copy = data_dir / folders.CAPTURE_TARGET / "session-a.jsonl"
    assert copy.read_bytes() == b'{"t":1}\n' and (folder / "session-a.jsonl").exists()
    copy.write_bytes(b"a newer file of the engine")
    assert [o.action for o in folders.copy_capture_sessions(conn, storage, data_dir)] == [importer.UNCHANGED]
    (folder / "session-a.jsonl").write_bytes(b"an older file from a restored backup")
    assert [o.action for o in folders.copy_capture_sessions(conn, storage, data_dir)] == [importer.CHANGED]
    assert copy.read_bytes() == b"a newer file of the engine"


def test_no_capture_folder_gives_nothing(conn, storage, tmp_path) -> None:
    assert folders.copy_capture_sessions(conn, storage, tmp_path / "data") == []
