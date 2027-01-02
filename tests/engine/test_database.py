# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The open database: the writer, the readers, the open batch and the daily work (storage/database.py)."""

from __future__ import annotations

import asyncio
import itertools
import logging
import sqlite3
import threading
from collections.abc import Awaitable, Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from padspan_engine.storage import database as database_module
from padspan_engine.storage.configuration_changes import ENGINE, Author, Write
from padspan_engine.storage.connection import DatabaseRefused, connect, pragma
from padspan_engine.storage.database import Database

PERSON = Author("user", "made-up-user", "Made-up person")
WHO = "created_ms, created_by, updated_ms, updated_by"
NEW_DEVICE = f"INSERT INTO device (id, {WHO}) VALUES (?, 1, 1, 1, 1)"
NEW_SPAN = f"INSERT INTO positioning_room_span (device_id, start_ms, end_ms, start_reason, {WHO}) VALUES (?, ?, ?, 'arrival', 1, 1, 1, 1)"


def run(folder: Path, body: Callable[[Database], Awaitable[Any]]) -> Any:
    """Runs a test's steps on an open database, whose clock counts 1, 2, 3 and so on."""

    async def _run() -> Any:
        clock = itertools.count(1)
        database = Database(folder, now_ms=lambda: next(clock))
        await database.open()
        try:
            return await body(database)
        finally:
            await database.close()

    return asyncio.run(_run())


def add_floor(name: str) -> Callable[[Write], int]:
    def _add(write: Write) -> int:
        done = write.db.execute(
            f"INSERT INTO floor (name, level, placed_z_m, height_m, {WHO}) VALUES (?, 0, 0, 2.8, ?, ?, ?, ?)",
            (name, write.now_ms, write.author_id, write.now_ms, write.author_id),
        )
        assert done.lastrowid is not None
        return done.lastrowid

    return _add


def query(sql: str) -> Callable[[sqlite3.Connection], list[tuple]]:
    return lambda db: db.execute(sql).fetchall()


def fail_writes(monkeypatch, error: str, code: int) -> list[bool]:
    """Each write of a batch fails as on a full disk, as long as the list holds True."""
    full = [True]
    real = database_module.configuration_changes.write

    def _write(*args):
        if full[0]:
            failure = sqlite3.OperationalError(error)
            failure.sqlite_errorcode = code
            raise failure
        return real(*args)

    monkeypatch.setattr(database_module.configuration_changes, "write", _write)
    return full


def test_an_act_is_on_the_disk_when_it_returns_and_an_undo_takes_it_back(tmp_path) -> None:
    async def _body(database: Database) -> None:
        number = await database.act("floor_add", PERSON, add_floor("Ground"))
        # Another connection sees it, so the commit is done.
        with closing(connect(database.path, read_only=True)) as other:
            assert other.execute("SELECT id, name FROM floor").fetchall() == [(number, "Ground")]
        acts = await database.read(
            query("SELECT c.id, act_type, author_type, name FROM configuration_act c JOIN author a ON a.id = acted_by")
        )
        assert acts == [(1, "floor_add", "user", "Made-up person")]
        assert await database.undo([1], PERSON) == []
        assert await database.read(query("SELECT count(*) FROM floor")) == [(0,)]

    run(tmp_path, _body)


def test_an_act_that_fails_changes_nothing_and_the_next_one_works(tmp_path) -> None:
    def _half(write: Write) -> None:
        add_floor("Ground")(write)
        raise ValueError("the command found a fault")

    async def _body(database: Database) -> None:
        with pytest.raises(ValueError, match="the command found a fault"):
            await database.act("floor_add", PERSON, _half)
        assert await database.read(query("SELECT count(*) FROM floor")) == [(0,)]
        assert await database.act("floor_add", PERSON, add_floor("Ground")) > 0

    run(tmp_path, _body)


def test_the_data_and_the_author_are_there_after_a_restart(tmp_path) -> None:
    run(tmp_path, lambda database: database.act("floor_add", PERSON, add_floor("Ground")))
    run(
        tmp_path,
        lambda database: database.act("floor_add", Author("user", "made-up-user", "New name"), add_floor("Upstairs")),
    )
    found = run(
        tmp_path,
        lambda database: database.read(
            query("SELECT f.name, a.id, a.name FROM floor f JOIN author a ON a.id = f.created_by ORDER BY f.id")
        ),
    )
    assert found == [("Ground", 1, "New name"), ("Upstairs", 1, "New name")]


