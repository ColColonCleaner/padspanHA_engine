# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The open database: one writer, some readers and the open batch (docs/05_SQLITE_RULES.md, 5.3 to 5.5).

One thread holds the one connection that writes, and it runs each checkpoint. Each reader has a thread and a
connection of its own. The engine's loop gives both of them functions and waits for the result, so the loop never
waits for the disk:

    async def rename(room: int, name: str) -> None:
        await database.act("room_rename", author, lambda write: write.db.execute(
            "UPDATE room SET name = ? WHERE id = ?", (name, room)))

A result arrives only after the commit. The engine's own rows, such as the history, go into the open batch with
`add_row`, and the engine writes that batch at an interval, before each act and at the stop.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import threading
import time
from collections.abc import Awaitable, Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
from pathlib import Path
from typing import Any, TypeVar

from . import configuration_changes, database_file, migrations, restore, snapshots
from .configuration_changes import ENGINE, Author, Write
from .connection import DatabaseRefused, connect, use_write_ahead_log
from .undo import NotUndone, undo

_LOGGER = logging.getLogger(__name__)
T = TypeVar("T")
Row = tuple[str, Sequence[Any]]

READERS = 2
BATCH_INTERVAL_S = 300.0
MAINTENANCE_INTERVAL_S = 86400.0
# How many rows the open batch keeps while the disk takes none. After that, the oldest rows go.
MOST_WAITING_ROWS = 100_000
# One transaction of this size took 27ms in the measurement of docs/04_DATABASE.md, 4.5.4.
ROWS_IN_A_DELETE = 5000
# How many discarded rows of one batch get a log line. Each one is counted.
DISCARD_LOG_LINES = 5
# The errors that say something about the disk or another program, and nothing about a row.
NOT_THE_ROWS_FAULT = frozenset(
    {
        sqlite3.SQLITE_BUSY,
        sqlite3.SQLITE_LOCKED,
        sqlite3.SQLITE_NOMEM,
        sqlite3.SQLITE_READONLY,
        sqlite3.SQLITE_IOERR,
        sqlite3.SQLITE_CORRUPT,
        sqlite3.SQLITE_FULL,
        sqlite3.SQLITE_CANTOPEN,
        sqlite3.SQLITE_NOTADB,
    }
)


def wall_clock_ms() -> int:
    return time.time_ns() // 1_000_000


