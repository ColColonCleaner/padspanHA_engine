# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The store of the daily location checks keeps its document in the engine's database and reads the home's local time
from the engine's clock (location_truth_store.py).

The legacy tests of this store stay in the legacy suite, because each one needs a module that has not moved. These
cases cover the two places where the module touched Home Assistant: its `Store`, and the local time of a day.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from padspan_engine import clock
from padspan_engine import location_truth as LT
from padspan_engine import location_truth_store as LTS
from padspan_engine.const import DATA_LOCATION_TRUTH, DOMAIN, LOCATION_TRUTH_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.storage import db
from padspan_engine.storage.stored import Store

# 2026-07-01 23:30:00 UTC. In Berlin that is 01:30 of the next day.
LATE = 1_782_948_600.0
ROW = {"n": 4, "floor": 4, "room_n": 4, "room": 3}


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.setattr(clock, "DEFAULT_TIME_ZONE", clock.UTC)
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    connection.close()


def test_the_time_of_the_cases_is_what_the_comment_says() -> None:
    assert clock.utc_from_timestamp(LATE).isoformat() == "2026-07-01T23:30:00+00:00"


def test_the_store_loads_once_keeps_only_rows_that_are_rows_and_saves_in_the_engines_database(engine) -> None:
    source = LT.SOURCES[0]

    async def run() -> tuple:
        await Store(engine.database, LOCATION_TRUTH_STORE_KEY).async_save(
            {"days": {"2026-06-30": {source: ROW, "no source": ROW}, "not a day": {source: ROW}, "2026-06-29": {source: {"n": -1}}}})
        first = await LTS.async_get_store(engine)
        second = await LTS.async_get_store(engine)
        first.data = {"days": {**first.days, "2026-07-01": {source: ROW}}}
        await first.store.async_save(first.data)
        return first, second, await Store(engine.database, LOCATION_TRUTH_STORE_KEY).async_load()

    first, second, saved = asyncio.run(run())
    assert second is first and engine.data[DOMAIN][DATA_LOCATION_TRUTH] is first
    assert sorted(first.days) == ["2026-06-30", "2026-07-01"] and list(first.days["2026-06-30"]) == [source]
    assert saved == {"days": first.days}


def test_a_day_and_the_hour_of_the_daily_check_follow_the_homes_time_zone(engine, monkeypatch) -> None:
    monkeypatch.setattr(LTS, "_now", lambda: LATE)
    store = LTS.LocationTruthStore(engine)
    # On UTC it is 23:30 of 1 July: past 03:30, so the check of that day is due until it is made.
    assert (LTS.today(), store.due()) == ("2026-07-01", True)
    store.made = "2026-07-01"
    assert store.due() is False
    # In Berlin the same moment is 01:30 of 2 July: a new day, and before the hour of the check.
    assert clock.set_time_zone("Europe/Berlin")
    assert (LTS.today(), store.due()) == ("2026-07-02", False)


def test_the_watch_waits_after_a_start_and_never_raises_into_the_poll(engine) -> None:
    coord = SimpleNamespace(engine=engine)
    LTS.watch(coord)
    state = engine.data[DOMAIN][LTS.DATA_WATCH]
    assert "busy" not in state and engine.background_tasks == set(), "the first look after a start began a check"
    LTS.watch(SimpleNamespace())                                # a solver with no engine: counted, and no raise