def test_one_thread_writes_and_the_readers_cannot(tmp_path) -> None:
    async def _body(database: Database) -> None:
        writers = {await database.write(lambda write: threading.current_thread().name) for _ in range(3)}
        assert len(writers) == 1
        reader = await database.read(lambda db: (threading.current_thread().name, pragma(db, "query_only")))
        assert reader[0] not in writers and reader[1] == 1
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            await database.read(lambda db: db.execute("DELETE FROM floor"))

    run(tmp_path, _body)


def test_a_read_sees_one_moment_while_the_writer_commits(tmp_path) -> None:
    read_once, written = threading.Event(), threading.Event()

    def _read_twice(db: sqlite3.Connection) -> list[int]:
        first = db.execute("SELECT count(*) FROM floor").fetchone()[0]
        read_once.set()
        assert written.wait(20)
        return [first, db.execute("SELECT count(*) FROM floor").fetchone()[0]]

    async def _body(database: Database) -> None:
        reading = asyncio.ensure_future(database.read(_read_twice))
        assert await asyncio.to_thread(read_once.wait, 20)
        await database.act("floor_add", PERSON, add_floor("Ground"))
        written.set()
        assert await reading == [0, 0]
        assert await database.read(query("SELECT count(*) FROM floor")) == [(1,)]

    run(tmp_path, _body)


def test_a_read_that_gives_an_open_cursor_is_an_error(tmp_path) -> None:
    async def _body(database: Database) -> None:
        with pytest.raises(TypeError, match="never a cursor"):
            await database.read(lambda db: db.execute("SELECT 1"))

    run(tmp_path, _body)


# -- the open batch ----------------------------------------------------------------------------------------------------------


def test_the_stop_writes_the_open_batch_in_its_order(tmp_path) -> None:
    async def _body(database: Database) -> None:
        # Each span needs the device before it, so another order fails.
        for device in (1, 2):
            database.add_row(NEW_DEVICE, (device,))
            database.add_row(NEW_SPAN, (device, 10, 20))
        assert len(database.waiting_rows()) == 4
        assert await database.read(query("SELECT count(*) FROM device")) == [(0,)]

    run(tmp_path, _prepare)
    run(tmp_path, _body)
    assert run(
        tmp_path, lambda database: database.read(query("SELECT device_id FROM positioning_room_span ORDER BY 1"))
    ) == [(1,), (2,)]


async def _prepare(database: Database) -> None:
    """The first write creates the author 1, which the made-up rows name."""
    await database.write(lambda write: None)


def test_an_act_writes_the_open_batch_first(tmp_path) -> None:
    async def _body(database: Database) -> None:
        database.add_row(NEW_DEVICE, (1,))
        # Without the batch, the device of this update does not exist.
        updated = await database.act(
            "device_rename",
            PERSON,
            lambda write: write.db.execute("UPDATE device SET name = 'Keys' WHERE id = 1").rowcount,
        )
        assert (updated, database.waiting_rows()) == (1, [])

    run(tmp_path, _prepare)
    run(tmp_path, _body)


def test_a_row_that_breaks_a_rule_costs_only_itself(tmp_path, caplog) -> None:
    async def _body(database: Database) -> None:
        for device in (1, 2, 2, 3):  # the second row with 2 is refused
            database.add_row(NEW_DEVICE, (device,))
        database.add_row(NEW_SPAN, (77, 10, 20))  # no such device
        database.add_row("INSERT INTO no_such_table VALUES (?)", ("a value",))
        with caplog.at_level(logging.WARNING):
            await database.write_batch()
        assert await database.read(query("SELECT id FROM device ORDER BY id")) == [(1,), (2,), (3,)]
        assert (database.counts["batch_rows"], database.counts["rows_discarded"], database.batch_error) == (3, 3, "")
        assert len([record for record in caplog.records if "discarded a row" in record.message]) == 3
        assert "a value" not in caplog.text

    run(tmp_path, _prepare)
    run(tmp_path, _body)


