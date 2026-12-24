# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The check of the database at a start, and the recovery from a snapshot (storage/startup.py)."""
from __future__ import annotations

import gzip
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from padspan_engine.const import CAPTURE_STORE_KEY
from padspan_engine.storage import db, snapshots, startup, stored

NOW = datetime(2026, 3, 4, 12, 0, 0, tzinfo=timezone.utc).timestamp()
GARBAGE = b"this is no database file, and it is longer than a page header" * 40


async def _saved(data_dir: Path, document: dict) -> None:
    """A database in the data folder with one saved document, closed again."""
    conn = db.open_database(data_dir / db.DATABASE_NAME)
    try:
        await stored.Store(conn, CAPTURE_STORE_KEY).async_save(document)
    finally:
        stored.Store.waiting.clear()
        conn.close()


async def _document(conn: sqlite3.Connection) -> object:
    return await stored.Store(conn, CAPTURE_STORE_KEY).async_load()


async def test_a_database_that_passes_the_check_opens_as_it_is(tmp_path) -> None:
    data_dir = tmp_path / "data"
    await _saved(data_dir, {"sessions": ["first"]})
    conn, recovery = startup.open_checked(data_dir)
    try:
        assert recovery is None and await _document(conn) == {"sessions": ["first"]}
    finally:
        conn.close()
    # A data folder with no database: the engine makes one.
    conn, recovery = startup.open_checked(tmp_path / "new")
    try:
        assert recovery is None and db.quick_check(conn)
    finally:
        conn.close()


async def test_a_bad_database_comes_back_from_the_newest_snapshot_that_passes_and_the_bad_file_is_kept(tmp_path) -> None:
    data_dir = tmp_path / "data"
    folder = data_dir / snapshots.FOLDER
    path = data_dir / db.DATABASE_NAME
    await _saved(data_dir, {"sessions": ["first"]})
    good = snapshots.write(path, folder, "auto", NOW - 3600)
    # A newer snapshot that is no database, and the newest one that is no gzip file.
    no_database = folder / snapshots._name(NOW - 1800, "auto")
    with gzip.open(no_database, "wb") as out:
        out.write(GARBAGE)
    no_gzip = folder / snapshots._name(NOW - 600, "auto")
    no_gzip.write_bytes(GARBAGE)
    # The database breaks, with the two files that SQLite keeps beside it.
    path.write_bytes(GARBAGE)
    for ending in startup.WAL_FILES:
        path.with_name(path.name + ending).write_bytes(b"the bad database's own file")

    conn, recovery = startup.open_checked(data_dir, now=NOW)
    try:
        assert recovery is not None and recovery.restored_from == good.name
        assert recovery.skipped == (no_gzip.name, no_database.name) and "DatabaseError" in recovery.fault
        assert recovery.bad_file == "padspan.db.bad-20260304-120000"
        assert await _document(conn) == {"sessions": ["first"]} and db.quick_check(conn)
    finally:
        conn.close()
    # The bad file and its two files are kept under the other name. The file and its WAL keep their bytes: the check
    # reads the file with a connection that cannot write, because a connection that can write removes the WAL files
    # of a file that is no database. SQLite rewrites the `-shm` file, which is an index and holds no data.
    assert (data_dir / recovery.bad_file).read_bytes() == GARBAGE
    assert (data_dir / (recovery.bad_file + "-wal")).read_bytes() == b"the bad database's own file"
    assert (data_dir / (recovery.bad_file + "-shm")).is_file()
    assert not any((data_dir / (db.DATABASE_NAME + ending)).exists() for ending in startup.WAL_FILES)
    assert not (data_dir / (db.DATABASE_NAME + ".restore")).exists()
    # Each snapshot stays: a restore reads a snapshot and removes none.
    assert {snapshot.name for snapshot in snapshots.list_snapshots(folder)} == {good.name, no_database.name, no_gzip.name}
    assert recovery.as_dict() == {"fault": recovery.fault, "bad_file": recovery.bad_file, "restored_from": good.name,
                                  "skipped": [no_gzip.name, no_database.name]}
    # The next start finds a database that passes.
    conn, again = startup.open_checked(data_dir, now=NOW + 60)
    conn.close()
    assert again is None


def test_the_check_passes_a_database_after_an_unclean_stop_and_keeps_the_rows_of_its_wal(tmp_path) -> None:
    """An engine that was killed leaves its last writes in the WAL file alone. The check must not take that for a
    fault, and the open after it must hold those writes."""
    live = tmp_path / "live"
    writer = db.open_database(live / db.DATABASE_NAME)
    try:
        with writer:
            writer.execute("INSERT INTO meta (key, value) VALUES ('example_last_write', 'in the WAL')")
        # The files as a kill of the process leaves them: the database and its WAL, with no checkpoint.
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        for name in (db.DATABASE_NAME, db.DATABASE_NAME + "-wal"):
            shutil.copy2(live / name, data_dir / name)
    finally:
        writer.close()
    assert startup._fault(data_dir / db.DATABASE_NAME) is None
    assert (data_dir / (db.DATABASE_NAME + "-wal")).stat().st_size > 0, "the check removed the WAL file"
    conn, recovery = startup.open_checked(data_dir)
    try:
        assert recovery is None and db.meta(conn, "example_last_write") == "in the WAL"
    finally:
        conn.close()


@pytest.mark.parametrize("with_snapshot", [False, True])
async def test_with_no_snapshot_that_passes_the_bad_file_stays_and_the_open_raises(tmp_path, with_snapshot) -> None:
    """The engine never starts on an empty database in the place of a broken one."""
    data_dir = tmp_path / "data"
    folder = data_dir / snapshots.FOLDER
    path = data_dir / db.DATABASE_NAME
    data_dir.mkdir()
    path.write_bytes(GARBAGE)
    if with_snapshot:
        folder.mkdir()
        (folder / snapshots._name(NOW - 600, "auto")).write_bytes(GARBAGE)
    for _ in range(2):                                  # each start finds the same file and stops the same way
        with pytest.raises(sqlite3.DatabaseError, match=f"none of {1 if with_snapshot else 0} snapshots passes the check"):
            startup.open_checked(data_dir, now=NOW)
        assert path.read_bytes() == GARBAGE
        assert sorted(p.name for p in data_dir.iterdir() if p.is_file()) == [db.DATABASE_NAME]