class Database:
    """The engine's database. `open` comes first and `close` last, and both run on the loop."""

    def __init__(self, folder: Path, *, now_ms: Callable[[], int] = wall_clock_ms) -> None:
        self.path = folder / database_file.DATABASE_NAME
        self.snapshot_folder = folder / snapshots.FOLDER
        self._now_ms = now_ms
        self._writer = ThreadPoolExecutor(1, thread_name_prefix="padspan-engine-writer")
        self._readers = ThreadPoolExecutor(READERS, thread_name_prefix="padspan-engine-reader")
        # The writer's connection. Only the writer's thread uses it.
        self._db: sqlite3.Connection | None = None
        # Each reader's connection, under its thread. The list has them all for the close.
        self._of_thread = threading.local()
        self._reader_connections: list[sqlite3.Connection] = []
        self._batch: list[Row] = []
        self._batch_lock = asyncio.Lock()
        self._snapshot_lock = asyncio.Lock()
        # Set while a read can run: from the open to the close, and not during a restore.
        self._readable = asyncio.Event()
        self.is_open = False
        # False: the disk does not support the write-ahead log, and the bridge creates a repair issue.
        self.write_ahead_log = False
        # What replaced a damaged file at the start. The bridge creates a repair issue from it. None: nothing did.
        self.restored: restore.Restored | None = None
        # The reason why the newest batch is not on the disk. Empty: it is there.
        self.batch_error = ""
        self.counts = {"acts": 0, "batches": 0, "batch_rows": 0, "rows_discarded": 0}

    def info(self) -> dict[str, Any]:
        """What the diagnostics show about the database."""
        return {
            "open": self.is_open,
            "sqlite_version": sqlite3.sqlite_version,
            "schema_version": database_file.SCHEMA_VERSION,
            "write_ahead_log": self.write_ahead_log,
            "waiting_rows": len(self._batch),
            "batch_error": self.batch_error,
            "restored": self._restored_info(),
            "counts": dict(self.counts),
        }

    def _restored_info(self) -> dict[str, Any] | None:
        done = self.restored
        if done is None:
            return None
        return {
            "snapshot": done.snapshot.name,
            "damaged": done.damaged.name if done.damaged else None,
            "lost": done.lost,
        }

    # -- the start and the stop -------------------------------------------------------------------------------------

    def is_new(self) -> bool:
        """Whether the home has neither a database nor a snapshot that can replace a lost one."""
        return not self.path.exists() and not snapshots.snapshots_in(self.snapshot_folder)

    async def open(self) -> None:
        """Opens the file, or creates it, and migrates it. It raises `DatabaseRefused` when the engine cannot use it."""
        self.write_ahead_log = await self._on_writer(self._open)
        self.is_open = True
        self._readable.set()
        if not self.write_ahead_log:
            _LOGGER.warning(
                "The disk of %s does not support SQLite's write-ahead log. PadSpan uses the slower rollback journal",
                self.path,
            )

    def _open(self) -> bool:
        try:
            self.restored = restore.check_at_start(self.path, self.snapshot_folder, self._now_ms())
            if not self.path.exists():
                database_file.create_database(self.path)
            self._db = connect(self.path)
            # A file of another program stays as it is, so this test comes before the first change to the file.
            old = database_file.schema_version(self._db) < database_file.SCHEMA_VERSION
            write_ahead_log = use_write_ahead_log(self._db)
            if old:
                snapshots.create_snapshot(self.path, self.snapshot_folder, snapshots.BEFORE_UPGRADE, self._now_ms())
            migrations.migrate(self._db, self.path)
            if old:
                snapshots.create_snapshot(self.path, self.snapshot_folder, snapshots.AFTER_UPGRADE, self._now_ms())
            self._optimize(at_open=True)
            configuration_changes.create_triggers(self._db)
        except (sqlite3.Error, OSError) as error:
            self._close()
            raise DatabaseRefused(f"the database {self.path} does not open: {error}") from error
        except BaseException:
            self._close()
            raise
        return write_ahead_log

    async def close(self) -> None:
        """Writes the open batch and closes each connection, the writer's last. A second call does nothing."""
        if self.is_open:
            await self.write_batch()
        self.is_open = False
        await asyncio.to_thread(self._close_all)

    def _close_all(self) -> None:
        self._close_readers()
        try:
            self._writer.submit(self._close)
        except RuntimeError:  # a second call: the writer's thread has ended
            return
        self._writer.shutdown()

    def _close_readers(self) -> None:
        self._readers.shutdown()
        for connection in self._reader_connections:
            connection.close()
        self._reader_connections = []

    def _close(self) -> None:
        connection, self._db = self._db, None
        if connection is not None:
            connection.close()

    # -- writing ----------------------------------------------------------------------------------------------------

    async def act(
        self, act_type: str, author: Author, change: Callable[[Write], T], *, first_act_id: int | None = None
    ) -> T:
        """One act: everything that one command changes, in one transaction. An error changes nothing."""

        def _act(db: sqlite3.Connection) -> T:
            with configuration_changes.act(db, act_type, author, self._now_ms(), first_act_id=first_act_id) as opened:
                return change(opened)

        await self.write_batch()
        result = await self._on_writer(lambda: _act(self._connection()))
        self.counts["acts"] += 1
        return result

    async def undo(self, acts: Iterable[int], author: Author) -> list[NotUndone]:
        """Undoes these acts in one new act, and gives each row that is not as it was before."""
        undone = list(acts)
        await self.write_batch()
        not_undone = await self._on_writer(lambda: undo(self._connection(), undone, author, self._now_ms()))
        self.counts["acts"] += 1
        return not_undone

    async def write(self, change: Callable[[Write], T], author: Author = ENGINE) -> T:
        """One transaction that is no act, such as the end of a stay."""

        def _write(db: sqlite3.Connection) -> T:
            with configuration_changes.write(db, author, self._now_ms()) as opened:
                return change(opened)

        return await self._on_writer(lambda: _write(self._connection()))

    async def delete_in_steps(self, statement: str, values: Sequence[Any] = ()) -> int:
        """Deletes old rows in small transactions, so that other writes run between them. Gives how many rows went.

        The statement takes the size of a step as its last value, such as `DELETE FROM positioning_room_span WHERE id
        IN (SELECT id FROM positioning_room_span WHERE end_ms < ? LIMIT ?)`.
        """
        await self.write_batch()
        deleted = 0
        while True:
            step = await self.write(lambda opened: opened.db.execute(statement, (*values, ROWS_IN_A_DELETE)).rowcount)
            deleted += step
            if step < ROWS_IN_A_DELETE:
                return deleted

    def _connection(self) -> sqlite3.Connection:
        if self._db is None:
            raise DatabaseRefused("the database is not open")
        return self._db

    async def _on_writer(self, job: Callable[[], T]) -> T:
        return await asyncio.get_running_loop().run_in_executor(self._writer, job)

    # -- the open batch ---------------------------------------------------------------------------------------------

    def add_row(self, statement: str, values: Sequence[Any]) -> None:
        """Adds one row to the open batch. The writer runs the statements in the order of their arrival."""
        self._batch.append((statement, values))

    def waiting_rows(self) -> list[Row]:
        """The rows that the open batch holds, for a screen that shows the newest minutes too."""
        return list(self._batch)

    async def write_batch(self) -> None:
        """Writes the open batch. When the disk takes no write, the rows wait for the next try."""
        # A task that is canceled here must not lose the rows, so the write itself goes on.
        await asyncio.shield(asyncio.ensure_future(self._write_batch()))

    async def _write_batch(self) -> None:
        async with self._batch_lock:
            rows, self._batch = self._batch, []
            if not rows:
                return
            try:
                discarded = await self._on_writer(lambda: _write_rows(self._connection(), rows, self._now_ms()))
            except sqlite3.Error as error:
                self._batch = rows + self._batch
                lost = max(0, len(self._batch) - MOST_WAITING_ROWS)
                del self._batch[:lost]
                self.counts["rows_discarded"] += lost
                self.batch_error = f"{type(error).__name__}: {error}"
                _LOGGER.error("PadSpan could not write %d rows, and it tries again: %s", len(rows), self.batch_error)
                return
            self.batch_error = ""
            self.counts["batches"] += 1
            self.counts["batch_rows"] += len(rows) - discarded
            self.counts["rows_discarded"] += discarded

    # -- reading ----------------------------------------------------------------------------------------------------

    async def read(self, query: Callable[[sqlite3.Connection], T]) -> T:
        """Runs a function that reads, on a connection that cannot write. All its queries see the same moment."""
        await self._readable.wait()
        return await asyncio.get_running_loop().run_in_executor(self._readers, self._read, query)

    def _read(self, query: Callable[[sqlite3.Connection], T]) -> T:
        db = getattr(self._of_thread, "db", None)
        if db is None:
            db = self._of_thread.db = connect(self.path, read_only=True, other_thread_closes=True)
            self._reader_connections.append(db)
        db.execute("BEGIN")
        try:
            result = query(db)
        finally:
            db.execute("ROLLBACK")
        if isinstance(result, Iterator):
            # An open cursor stops each checkpoint, and the log then grows without a limit.
            raise TypeError("a read gives its rows as a list, and never a cursor")
        return result

    # -- the snapshots ------------------------------------------------------------------------------------------------

    async def snapshot(self, reason: str) -> snapshots.Snapshot:
        """Writes one snapshot, such as before an act that can lose something, and deletes the ones that are too old."""
        await self.write_batch()
        async with self._snapshot_lock:
            return await asyncio.to_thread(self._snapshot, reason)

    def _snapshot(self, reason: str) -> snapshots.Snapshot:
        now_ms = self._now_ms()
        created = snapshots.create_snapshot(self.path, self.snapshot_folder, reason, now_ms)
        snapshots.delete_old_snapshots(self.snapshot_folder, now_ms)
        return created

    async def snapshot_once_a_day(self) -> snapshots.Snapshot | None:
        """Writes the daily snapshot when the newest one is a day old and the setup changed since then."""
        existing = await asyncio.to_thread(snapshots.snapshots_in, self.snapshot_folder)
        if existing:
            newest = existing[0].created_ms
            if self._now_ms() - newest < snapshots.DAY_MS:
                return None
            if not await self.read(lambda db: snapshots.setup_changed_since(db, newest)):
                return None
        return await self.snapshot(snapshots.DAILY)

    async def restore(self, snapshot: Path) -> list[str]:
        """Replaces the database with a snapshot, and keeps what only the present file has, such as the history. It gives
        each part that was lost. An error before the exchange of the files changes nothing.

        The live state still describes the former database afterwards, so its owner computes it again.
        """
        await self.snapshot(snapshots.BEFORE_RESTORE)
        self._readable.clear()
        try:
            # No batch may arrive between the copy of the history and the exchange of the files.
            async with self._batch_lock:
                return await self._on_writer(lambda: self._restore(snapshot))
        finally:
            if self._db is not None:
                self._readable.set()
            else:
                self.is_open = False

    def _restore(self, snapshot: Path) -> list[str]:
        part = database_file.new_part(self.path)
        lost = restore.build(snapshot, self.path, part, self._now_ms())
        self._close_readers()
        self._close()
        # The close emptied the log. A log that is still there belongs to the former file, and the new one must not read it.
        for ending in ("-wal", "-shm"):
            self.path.with_name(self.path.name + ending).unlink(missing_ok=True)
        database_file.finish_part(part, self.path)
        self._readers = ThreadPoolExecutor(READERS, thread_name_prefix="padspan-engine-reader")
        self._of_thread = threading.local()
        self._open()
        return lost

    # -- the care for the file --------------------------------------------------------------------------------------

    async def run_care(
        self, *, batch_interval_s: float = BATCH_INTERVAL_S, maintenance_interval_s: float = MAINTENANCE_INTERVAL_S
    ) -> None:
        """Writes the open batch at each interval and maintains the file once a day, until the task is canceled."""
        next_maintenance = time.monotonic() + maintenance_interval_s
        while True:
            await asyncio.sleep(batch_interval_s)
            await self.write_batch()
            await self._care_once(self.snapshot_once_a_day)
            if time.monotonic() >= next_maintenance:
                next_maintenance += maintenance_interval_s
                await self._care_once(self.maintain)

    async def _care_once(self, work: Callable[[], Awaitable[Any]]) -> None:
        """Runs one piece of the care. A fault in it goes into the log and stops nothing, and the next interval tries again."""
        try:
            await work()
        except (sqlite3.Error, DatabaseRefused, OSError) as error:
            _LOGGER.error("The care for the database failed, and PadSpan goes on: %s: %s", type(error).__name__, error)

    async def maintain(self) -> bool:
        """The daily work: new statistics for SQLite's planner, and an empty log. False when a reader blocked the log."""

        def _maintain() -> bool:
            self._optimize(at_open=False)
            return database_file.checkpoint(self._connection())

        return await self._on_writer(_maintain)

    def _optimize(self, *, at_open: bool) -> None:
        db = self._connection()
        if sqlite3.sqlite_version_info < (3, 46, 0):
            db.execute("PRAGMA analysis_limit = 400").fetchall()  # a later version limits the work by itself
        db.execute("PRAGMA optimize = 0x10002" if at_open else "PRAGMA optimize").fetchall()


