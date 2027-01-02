# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The snapshots, the check at the start and the restore (storage/snapshots.py and storage/restore.py)."""

from __future__ import annotations

import asyncio
import re
import sqlite3
import subprocess
import sys
from collections.abc import Awaitable, Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from padspan_engine.storage import database_file, migrations, restore, snapshots
from padspan_engine.storage.configuration_changes import Author, Write, tables_of
from padspan_engine.storage.connection import DatabaseRefused, connect
from padspan_engine.storage.database import Database
from schema_db import SCHEMA

PERSON = Author("user", "made-up-user")
DAY = snapshots.DAY_MS
NOON = 20_000 * DAY + DAY // 2
WHO = ("created_ms", "created_by", "updated_ms", "updated_by")
ADDRESS = "5A:5A:5A:00:00:01"


class Clock:
    """A wall clock that the test sets. Each reading is 1ms later than the one before it."""

    def __init__(self, now_ms: int = NOON) -> None:
        self.now_ms = now_ms

    def __call__(self) -> int:
        self.now_ms += 1
        return self.now_ms


def run(folder: Path, *steps: Callable[[Database], Awaitable[Any]], clock: Clock | None = None) -> Any:
    """Opens the database, runs the steps in their order, and closes it. Gives the last result."""

    async def _run() -> Any:
        database = Database(folder, now_ms=clock or Clock())
        await database.open()
        try:
            result = None
            for step in steps:
                result = await step(database)
            return result
        finally:
            await database.close()

    return asyncio.run(_run())


def add(write: Write, table: str, **values: Any) -> int:
    """Creates one row with its time and its author."""
    if table not in ("positioning_signal_strength", "positioning_device_location", "vacuum_outing_track_point"):
        values |= dict(zip(WHO, (write.now_ms, write.author_id) * 2, strict=True))
    done = write.db.execute(
        f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})", list(values.values())
    )
    assert done.lastrowid is not None
    return done.lastrowid


def house(write: Write) -> None:
    add(write, "floor", id=1, name="Ground", level=0, placed_z_m=0, height_m=2.8)
    add(write, "room", id=1, floor_id=1, name="Kitchen")
    add(write, "scanner", id=1, feed_type="espresense", feed_source_id="r1")
    add(write, "device", id=1, name="Keys")
    add(
        write,
        "identifier_address",
        id=1,
        address=ADDRESS,
        device_id=1,
        device_proof="user",
        device_proven_ms=1,
        first_heard_ms=1,
        last_heard_ms=1,
    )


def history(write: Write, *times: int, room: int = 1, scanner: int = 1) -> None:
    for time in times:
        add(
            write,
            "positioning_signal_strength",
            identifier_address_id=1,
            reported_ms=time,
            scanner_id=scanner,
            rssi_dbm=-60.5,
        )
        add(write, "positioning_device_location", device_id=1, solved_ms=time, room_id=room)
        add(
            write,
            "positioning_room_span",
            device_id=1,
            start_ms=time,
            end_ms=time + 5,
            room_id=room,
            start_reason="arrival",
        )


def act(change: Callable[[Write], Any]) -> Callable[[Database], Awaitable[Any]]:
    return lambda database: database.act("made_up_act", PERSON, change)


def write(change: Callable[[Write], Any]) -> Callable[[Database], Awaitable[Any]]:
    return lambda database: database.write(change)


def read(sql: str) -> Callable[[Database], Awaitable[Any]]:
    return lambda database: database.read(lambda db: db.execute(sql).fetchall())


def snapshot(database: Database) -> Awaitable[Any]:
    return database.snapshot("made_up_act")


def rename(name: str) -> Callable[[Write], Any]:
    return lambda opened: opened.db.execute("UPDATE room SET name = ? WHERE id = 1", (name,))


def rows(path: Path, sql: str) -> list[tuple]:
    with closing(connect(path, read_only=True)) as db:
        return db.execute(sql).fetchall()


def damage(folder: Path, table: str) -> None:
    """Overwrites the first page of a table, as a bad disk does."""
    path = folder / database_file.DATABASE_NAME
    root, size = rows(
        path, f"SELECT rootpage, (SELECT page_size FROM pragma_page_size) FROM sqlite_master WHERE name = '{table}'"
    )[0]
    with path.open("r+b") as file:
        file.seek((root - 1) * size)
        file.write(b"\xff" * size)


