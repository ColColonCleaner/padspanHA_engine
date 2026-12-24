# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""An engine store's place in the database: the four methods that a legacy store class calls, and the engine's context."""
from __future__ import annotations

import asyncio
import threading

import pytest

from padspan_engine.context import Engine
from padspan_engine.storage import db, stored
from padspan_engine.storage.stored import Store

GUESTS = "padspan_ha.guests"
POINTS = "padspan_ha.calibration"


@pytest.fixture
def conn(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def test_a_store_that_was_never_written_loads_as_none_and_a_save_comes_back_equal(conn) -> None:
    store = Store(conn, POINTS)
    assert await store.async_load() is None
    data = {"points": [{"id": "p1", "room": "Hall"}, {"id": "p2", "room": "Kitchen"}], "model": {"n": 2}}
    await store.async_save(data)
    assert await Store(conn, POINTS).async_load() == data
    assert conn.execute("SELECT COUNT(*) FROM calibration_points").fetchone() == (2,)


async def test_a_name_that_is_no_engine_store_is_refused(conn) -> None:
    with pytest.raises(KeyError, match="padspan_ha.licence is no engine-owned store"):
        Store(conn, "padspan_ha.licence")


async def test_a_delayed_save_writes_what_its_function_returns_at_the_save_and_a_second_call_starts_the_wait_again(conn) -> None:
    store = Store(conn, GUESTS)
    data = {"tags": {}, "n": 1}
    store.async_delay_save(lambda: data, 0.05)
    store.async_delay_save(lambda: data, 0.05)
    data["n"] = 2
    assert await Store(conn, GUESTS).async_load() is None and store in Store.waiting
    await asyncio.sleep(0.15)
    assert await Store(conn, GUESTS).async_load() == {"tags": {}, "n": 2} and store not in Store.waiting


async def test_a_save_now_cancels_a_delayed_save(conn) -> None:
    store = Store(conn, GUESTS)
    store.async_delay_save(lambda: {"old": True}, 0.05)
    await store.async_save({"new": True})
    await asyncio.sleep(0.12)
    assert await store.async_load() == {"new": True}


async def test_flush_all_writes_each_delayed_save_that_waits(conn) -> None:
    guests, points = Store(conn, GUESTS), Store(conn, POINTS)
    guests.async_delay_save(lambda: {"tags": {}}, 60)
    points.async_delay_save(lambda: {"points": []}, 60)
    assert stored.flush_all() == 2 and stored.flush_all() == 0
    assert await guests.async_load() == {"tags": {}} and await points.async_load() == {"points": []}


def test_with_no_loop_a_delayed_save_waits_for_flush(conn) -> None:
    store = Store(conn, GUESTS)
    store.async_delay_save(lambda: {"tags": {}}, 0)
    assert store.flush() is True and store.flush() is False
    assert asyncio.run(store.async_load()) == {"tags": {}}


async def test_a_removed_store_loads_as_none_and_takes_its_rows_with_it(conn) -> None:
    store = Store(conn, POINTS)
    await store.async_save({"points": [{"id": "p1"}], "model": {}})
    store.async_delay_save(lambda: {"points": [{"id": "late"}]}, 60)
    await store.async_remove()
    assert await store.async_load() is None and stored.flush_all() == 0
    assert conn.execute("SELECT COUNT(*) FROM calibration_points").fetchone() == (0,)


async def test_the_settings_store_goes_through_the_same_four_methods(conn) -> None:
    store = Store(conn, "padspan_ha.settings")
    await store.async_save({"presence_poll_interval_s": 5, "cpu_mode": "shared"})
    assert await store.async_load() == {"presence_poll_interval_s": 5, "cpu_mode": "shared"}
    await store.async_remove()
    # No row in the two settings tables is a store that nobody wrote, as with each other store.
    assert await store.async_load() is None


@pytest.mark.parametrize(("key", "data"), [
    (POINTS, {"points": [{"id": "p1"}], "model": {}}),                # a store of tables
    ("padspan_ha.capture", {"sessions": []}),                         # a store of one row
    ("padspan_ha.settings", {"presence_poll_interval_s": 5}),         # the settings store
])
async def test_a_store_says_whether_it_was_written_without_a_read_of_its_data(conn, monkeypatch, key, data) -> None:
    store = Store(conn, key)
    assert await store.async_written() is False
    await store.async_save(data)

    def _no_read(connection):
        raise AssertionError("the check read the store's data")

    monkeypatch.setattr(store._mapper, "read", _no_read)
    assert await store.async_written() is True and await Store(conn, key).async_written() is True
    await store.async_remove()
    assert await store.async_written() is False


async def test_data_that_a_store_cannot_use_loads_as_none(conn) -> None:
    store = Store(conn, GUESTS)
    await store.async_save(["a list"])
    assert await stored.async_load_readable(store, lambda d: isinstance(d, dict)) is None
    assert await stored.async_load_readable(store, lambda d: isinstance(d, list)) == ["a list"]
    assert await stored.async_load_readable(Store(conn, POINTS), lambda d: False) is None


async def test_the_engines_worker_runs_a_function_off_the_loop_and_a_task_runs_on_it(conn, tmp_path) -> None:
    engine = Engine(database=conn, data_dir=tmp_path / "data")
    here = threading.get_ident()
    assert await engine.run_in_worker(lambda a, b: (threading.get_ident() != here, a + b), 2, 3) == (True, 5)
    done = []

    async def _work() -> None:
        done.append(threading.get_ident() == here)

    await engine.create_task(_work())
    assert done == [True] and engine.data == {} and engine.config_dir is None