def test_a_full_disk_keeps_the_batch_for_the_next_try(tmp_path, monkeypatch) -> None:
    async def _body(database: Database) -> None:
        database.add_row(NEW_DEVICE, (1,))
        full = fail_writes(monkeypatch, "database or disk is full", sqlite3.SQLITE_FULL)
        await database.write_batch()
        assert (len(database.waiting_rows()), database.batch_error) == (1, "OperationalError: database or disk is full")
        # While the disk is full, the newest rows stay and the oldest ones go.
        monkeypatch.setattr(database_module, "MOST_WAITING_ROWS", 2)
        database.add_row(NEW_DEVICE, (2,))
        database.add_row(NEW_DEVICE, (3,))
        await database.write_batch()
        assert ([values for _, values in database.waiting_rows()], database.counts["rows_discarded"]) == (
            [(2,), (3,)],
            1,
        )
        full[0] = False
        await database.write_batch()
        assert (database.waiting_rows(), database.batch_error) == ([], "")
        assert await database.read(query("SELECT id FROM device ORDER BY id")) == [(2,), (3,)]

    run(tmp_path, _prepare)
    run(tmp_path, _body)


def test_a_canceled_wait_loses_no_row(tmp_path) -> None:
    async def _body(database: Database) -> None:
        busy, go_on = threading.Event(), threading.Event()

        def _hold(write: Write) -> None:
            busy.set()
            assert go_on.wait(20)

        holding = asyncio.ensure_future(database.write(_hold))
        assert await asyncio.to_thread(busy.wait, 20)
        database.add_row(NEW_DEVICE, (1,))
        waiting = asyncio.ensure_future(database.write_batch())
        while database.waiting_rows():
            await asyncio.sleep(0)
        waiting.cancel()
        go_on.set()
        await holding
        await database.write_batch()
        assert await database.read(query("SELECT id FROM device")) == [(1,)]

    run(tmp_path, _prepare)
    run(tmp_path, _body)


# -- the care for the file ---------------------------------------------------------------------------------------------------


def test_old_rows_go_in_steps_and_another_write_runs_between_them(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database_module, "ROWS_IN_A_DELETE", 10)
    sizes = []
    real = Database.write

    async def _write(self, change, author=ENGINE):
        result = await real(self, change, author)
        sizes.append(result)
        return result

    async def _body(database: Database) -> None:
        database.add_row(NEW_DEVICE, (1,))
        for start in range(45):
            database.add_row(NEW_SPAN, (1, start, start + 1))
        await database.write_batch()
        monkeypatch.setattr(Database, "write", _write)
        deleting = database.delete_in_steps(
            "DELETE FROM positioning_room_span WHERE (device_id, start_ms) IN"
            " (SELECT device_id, start_ms FROM positioning_room_span WHERE end_ms < ? LIMIT ?)",
            (40,),
        )
        deleted, _ = await asyncio.gather(deleting, database.write(lambda write: "another write"))
        assert deleted == 39
        assert [size for size in sizes if size != "another write"] == [10, 10, 10, 9]
        assert sizes.index("another write") < 4
        assert await database.read(query("SELECT min(end_ms), count(*) FROM positioning_room_span")) == [(40, 6)]

    run(tmp_path, _prepare)
    run(tmp_path, _body)


def test_the_care_writes_the_batch_at_its_interval_and_empties_the_log_once_a_day(tmp_path) -> None:
    async def _body(database: Database) -> None:
        database.add_row(NEW_DEVICE, (1,))
        log = database.path.with_name("padspan.db-wal")
        caring = asyncio.ensure_future(database.run_care(batch_interval_s=0.01, maintenance_interval_s=0.02))
        async with asyncio.timeout(20):
            while database.waiting_rows() or log.stat().st_size:
                await asyncio.sleep(0.005)
        caring.cancel()
        assert await database.read(query("SELECT id FROM device")) == [(1,)]

    run(tmp_path, _prepare)
    run(tmp_path, _body)


def test_the_stop_leaves_one_file_and_a_second_stop_does_nothing(tmp_path) -> None:
    async def _body(database: Database) -> None:
        await database.act("floor_add", PERSON, add_floor("Ground"))
        await database.read(query("SELECT 1"))
        assert database.info()["open"] and database.info()["write_ahead_log"]
        await database.close()
        assert [file.name for file in tmp_path.iterdir()] == ["padspan.db"]

    run(tmp_path, _body)


@pytest.mark.parametrize("content", [b"", b"no database at all" * 100])
def test_a_file_that_is_no_database_of_padspan_is_refused_and_stays_as_it_is(tmp_path, content) -> None:
    path = tmp_path / "padspan.db"
    path.write_bytes(content)
    with pytest.raises(DatabaseRefused):
        run(tmp_path, _prepare)
    assert path.read_bytes() == content