def files(folder: Path) -> list[str]:
    """The names in a folder. The check leaves an empty log and its index behind when the engine then stops."""
    return sorted(
        re.sub(r"bad-\d+", "bad-<time>", file.name)
        for file in folder.iterdir()
        if not (file.name.endswith("-shm") or (file.name.endswith("-wal") and not file.stat().st_size))
    )


# -- what a snapshot holds ------------------------------------------------------------------------------------------------


def test_a_snapshot_holds_the_setup_and_where_each_device_was_last(tmp_path) -> None:
    def _guest(opened: Write) -> None:
        add(opened, "device", id=2, guest_tag=1)
        add(opened, "guest_stay", device_id=2, name="Made-up guest", start_ms=5)

    made = run(tmp_path, act(house), write(lambda opened: history(opened, 10, 20, 30)), write(_guest), snapshot)
    counts = {table: rows(made.path, f"SELECT count(*) FROM {table}")[0][0] for table in snapshots.LEFT_OUT}
    assert {table: count for table, count in counts.items() if count} == {
        "positioning_device_location": 1,
        "positioning_room_span": 1,
    }
    assert rows(made.path, "SELECT solved_ms FROM positioning_device_location") == [(30,)]
    assert rows(made.path, "SELECT name FROM room") == [("Kitchen",)]
    assert rows(made.path, "SELECT count(*) > 0 FROM configuration_change_value") == [(1,)]
    # A restore gives no new thing the id of an older one, so the counters are here, also the one of the guests.
    assert rows(made.path, "SELECT seq FROM sqlite_sequence WHERE name = 'guest_stay'") == [(1,)]
    restore.check_file(made.path)
    assert files(tmp_path / snapshots.FOLDER) == [made.path.name]


def test_the_tables_that_a_snapshot_leaves_out_are_the_ones_in_the_script() -> None:
    text = SCHEMA.read_text(encoding="utf-8").partition(
        "A snapshot does not have the rows of these tables, and only this list names them:"
    )[2]
    named = set(re.findall(r"`(\w+)`", text.partition("When the engine restores a snapshot")[0]))
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(SCHEMA.read_text(encoding="utf-8"))
        guests = {table for table in tables_of(db) if table.startswith("guest_stay")}
    assert set(snapshots.LEFT_OUT) == (named - {"guest_stay"}) | guests


def test_a_snapshot_waits_for_no_writer_and_sees_one_moment(tmp_path) -> None:
    async def _both(database: Database) -> list[tuple]:
        made, _ = await asyncio.gather(
            database.snapshot("made_up_act"), database.act("made_up_act", PERSON, rename("Cooking"))
        )
        return rows(made.path, "SELECT r.name, count(a.id) FROM room r, configuration_act a")

    # The name and the acts belong together, whichever of the two came first.
    assert run(tmp_path, act(house), _both) in ([("Kitchen", 1)], [("Cooking", 2)])


# -- when, and how long ---------------------------------------------------------------------------------------------------


def test_the_daily_snapshot_comes_only_after_a_change_to_the_setup(tmp_path) -> None:
    clock = Clock()

    def _next_day(database: Database) -> Awaitable[Any]:
        clock.now_ms += DAY
        return database.snapshot_once_a_day()

    async def _body(database: Database) -> None:
        assert (await database.snapshot_once_a_day()).reason == "daily"
        await database.act("made_up_act", PERSON, house)
        assert await database.snapshot_once_a_day() is None, "the newest one is not a day old"
        assert await _next_day(database) is not None
        await database.write(lambda opened: history(opened, 10, 20))
        await database.write(lambda opened: opened.db.execute("UPDATE identifier_address SET last_heard_ms = 20"))
        assert await _next_day(database) is None, "only the history and an address changed"
        await database.write(lambda opened: add(opened, "calibration_sender", id=1))
        assert await _next_day(database) is not None, "the calibration changed with no act"

    run(tmp_path, _body, clock=clock)