def _write_rows(db: sqlite3.Connection, rows: list[Row], now_ms: int) -> int:
    """Writes one batch in one transaction, and gives the number of discarded rows. It raises when the disk takes no
    write. When a row breaks a rule twice, each row runs alone and the faulty ones are discarded."""
    failure: sqlite3.Error | None = None
    for _ in range(2):
        try:
            with configuration_changes.write(db, ENGINE, now_ms):
                for statement, group in groupby(rows, key=lambda row: row[0]):
                    db.executemany(statement, [values for _, values in group])
            return 0
        except sqlite3.Error as error:
            failure = error
    if failure is not None and _is_the_disk(failure):
        raise failure
    discarded = 0
    with configuration_changes.write(db, ENGINE, now_ms):
        for statement, values in rows:
            db.execute("SAVEPOINT batch_row")
            try:
                db.execute(statement, values)
            except sqlite3.Error as error:
                if _is_the_disk(error):
                    raise
                db.execute("ROLLBACK TO batch_row")
                discarded += 1
                if discarded <= DISCARD_LOG_LINES:
                    # No value goes into the log, because a value can be an address or a name.
                    _LOGGER.warning("PadSpan discarded a row that the database refuses: %s: %s", error, statement)
            db.execute("RELEASE batch_row")
    return discarded


def _is_the_disk(error: sqlite3.Error) -> bool:
    """True when the error comes from the disk or from another program, so that a later try can succeed."""
    return (getattr(error, "sqlite_errorcode", sqlite3.SQLITE_OK) & 0xFF) in NOT_THE_ROWS_FAULT
