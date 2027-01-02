# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The connection, the database file and its migration (storage/connection.py, database_file.py and migrations.py)."""

from __future__ import annotations

import re
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from padspan_engine.storage import connection, database_file, migrations
from padspan_engine.storage.connection import DatabaseRefused, connect, pragma, transaction
from schema_db import SCHEMA

TWO_TABLES = """
    CREATE TABLE floor (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL) STRICT;
    CREATE TABLE room (id INTEGER PRIMARY KEY AUTOINCREMENT, floor_id INTEGER NOT NULL REFERENCES floor (id) ON DELETE CASCADE) STRICT;
    INSERT INTO floor (name) VALUES ('Ground'), ('Upstairs');
    INSERT INTO room (floor_id) VALUES (1), (2), (2)
"""


@pytest.fixture
def old_file(tmp_path) -> Path:
    """A database with two made-up tables and schema version 3."""
    path = tmp_path / database_file.DATABASE_NAME
    with closing(connect(path, create=True)) as db:
        db.executescript(TWO_TABLES)
        database_file.set_identity(db, 3)
        connection.use_write_ahead_log(db)
    return path


def rows(path: Path, query: str) -> list[tuple]:
    with closing(connect(path, read_only=True)) as db:
        return db.execute(query).fetchall()


# -- the connection --------------------------------------------------------------------------------------------------------


def test_each_connection_has_the_pragmas_and_python_holds_no_transaction(tmp_path) -> None:
    with closing(connect(tmp_path / "x.db", create=True)) as db:
        db.execute("CREATE TABLE room (id INTEGER PRIMARY KEY) STRICT")
        assert {name: pragma(db, name) for name in connection.PRAGMAS} == {
            "foreign_keys": 1,
            "synchronous": 2,
            "busy_timeout": 5000,
            "trusted_schema": 0,
            "mmap_size": 0,
            "secure_delete": 2,
        }
        db.execute("INSERT INTO room VALUES (1)")
        assert not db.in_transaction


def test_a_pragma_that_sqlite_ignores_is_an_error(tmp_path) -> None:
    with closing(connect(tmp_path / "x.db", create=True)) as db, transaction(db):
        with pytest.raises(DatabaseRefused, match=r"foreign_keys = OFF\. Its value is 1"):
            connection.set_pragma(db, "foreign_keys", "OFF", 0)
        with pytest.raises(DatabaseRefused, match=r"no_such_pragma = 1\. Its value is None"):
            connection.set_pragma(db, "no_such_pragma", "1", 1)


def test_a_read_only_connection_refuses_each_write(old_file) -> None:
    with closing(connect(old_file, read_only=True)) as db, pytest.raises(sqlite3.OperationalError, match="readonly"):
        db.execute("DELETE FROM room")


def test_a_missing_file_is_an_error_and_no_empty_database(tmp_path) -> None:
    with pytest.raises(sqlite3.OperationalError, match="unable to open"):
        connect(tmp_path / "x.db")
    assert list(tmp_path.iterdir()) == []


def test_an_older_sqlite_library_is_refused() -> None:
    connection.check_library((3, 45, 3))
    with pytest.raises(DatabaseRefused, match=r"version 3\.45\.2, and PadSpan needs 3\.45\.3"):
        connection.check_library((3, 45, 2))


def test_without_shared_memory_the_file_keeps_the_rollback_journal(tmp_path) -> None:
    with closing(connect(tmp_path / "x.db", create=True)) as db:
        db.execute("CREATE TABLE room (id INTEGER PRIMARY KEY) STRICT")
    # SQLite gives a connection with `nolock` no write-ahead log, as on a disk that does not support it.
    with closing(sqlite3.connect(f"{(tmp_path / 'x.db').as_uri()}?nolock=1", uri=True, autocommit=True)) as db:
        assert not connection.use_write_ahead_log(db)
        assert pragma(db, "journal_mode") == "delete"
    with closing(connect(tmp_path / "x.db")) as db:
        assert connection.use_write_ahead_log(db)


def test_an_error_leaves_the_database_as_it_was(old_file) -> None:
    with closing(connect(old_file)) as db:
        with pytest.raises(sqlite3.IntegrityError), transaction(db):
            db.execute("DELETE FROM room")
            db.execute("INSERT INTO room (floor_id) VALUES (99)")
        assert not db.in_transaction
        assert db.execute("SELECT count(*) FROM room").fetchone() == (3,)


# -- the file ------------------------------------------------------------------------------------------------------------


def test_a_new_database_has_the_scripts_tables_the_version_and_the_id(tmp_path) -> None:
    path = tmp_path / "data" / database_file.DATABASE_NAME
    database_file.create_database(path)
    assert [file.name for file in path.parent.iterdir()] == [path.name]
    with closing(connect(path)) as db, closing(sqlite3.connect(":memory:")) as script:
        script.executescript(SCHEMA.read_text(encoding="utf-8"))
        everything = "SELECT type, name, sql FROM sqlite_master ORDER BY name"
        assert db.execute(everything).fetchall() == script.execute(everything).fetchall()
        assert database_file.schema_version(db) == database_file.SCHEMA_VERSION
        database_file.full_check(db)
    # The script's first line states the version too.
    assert f"schema version {database_file.SCHEMA_VERSION}." in SCHEMA.read_text(encoding="utf-8").partition("\n")[0]