def empty_files(folder: Path, *made: tuple[float, str], size: int = 10) -> None:
    """Files with the names of snapshots, by their age in days."""
    folder.mkdir(exist_ok=True)
    for age, reason in made:
        snapshots.snapshot_path(folder, reason, NOON - int(age * DAY)).write_bytes(b"x" * size)


def ages(folder: Path) -> list[float]:
    return [round((NOON - one.created_ms) / DAY, 2) for one in snapshots.snapshots_in(folder)]


def test_the_engine_keeps_seven_days_four_weeks_and_three_others(tmp_path) -> None:
    empty_files(tmp_path, *((age, "daily") for age in range(40)), *((0.1 + n / 100, "room_merge") for n in range(5)))
    (tmp_path / "padspan-20270101-000000-000-daily.db.part").write_bytes(b"unfinished")
    (tmp_path / "another file.db").write_bytes(b"")
    snapshots.delete_old_snapshots(tmp_path, NOON, free_bytes=lambda folder: 10**12)
    kept = ages(tmp_path)
    assert kept[:10] == [0, 0.1, 0.11, 0.12, 1, 2, 3, 4, 5, 6]
    weeks = [(NOON - int(age * DAY)) // (7 * DAY) for age in kept[10:]]
    assert len(weeks) == len(set(weeks)) and 2 <= len(weeks) <= 3 and max(kept) < 28
    assert (tmp_path / "another file.db").exists() and not list(tmp_path.glob("*.part"))


def test_the_size_limits_delete_the_oldest_first_and_never_the_newest(tmp_path) -> None:
    empty_files(tmp_path, *((age, "daily") for age in range(5)), size=100)
    # Three files of 100 bytes are below a tenth of 2600 + 500 bytes.
    snapshots.delete_old_snapshots(tmp_path, NOON, free_bytes=lambda folder: 2600)
    assert ages(tmp_path) == [0, 1, 2]
    snapshots.delete_old_snapshots(tmp_path, NOON, free_bytes=lambda folder: 0)
    assert ages(tmp_path) == [0]


def test_an_old_snapshot_stays_when_it_is_the_only_one(tmp_path) -> None:
    empty_files(tmp_path, (400, "daily"))
    assert snapshots.delete_old_snapshots(tmp_path, NOON) == []
    with pytest.raises(ValueError, match="a word in lower case"):
        snapshots.snapshot_path(tmp_path, "Room merge", NOON)


# -- the check at the start -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "table, lost", [("room_corner", []), ("room", ["the things that only the history references"])]
)
def test_a_damaged_file_gets_the_newest_snapshot_and_keeps_its_history(tmp_path, table, lost) -> None:
    run(
        tmp_path,
        act(house),
        write(lambda opened: history(opened, 10)),
        snapshot,
        write(lambda opened: history(opened, 20, 30)),
    )
    damage(tmp_path, table)

    async def _body(database: Database) -> dict:
        assert await read("SELECT name FROM room")(database) == [("Kitchen",)]
        assert await read("SELECT reported_ms FROM positioning_signal_strength")(database) == [(10,), (20,), (30,)]
        return database.info()["restored"]

    restored = run(tmp_path, _body)
    assert restored["lost"] == lost and restored["damaged"].startswith("padspan.db.bad-")
    assert files(tmp_path) == ["padspan.db", "padspan.db.bad-<time>", "snapshots"]
    # The next start finds a whole file.
    assert run(tmp_path, lambda database: asyncio.sleep(0, database.restored)) is None


def test_a_damaged_history_costs_only_its_own_part(tmp_path) -> None:
    run(
        tmp_path,
        act(house),
        write(lambda opened: history(opened, 10)),
        snapshot,
        write(lambda opened: history(opened, 20)),
    )
    damage(tmp_path, "positioning_signal_strength")
    found = run(
        tmp_path,
        lambda database: asyncio.sleep(0, database.restored.lost),
    )
    assert found == ["the reports"]
    assert rows(tmp_path / "padspan.db", "SELECT solved_ms FROM positioning_device_location") == [(10,), (20,)]


