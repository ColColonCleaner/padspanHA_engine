# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The capture recorder on the engine's database and in the engine's data folder (capture_store.py).

The manifest of the sessions is the store `padspan_ha.capture` in the database. Each session's lines are a file in
`<data folder>/SESSION_DIR`. These cases use the real database: what one store saved, a second store loads, and the
second store reads the session's lines from the data folder.
"""
from __future__ import annotations

import json
import time

import pytest

from padspan_engine.capture_store import SESSION_DIR, CaptureStore
from padspan_engine.const import CAPTURE_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.storage import db, folders, stored

PHONE = "02:00:00:5A:5A:41"
T0 = time.time()


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    stored.Store.waiting.clear()
    connection.close()


def _header() -> dict:
    return {"t": "hdr", "sv": 1, "ver": "test", "dm": "sample", "poll_s": 5.0, "vw": 2, "vt": 2}


def _phone(room: str) -> dict:
    return {"key": f"ble:{PHONE}", "kind": "ble", "address": PHONE, "room": room, "identified": True,
            "user_label": "Example Phone", "room_confidence": 0.9}


async def _record_one_session(cap: CaptureStore) -> str:
    """One session of two frames, stopped by hand. The stop saves the manifest and writes the file."""
    sid = cap.start_session(_header(), minutes=5, sources=["example_receiver"],
                            source_to_area={"example_receiver": "Office"}, source_to_floor={"example_receiver": "main"},
                            now=T0)
    for i, room in enumerate(("Office", "Kitchen"), start=1):
        cap.record_frame({f"ble:{PHONE}": _phone(room)}, {PHONE: {"example_receiver": -60.0 - i}}, {},
                         {"example_receiver": "Office"}, {"example_receiver": "main"},
                         poll_s=5.0, vote_window=2, vote_threshold=2, pinned={}, coord=None, now=T0 + 5 * i)
    await cap.async_stop("manual", now=T0 + 15)
    return sid


async def test_a_store_with_nothing_to_load_starts_empty_and_writes_nothing(engine) -> None:
    cap = CaptureStore(engine)
    await cap.async_load()
    assert cap.data == {"sessions": []} and cap.list_sessions() == []
    assert await stored.Store(engine.database, CAPTURE_STORE_KEY).async_load() is None
    assert not (engine.data_dir / SESSION_DIR).exists()


async def test_a_session_is_in_the_database_and_its_file_in_the_data_folder_and_a_second_store_reads_both(engine) -> None:
    sid = await _record_one_session(CaptureStore(engine))
    path = engine.data_dir / SESSION_DIR / f"{sid}.jsonl"
    assert path.is_file()
    kinds = [json.loads(line)["t"] for line in path.read_text(encoding="utf-8").splitlines() if line]
    assert kinds[0] == "hdr" and kinds.count("f") == 2 and kinds[-1] == "end"

    again = CaptureStore(engine)
    await again.async_load()
    (row,) = again.list_sessions()
    assert row["id"] == sid and row["frames"] == 2 and row["open"] is False and row["stop_reason"] == "manual"
    assert row["names"] == {f"ble:{PHONE}": "Example Phone"}
    assert row["bytes"] == path.stat().st_size
    page = await again.async_read_lines(sid)
    assert page is not None and page["eof"] is True
    assert [json.loads(line)["t"] for line in page["lines"]] == kinds


async def test_a_session_that_a_restart_left_open_is_closed_in_the_database(engine) -> None:
    # A row that is still open at a load is a session that a restart stopped. The load closes it and saves the change.
    await stored.Store(engine.database, CAPTURE_STORE_KEY).async_save(
        {"sessions": [{"id": "20260101-000000", "t0": T0, "open": True}]})
    again = CaptureStore(engine)
    await again.async_load()
    saved = await stored.Store(engine.database, CAPTURE_STORE_KEY).async_load()
    assert saved["sessions"][0]["open"] is False and saved["sessions"][0]["stop_reason"] == "interrupted"


async def test_clearing_empties_the_manifest_in_the_database_and_removes_the_files(engine) -> None:
    cap = CaptureStore(engine)
    await cap.async_load()
    sid = await _record_one_session(cap)
    assert await cap.async_clear() == 1
    assert not (engine.data_dir / SESSION_DIR / f"{sid}.jsonl").exists()
    assert await stored.Store(engine.database, CAPTURE_STORE_KEY).async_load() == {"sessions": []}


async def test_a_session_that_the_importer_copied_is_read_by_the_store(engine, tmp_path) -> None:
    """The importer and the store take the folder's name from one place (storage/folders.py)."""
    assert SESSION_DIR == folders.CAPTURE_TARGET
    storage_dir = tmp_path / "config" / ".storage"
    legacy = storage_dir / folders.CAPTURE_FOLDER
    legacy.mkdir(parents=True)
    sid = "20260101-120000"
    lines = [json.dumps({"t": "hdr", "sv": 1, "sid": sid, "src": ["example_receiver"]}),
             json.dumps({"t": "f", "ts": T0, "dt": 0.0, "o": [{"k": f"ble:{PHONE}", "a": PHONE, "t": "ble", "v": {"0": -60.0}}]})]
    (legacy / f"{sid}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    folders.copy_capture_sessions(engine.database, storage_dir, engine.data_dir)
    await stored.Store(engine.database, CAPTURE_STORE_KEY).async_save({"sessions": [{"id": sid, "t0": T0, "bytes": 1}]})

    cap = CaptureStore(engine)
    await cap.async_load()
    page = await cap.async_read_lines(sid)
    assert page is not None and [json.loads(line)["t"] for line in page["lines"]] == ["hdr", "f"]
