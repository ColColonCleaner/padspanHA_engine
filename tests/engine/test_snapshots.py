# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The automatic snapshots of the engine's database (storage/snapshots.py)."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from padspan_engine.const import CAPTURE_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.storage import db, snapshots, stored

DAY = 86400.0
# A small store of the engine that is one JSON row: the capture recorder's manifest. The cases save made-up documents.
STORE = CAPTURE_STORE_KEY
# 2026-03-04 12:00:00 UTC, a Wednesday.
NOW = datetime(2026, 3, 4, 12, 0, 0, tzinfo=timezone.utc).timestamp()


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    stored.Store.waiting.clear()
    connection.close()


def _made(engine: Engine) -> snapshots.Snapshots:
    return snapshots.Snapshots(engine.database, engine.data_dir / db.DATABASE_NAME, engine.data_dir / snapshots.FOLDER)


def _fake(folder: Path, moment: float, reason: str = "auto", size: int = 10) -> Path:
    """A file with a snapshot's name and a size, for the retention's cases. It holds no database."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / snapshots._name(moment, reason)
    path.write_bytes(b"x" * size)
    return path


async def test_a_snapshot_is_a_whole_copy_of_the_live_database_and_the_original_stays_as_it_was(engine, tmp_path) -> None:
    await stored.Store(engine.database, STORE).async_save({"rooms": ["Kitchen", "Hall"]})
    made = _made(engine)
    snapshot = await made.take(engine, "import", NOW)
    assert snapshot is not None and made.failed is None
    assert snapshot.name == "padspan-20260304-120000-import.db.gz" and snapshot.path.parent.name == snapshots.FOLDER
    assert snapshot.size == snapshot.path.stat().st_size > 0 and snapshot.time == NOW
    # No half file stays beside it.
    assert [path.name for path in snapshot.path.parent.iterdir()] == [snapshot.name]

    # A write after the snapshot is not in it.
    await stored.Store(engine.database, STORE).async_save({"rooms": ["Kitchen"]})
    copy = tmp_path / "restored.db"
    snapshots.restore_to(snapshot.path, copy)
    restored = db.open_database(copy)
    try:
        assert db.quick_check(restored)
        assert await stored.Store(restored, STORE).async_load() == {"rooms": ["Kitchen", "Hall"]}
        assert db.meta(restored, "database_id") == db.meta(engine.database, "database_id")
    finally:
        restored.close()
    assert await stored.Store(engine.database, STORE).async_load() == {"rooms": ["Kitchen"]}
    # A restore never writes over a file.
    with pytest.raises(FileExistsError):
        snapshots.restore_to(snapshot.path, copy)


async def test_a_snapshot_runs_while_the_engines_connection_holds_an_open_transaction(engine) -> None:
    """The copy runs on a connection of its own. It holds what is committed, and it does not wait for the writer."""
    await stored.Store(engine.database, STORE).async_save({"saved": True})
    engine.database.execute("INSERT INTO meta (key, value) VALUES ('example_open', 'not committed')")
    assert engine.database.in_transaction
    made = _made(engine)
    snapshot = await made.take(engine, "auto", NOW)
    assert snapshot is not None, made.failed
    engine.database.rollback()
    copy = engine.data_dir / "restored.db"
    snapshots.restore_to(snapshot.path, copy)
    restored = sqlite3.connect(copy)
    try:
        assert restored.execute("SELECT count(*) FROM meta WHERE key = 'example_open'").fetchone() == (0,)
        assert restored.execute("SELECT count(*) FROM json_rows WHERE name = ?", (STORE,)).fetchone() == (1,)
    finally:
        restored.close()


async def test_the_timer_writes_a_snapshot_only_when_the_database_changed(engine) -> None:
    made = _made(engine)
    assert made.changed(), "before the first snapshot of a run, the database counts as changed"
    first = await made.take_if_changed(engine, NOW)
    assert first is not None and not made.changed()
    assert await made.take_if_changed(engine, NOW + 1800) is None
    await stored.Store(engine.database, STORE).async_save({"n": 1})
    assert made.changed()
    second = await made.take_if_changed(engine, NOW + 3600)
    assert second is not None and second.name != first.name and not made.changed()
    assert made.as_dict() == {"count": 2, "bytes": first.size + second.size, "last": second.name, "failed": None}


async def test_a_snapshot_that_fails_leaves_no_file_and_the_next_timer_tries_again(engine, monkeypatch) -> None:
    made = _made(engine)

    def broken(*_args, **_named):
        raise OSError("a made-up fault of the disk")

    monkeypatch.setattr(snapshots.shutil, "copyfileobj", broken)
    assert await made.take(engine, "auto", NOW) is None
    assert made.failed == "OSError: a made-up fault of the disk" and made.changed()
    assert list((engine.data_dir / snapshots.FOLDER).iterdir()) == []
    monkeypatch.undo()
    assert await made.take_if_changed(engine, NOW) is not None and made.failed is None


def test_two_snapshots_in_one_second_get_two_names_and_a_wrong_reason_is_refused(engine) -> None:
    folder = engine.data_dir / snapshots.FOLDER
    path = engine.data_dir / db.DATABASE_NAME
    first = snapshots.write(path, folder, "auto", NOW)
    second = snapshots.write(path, folder, "auto", NOW)
    assert (first.name, second.name) == ("padspan-20260304-120000-auto.db.gz", "padspan-20260304-120001-auto.db.gz")
    with pytest.raises(ValueError):
        snapshots.write(path, folder, "../elsewhere", NOW)
    assert [snapshot.name for snapshot in snapshots.list_snapshots(folder)] == [second.name, first.name]


def test_the_retention_keeps_the_newest_12_and_one_of_each_of_7_days_and_of_each_of_4_weeks(tmp_path) -> None:
    folder = tmp_path / snapshots.FOLDER
    # One snapshot each 30 minutes over the last 2 days, then one each day at noon back to 40 days.
    half_hours = [_fake(folder, NOW - 1800 * n) for n in range(96)]
    days = [_fake(folder, NOW - DAY * n) for n in range(2, 41)]
    (folder / "notes.txt").write_text("no snapshot", encoding="utf-8")
    (folder / "padspan-20260304-120000-auto.db.gz.part").write_bytes(b"half")
    removed = snapshots.prune(folder, NOW, free_bytes=10 ** 12)
    left = {snapshot.path for snapshot in snapshots.list_snapshots(folder)}
    assert left | set(removed) == set(half_hours) | set(days) and not left & set(removed)
    # The newest 12: the half hours from 12:00 back to 06:30 of today.
    newest_12 = set(half_hours[:12])
    # The newest of each of the last 7 days. Today's is among the 12. The newest of 03-03 and of 03-02 are their
    # 23:30 snapshots, and the 4 days before have their noon snapshot alone: 03-01, 02-28, 02-27 and 02-26.
    of_days = {half_hours[25], half_hours[73], *days[1:5]}
    assert (half_hours[25].name, half_hours[73].name) == ("padspan-20260303-233000-auto.db.gz", "padspan-20260302-233000-auto.db.gz")
    # The newest of each week of the last 28 days. The weeks 10 and 9 have theirs above. The newest ones of the weeks
    # 8, 7 and 6 are the Sundays 02-22, 02-15 and 02-08.
    of_weeks = {days[8], days[15], days[22]}
    assert [path.name[8:16] for path in (days[8], days[15], days[22])] == ["20260222", "20260215", "20260208"]
    assert left == newest_12 | of_days | of_weeks and len(left) == 21
    # Each other file stays, and the half file goes.
    assert (folder / "notes.txt").exists() and not (folder / "padspan-20260304-120000-auto.db.gz.part").exists()
    # A second run removes nothing more.
    assert snapshots.prune(folder, NOW, free_bytes=10 ** 12) == []


def test_the_snapshots_together_stay_under_their_size_limit_and_the_newest_one_always_stays(tmp_path, monkeypatch) -> None:
    folder = tmp_path / snapshots.FOLDER
    files = [_fake(folder, NOW - 1800 * n, size=400) for n in range(5)]
    # 10% of 30,000 free bytes is 3,000: all five stay.
    assert snapshots.prune(folder, NOW, free_bytes=30_000) == []
    # 10% of 10,000 free bytes is 1,000: the two newest stay.
    assert snapshots.prune(folder, NOW, free_bytes=10_000) == [files[4], files[3], files[2]]
    # The limit of the bytes themselves.
    monkeypatch.setattr(snapshots, "MAX_BYTES", 500)
    assert snapshots.prune(folder, NOW, free_bytes=10 ** 12) == [files[1]]
    # The newest one stays also when it alone is over the limit.
    monkeypatch.setattr(snapshots, "MAX_BYTES", 100)
    assert snapshots.prune(folder, NOW, free_bytes=10 ** 12) == []
    assert [snapshot.path for snapshot in snapshots.list_snapshots(folder)] == [files[0]]