def test_a_file_that_nothing_can_read_gets_the_snapshot_with_higher_counters(tmp_path) -> None:
    run(tmp_path, act(house), snapshot)
    (tmp_path / "padspan.db").write_bytes(b"zeros" * 1000)
    new = run(tmp_path, act(lambda opened: add(opened, "room", floor_id=1, name="Pantry")))
    assert new == 1 + restore.COUNTER_STEP + 1


def test_a_damaged_snapshot_is_skipped_and_a_missing_file_gets_one(tmp_path) -> None:
    clock = Clock()
    older = run(tmp_path, act(house), snapshot, clock=clock)
    newer = run(tmp_path, act(rename("Cooking")), snapshot, clock=clock)
    newer.path.write_bytes(newer.path.read_bytes()[:20000])
    (tmp_path / "padspan.db").unlink()
    assert run(tmp_path, read("SELECT name FROM room")) == [("Kitchen",)]
    assert older.path.exists()


def test_without_a_good_snapshot_no_file_moves(tmp_path) -> None:
    made = run(tmp_path, act(house), snapshot)
    made.path.write_bytes(b"damaged too")
    damage(tmp_path, "room")
    before = (tmp_path / "padspan.db").read_bytes()
    with pytest.raises(DatabaseRefused, match="is damaged, and no snapshot can replace it"):
        run(tmp_path)
    assert (tmp_path / "padspan.db").read_bytes() == before
    assert files(tmp_path) in (["padspan.db", "snapshots"], ["padspan.db", "padspan.db.part", "snapshots"])


def test_a_file_of_a_newer_padspan_is_not_damaged_and_no_snapshot_replaces_it(tmp_path) -> None:
    run(tmp_path, act(house), snapshot)
    with closing(connect(tmp_path / "padspan.db")) as db:
        database_file.set_identity(db, database_file.SCHEMA_VERSION + 1)
    with pytest.raises(DatabaseRefused, match="a newer PadSpan HA wrote the database"):
        run(tmp_path)
    assert files(tmp_path) == ["padspan.db", "snapshots"]


def test_the_check_deletes_no_log_beside_a_damaged_file(tmp_path) -> None:
    """A killed engine leaves a log with the newest commits. The check then reads a damaged file and keeps the log."""
    run(tmp_path, act(house))
    path = tmp_path / "padspan.db"
    code = (
        "import os, sys; sys.path.insert(0, sys.argv[1]); import conftest; from pathlib import Path;"
        "from padspan_engine.storage.connection import connect; db = connect(Path(sys.argv[2]));"
        "db.execute(\"INSERT INTO author (author_type) VALUES ('ai')\"); os._exit(9)"
    )
    assert (
        subprocess.run(
            [sys.executable, "-c", code, str(Path(__file__).parent), str(path)], timeout=60, check=False
        ).returncode
        == 9
    )
    log = path.with_name("padspan.db-wal").read_bytes()
    assert log
    content = path.read_bytes()
    path.write_bytes(content[:4096] + b"\xff" * (len(content) - 4096))
    assert restore.damage_of(path) is not None
    assert path.with_name("padspan.db-wal").read_bytes() == log
    moved = restore.move_away(path, 7)
    assert moved.with_name(moved.name + "-wal").read_bytes() == log


def test_a_stop_between_the_two_renames_loses_no_setup(tmp_path) -> None:
    """The process ends after the damaged file got its new name and before the new file got its own."""
    run(tmp_path, act(house), snapshot)
    damage(tmp_path, "room")
    code = (
        "import os, sys; sys.path.insert(0, sys.argv[1]); import conftest; from pathlib import Path;"
        "from padspan_engine.storage import database_file, restore; folder = Path(sys.argv[2]);"
        "database_file.finish_part = lambda *_: os._exit(9);"
        "restore.check_at_start(folder / 'padspan.db', folder / 'snapshots', 7)"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(Path(__file__).parent), str(tmp_path)],
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 9, done.stderr
    assert not (tmp_path / "padspan.db").exists()
    assert run(tmp_path, read("SELECT name FROM room")) == [("Kitchen",)]


# -- a restore that a person chooses ------------------------------------------------------------------------------------------