def test_an_existing_file_is_never_replaced_by_a_new_one(old_file) -> None:
    with pytest.raises(DatabaseRefused, match="exists"):
        database_file.create_database(old_file)
    assert rows(old_file, "SELECT count(*) FROM room") == [(3,)]


@pytest.mark.parametrize("last_step", ["set_identity", "finish_part"])
def test_a_stop_during_the_creation_leaves_no_database(tmp_path, last_step) -> None:
    """A child process ends before the commit, or between the commit and the new name. The next creation succeeds
    beside the leftover."""
    path = tmp_path / database_file.DATABASE_NAME
    code = (
        "import os, sys; sys.path.insert(0, sys.argv[1]); import conftest; from pathlib import Path;"
        "from padspan_engine.storage import database_file;"
        f"database_file.{last_step} = lambda *_: os._exit(9);"
        "database_file.create_database(Path(sys.argv[2]))"
    )
    run = subprocess.run(
        [sys.executable, "-c", code, str(Path(__file__).parent), str(path)],
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert run.returncode == 9, run.stderr
    assert not path.exists() and [file.name for file in tmp_path.glob("*.part")] == ["padspan.db.part"]
    database_file.create_database(path)
    assert [file.name for file in tmp_path.iterdir()] == ["padspan.db"]


def test_a_file_of_another_program_or_of_a_newer_padspan_is_refused(old_file) -> None:
    with closing(connect(old_file)) as db:
        assert database_file.schema_version(db, newest=3) == 3
        with pytest.raises(
            DatabaseRefused,
            match="a newer PadSpan HA wrote the database: its schema has version 3, and this one knows 2",
        ):
            database_file.schema_version(db, newest=2)
        db.execute("PRAGMA application_id = 7")
        with pytest.raises(DatabaseRefused, match="not a database of PadSpan HA"):
            database_file.schema_version(db, newest=3)


def test_the_checks_find_a_lost_reference_and_a_damaged_page(old_file) -> None:
    with closing(connect(old_file)) as db:
        database_file.full_check(db)
        database_file.checkpoint(db)
        root, size = db.execute("SELECT rootpage FROM sqlite_master WHERE name = 'room'").fetchone()[0], pragma(
            db, "page_size"
        )
        connection.set_pragma(db, "foreign_keys", "OFF", 0)
        db.execute("DELETE FROM floor WHERE id = 1")
        database_file.quick_check(db)
        with pytest.raises(
            DatabaseRefused, match="1 rows reference a row that does not exist, the first one in the table room"
        ):
            database_file.full_check(db)
    with old_file.open("r+b") as file:
        file.seek((root - 1) * size)
        file.write(b"\xff" * size)
    with closing(connect(old_file)) as db, pytest.raises((DatabaseRefused, sqlite3.DatabaseError)):
        database_file.quick_check(db)


def test_a_copy_is_one_whole_file_with_what_the_log_still_holds(old_file, tmp_path) -> None:
    target = tmp_path / "copies" / "copy.db"
    target.parent.mkdir()
    target.write_bytes(b"an older copy")
    with closing(connect(old_file)) as db:
        db.execute("INSERT INTO floor (name) VALUES ('Attic')")
        assert old_file.with_name("padspan.db-wal").stat().st_size > 0
        database_file.copy_database(db, target)
    assert [file.name for file in target.parent.iterdir()] == ["copy.db"]
    assert rows(target, "SELECT name FROM floor ORDER BY id") == [("Ground",), ("Upstairs",), ("Attic",)]


def test_the_checkpoint_empties_the_log_and_says_when_a_reader_blocks_it(old_file) -> None:
    log = old_file.with_name("padspan.db-wal")
    with closing(connect(old_file)) as writer, closing(connect(old_file, read_only=True)) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM room").fetchone()
        writer.execute("DELETE FROM room")
        writer.execute("PRAGMA busy_timeout = 1")
        assert not database_file.checkpoint(writer)
        reader.execute("ROLLBACK")
        assert database_file.checkpoint(writer)
        assert log.stat().st_size == 0


# -- the migration ---------------------------------------------------------------------------------------------------------


def add_area(db: sqlite3.Connection) -> None:
    db.execute("ALTER TABLE room ADD COLUMN area_m2 REAL")


def fill_area(db: sqlite3.Connection) -> None:
    db.execute("UPDATE room SET area_m2 = id * 1.5")


def copies(path: Path) -> list[str]:
    return [file.name for file in path.parent.glob("*.version-*")]


def test_a_migration_runs_each_step_once_and_keeps_a_copy_until_the_next_start(old_file) -> None:
    with closing(connect(old_file)) as db:
        assert migrations.migrate(db, old_file, steps={3: add_area, 4: fill_area}, newest=5)
        assert (pragma(db, "user_version"), pragma(db, "foreign_keys")) == (5, 1)
        assert db.execute("SELECT area_m2 FROM room").fetchall() == [(1.5,), (3.0,), (4.5,)]
        assert copies(old_file) == ["padspan.db.version-3"]
        assert rows(old_file.with_name("padspan.db.version-3"), "PRAGMA user_version") == [(3,)]
        # The next start finds the newest version and deletes the copy.
        assert not migrations.migrate(db, old_file, steps={3: add_area, 4: fill_area}, newest=5)
        assert copies(old_file) == []


def test_a_step_that_fails_leaves_the_version_before_it(old_file) -> None:
    def _delete_floors(db: sqlite3.Connection) -> None:
        db.execute("DELETE FROM floor")  # the rooms stay and reference nothing

    with closing(connect(old_file)) as db:
        with pytest.raises(DatabaseRefused, match="3 rows reference a row that does not exist"):
            migrations.migrate(db, old_file, steps={3: add_area, 4: _delete_floors}, newest=5)
        assert (pragma(db, "user_version"), pragma(db, "foreign_keys")) == (4, 1)
        assert db.execute("SELECT count(*) FROM floor").fetchone() == (2,)
        # The next start goes on from there.
        assert migrations.migrate(db, old_file, steps={3: add_area, 4: fill_area}, newest=5)
        assert pragma(db, "user_version") == 5


def test_a_missing_step_and_a_full_disk_stop_the_migration_before_it_starts(old_file, monkeypatch) -> None:
    with closing(connect(old_file)) as db:
        with pytest.raises(DatabaseRefused, match="schema version 3, and PadSpan HA has no step from version 4"):
            migrations.migrate(db, old_file, steps={3: add_area}, newest=5)
        size = pragma(db, "page_count") * pragma(db, "page_size")
        monkeypatch.setattr(shutil, "disk_usage", lambda folder: SimpleNamespace(free=2 * size - 1))
        with pytest.raises(DatabaseRefused, match="the disk has 0MB free"):
            migrations.migrate(db, old_file, steps={3: add_area, 4: fill_area}, newest=5)
        assert (pragma(db, "user_version"), copies(old_file)) == (3, [])


def schema_of(db: sqlite3.Connection) -> list[tuple]:
    """Each table, index, trigger and view. A rename puts the table's name in quotes, which changes nothing."""
    return [
        (kind, name, re.sub(r'^CREATE TABLE "(\w+)"', r"CREATE TABLE \1", sql or ""))
        for kind, name, sql in db.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name")
    ]


def test_each_table_can_be_created_again_with_its_rows_its_counter_and_all_that_names_it(tmp_path) -> None:
    path = tmp_path / database_file.DATABASE_NAME
    database_file.create_database(path)
    with closing(connect(path)) as db:
        db.execute("INSERT INTO author (author_type) VALUES ('engine')")
        db.execute(
            "INSERT INTO floor (id, name, level, placed_z_m, height_m, created_ms, created_by, updated_ms, updated_by)"
            " VALUES (1, 'Ground', 0, 0, 2.8, 1, 1, 1, 1), (2, 'Upstairs', 1, 2.8, 2.8, 1, 1, 1, 1)"
        )
        db.execute(
            "INSERT INTO room (floor_id, name, created_ms, created_by, updated_ms, updated_by) VALUES (1, 'Hall', 1, 1, 1, 1)"
        )
        db.execute("DELETE FROM floor WHERE id = 2")
        before = schema_of(db)
        tables = [name for kind, name, _ in before if kind == "table" and not name.startswith("sqlite_")]
        assert len(tables) > 100

        def _create_all_again(step_db: sqlite3.Connection) -> None:
            for table in tables:
                sql = step_db.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
                columns = [row[1] for row in step_db.execute(f"PRAGMA table_xinfo({table})") if row[6] == 0]
                migrations.recreate_table(step_db, table, sql, {name: name for name in columns})

        assert migrations.migrate(
            db, path, steps={database_file.SCHEMA_VERSION: _create_all_again}, newest=database_file.SCHEMA_VERSION + 1
        )
        assert schema_of(db) == before
        assert db.execute("SELECT floor.name, room.name FROM room JOIN floor ON floor.id = floor_id").fetchall() == [
            ("Ground", "Hall")
        ]
        # No later floor gets the deleted floor's id.
        new = db.execute(
            "INSERT INTO floor (name, level, placed_z_m, height_m, created_ms, created_by, updated_ms, updated_by) VALUES ('Attic', 2, 5, 2, 1, 1, 1, 1)"
        )
        assert new.lastrowid == 3


def test_a_table_is_created_again_only_with_the_foreign_keys_off(old_file) -> None:
    with closing(connect(old_file)) as db, transaction(db), pytest.raises(RuntimeError, match="only inside a step"):
        migrations.recreate_table(db, "floor", "CREATE TABLE floor (id INTEGER PRIMARY KEY)", {"id": "id"})