def test_a_restore_gives_the_setup_back_and_keeps_the_present_history(tmp_path) -> None:
    async def _body(database: Database) -> None:
        await database.act("made_up_act", PERSON, house)
        await database.write(lambda opened: history(opened, 10))
        made = await database.snapshot("made_up_act")

        def _later(opened: Write) -> None:
            rename("Cooking")(opened)
            add(opened, "room", id=2, floor_id=1, name="Pantry")
            add(opened, "device", id=3, name="Wallet")
            opened.db.execute("UPDATE scanner SET feed_source_id = 'other' WHERE id = 1")
            add(opened, "scanner", id=8, feed_type="espresense", feed_source_id="r1")
            add(opened, "scanner", id=9, feed_type="espresense", feed_source_id="r9")

        await database.act("made_up_act", PERSON, _later)
        await database.write(lambda opened: history(opened, 20, room=2, scanner=8))
        await database.write(lambda opened: history(opened, 30, room=2, scanner=9))
        await database.write(
            lambda opened: add(opened, "positioning_device_location", device_id=3, solved_ms=5, room_id=1)
        )
        assert await database.restore(made.path) == []
        # The setup is the one of the snapshot. The later room has a history, so it is there and retired.
        assert await read("SELECT id, name, retired_ms IS NULL FROM room")(database) == [
            (1, "Kitchen", 1),
            (2, "Pantry", 0),
        ]
        assert await read("SELECT solved_ms, room_id FROM positioning_device_location")(database) == [
            (10, 1),
            (20, 2),
            (30, 2),
        ]
        # The scanner 8 had the source of the scanner 1, and only the scanner 9 was new.
        assert await read("SELECT reported_ms, scanner_id FROM positioning_signal_strength")(database) == [
            (10, 1),
            (20, 1),
            (30, 9),
        ]
        assert await read("SELECT id, retired_ms IS NULL FROM scanner")(database) == [(1, 1), (9, 0)]
        # The wallet is not in the snapshot, so its history is not copied, and no new thing gets its id.
        assert await database.act("made_up_act", PERSON, lambda opened: add(opened, "device", name="Bag")) == 4
        assert [one.reason for one in snapshots.snapshots_in(database.snapshot_folder)] == [
            "before_restore",
            "made_up_act",
        ]

    run(tmp_path, _body)
    assert files(tmp_path) == ["padspan.db", "snapshots"]


def test_a_restore_keeps_the_guests_of_today(tmp_path) -> None:
    def _stays(opened: Write) -> None:
        add(opened, "device", id=2, guest_tag=1)
        add(opened, "guest_stay", id=1, device_id=2, name="Deleted guest", start_ms=5)

    def _later(opened: Write) -> None:
        opened.db.execute("DELETE FROM guest_stay")
        opened.db.execute("UPDATE device SET guest_tag = 0 WHERE id = 2")
        add(opened, "device", id=5, guest_tag=1)
        add(opened, "device", id=6)
        add(opened, "guest_stay", id=2, device_id=5, name="Running guest", start_ms=7)
        add(opened, "guest_stay", id=3, device_id=6, name="Former guest", start_ms=7, end_ms=9, end_reason="user")
        add(opened, "room", id=4, name="Guest room")
        span = add(
            opened, "guest_stay_room_span", guest_stay_id=2, room_id=4, start_ms=7, end_ms=8, start_reason="arrival"
        )
        add(opened, "guest_stay_notification", guest_stay_room_span_id=span, notification_type="arrival")
        add(opened, "guest_stay_off_limits_room", guest_stay_id=2, room_id=1)

    async def _body(database: Database) -> None:
        await database.act("made_up_act", PERSON, house)
        await database.act("made_up_act", PERSON, _stays)
        made = await database.snapshot("made_up_act")
        await database.act("made_up_act", PERSON, _later)
        assert await database.restore(made.path) == []
        assert await read("SELECT name, device_id FROM guest_stay")(database) == [
            ("Running guest", 5),
            ("Former guest", None),
        ]
        assert await read("SELECT id, guest_tag FROM device ORDER BY id")(database) == [(1, 0), (2, 0), (5, 1)]
        assert await read("SELECT room_id, notification_type FROM guest_stay_room_span JOIN guest_stay_notification")(
            database
        ) == [(4, "arrival")]
        assert await read("SELECT count(*) FROM guest_stay_off_limits_room")(database) == [(1,)]

    run(tmp_path, _body)


def test_a_restore_changes_no_vacation_mode_that_runs_and_no_light_that_padspan_controls(tmp_path) -> None:
    def _before(opened: Write) -> None:
        add(opened, "entity", id=1, home_assistant_entity_id="light.one", vacation_evening_light=1)
        add(opened, "entity", id=2, home_assistant_entity_id="light.two")
        add(opened, "configuration_general", configuration_key="vacation_made_up_key", value=1)
        add(opened, "configuration_general", configuration_key="made_up_key", value=1)

    def _later(opened: Write) -> None:
        opened.db.execute("UPDATE entity SET vacation_evening_light = 1 - vacation_evening_light")
        add(opened, "entity", id=3, home_assistant_entity_id="light.three", vacation_evening_light=1)
        add(opened, "entity", id=4, home_assistant_entity_id="light.four")
        opened.db.execute("UPDATE configuration_general SET value = 2")
        add(opened, "light_wled", id=1, mac_address=ADDRESS, wled_sync_controls=0)
        add(opened, "light_wled_original_sync", light_wled_id=1, sync_configuration='{"made": "up"}')

    async def _body(database: Database) -> None:
        await database.act("made_up_act", PERSON, _before)
        made = await database.snapshot("made_up_act")
        await database.act("made_up_act", PERSON, _later)
        assert await database.restore(made.path) == []
        assert await read("SELECT id, vacation_evening_light FROM entity")(database) == [(1, 0), (2, 1), (3, 1)]
        assert await read("SELECT configuration_key, value FROM configuration_general")(database) == [
            ("made_up_key", 1),
            ("vacation_made_up_key", 2),
        ]
        assert await read("SELECT light_wled_id, sync_configuration FROM light_wled_original_sync")(database) == [
            (1, '{"made": "up"}')
        ]

    run(tmp_path, _body)


def test_a_file_that_somebody_changed_is_refused_and_the_database_goes_on(tmp_path) -> None:
    async def _body(database: Database) -> None:
        await database.act("made_up_act", PERSON, house)
        made = await database.snapshot("made_up_act")
        with closing(connect(made.path)) as db:
            db.execute("CREATE TRIGGER made_up AFTER UPDATE ON room BEGIN DELETE FROM floor; END")
        with pytest.raises(DatabaseRefused, match="differs from PadSpan's schema, such as in made_up"):
            await database.restore(made.path)
        await database.act("made_up_act", PERSON, rename("Cooking"))
        assert await read("SELECT name FROM room")(database) == [("Cooking",)]

    run(tmp_path, _body)


def test_a_read_during_a_restore_waits_and_sees_the_new_file(tmp_path) -> None:
    async def _body(database: Database) -> None:
        await database.act("made_up_act", PERSON, house)
        made = await database.snapshot("made_up_act")
        await database.act("made_up_act", PERSON, rename("Cooking"))
        database.add_row("UPDATE identifier_address SET last_heard_ms = ? WHERE id = 1", (77,))
        restoring = asyncio.ensure_future(database.restore(made.path))
        while database._readable.is_set():
            await asyncio.sleep(0)
        assert await read("SELECT name FROM room")(database) == [("Kitchen",)]
        assert await restoring == []

    run(tmp_path, _body)


def test_an_upgrade_creates_a_snapshot_before_it_and_after_it(tmp_path, monkeypatch) -> None:
    run(tmp_path, act(house))
    newer = database_file.SCHEMA_VERSION + 1
    monkeypatch.setattr(database_file, "SCHEMA_VERSION", newer)
    monkeypatch.setitem(migrations.STEPS, newer - 1, lambda db: db.execute("ALTER TABLE room ADD COLUMN made_up TEXT"))
    monkeypatch.setitem(migrations.migrate.__kwdefaults__, "newest", newer)
    monkeypatch.setattr(database_file.schema_version, "__defaults__", (newer,))
    run(tmp_path, read("SELECT made_up FROM room"))
    found = {
        one.reason: rows(one.path, "PRAGMA user_version")[0][0]
        for one in snapshots.snapshots_in(tmp_path / snapshots.FOLDER)
    }
    assert found == {"before_upgrade": newer - 1, "after_upgrade": newer}
