# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The Traceback history's three commands of the engine's side (ws_traceback.py): `traceback_get`,
`traceback_objects` and `insights_get`.

Each case is new: the legacy build held no Python test that called one of the three handlers. Its tests of the
store's reads are in tests/engine/test_traceback_store.py, and tests/test_request_sizes.py holds the legacy schema
of `traceback_get`, which stays with the bridge. A case runs the command through `commands.run` on the real store
on a database file, so each read runs in a worker thread. Every frame here is made up.
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from padspan_engine import commands
from padspan_engine.const import DATA_TRACEBACK, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.storage import db
from padspan_engine.traceback_store import TracebackStore

GET, OBJECTS, INSIGHTS = "padspan_ha/traceback_get", "padspan_ha/traceback_objects", "padspan_ha/insights_get"
PHONE, TAG = "ble:02:00:00:5A:5A:51", "ble:02:00:00:5A:5A:52"
NO_RANGE = {"start": 0, "end": 0, "count": 0}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    connection.close()


async def _house(database, tmp_path) -> tuple[Engine, list[float]]:
    """An engine with the Traceback store and five frames in its table, 10 s apart, the last one 10 s ago. The phone
    is in each frame, and the tag in the last two."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    store = engine.data.setdefault(DOMAIN, {})[DATA_TRACEBACK] = TracebackStore(engine)
    start = time.time() - 50
    times = [start + 10 * i for i in range(5)]
    frames = []
    for i, ts in enumerate(times):
        objects = [{"k": PHONE, "r": "Kitchen" if i < 3 else "Hall", "n": "Example phone", "t": "phone"}]
        if i >= 3:
            objects.append({"k": TAG, "r": "Den", "n": "Example tag", "t": "ibeacon"})
        frames.append({"ts": ts, "o": objects})
    store._append_sync(frames)
    return engine, times


async def _result(engine, name, data=None):
    reply = await commands.run(engine, name, data or {})
    assert reply.ok, f"{name} sent no result; error={reply.code}: {reply.error}"
    return reply.result


async def test_a_replay_gets_its_window_thinned_with_the_count_before_and_the_range(database, tmp_path):
    engine, times = await _house(database, tmp_path)
    whole = {"start": times[0], "end": times[-1], "count": 5}
    # No window: the last five minutes. No largest count: the legacy schema's default of 4,000.
    got = await _result(engine, GET)
    assert [f["ts"] for f in got["frames"]] == times and (got["matched"], got["range"]) == (5, whole)
    # A window, thinned evenly: its first and its last frame stay, and `matched` says how many it held.
    got = await _result(engine, GET, {"start_ts": times[1], "end_ts": times[4], "max_frames": 2})
    assert [f["ts"] for f in got["frames"]] == [times[1], times[4]] and (got["matched"], got["range"]) == (4, whole)
    # One device: its frames alone, each with that device alone.
    got = await _result(engine, GET, {"obj_key": TAG})
    assert [(f["ts"], [o["k"] for o in f["o"]]) for f in got["frames"]] == [(times[3], [TAG]), (times[4], [TAG])]
    assert got["matched"] == 2


async def test_the_devices_of_the_history_come_newest_first_with_the_range(database, tmp_path):
    engine, times = await _house(database, tmp_path)
    got = await _result(engine, OBJECTS)
    # Both devices are in the last frame, and the frame names the tag after the phone, so the tag is the newest.
    assert got == {"objects": [{"key": TAG, "name": "Example tag", "kind": "ibeacon"},
                               {"key": PHONE, "name": "Example phone", "kind": "phone"}],
                   "range": {"start": times[0], "end": times[-1], "count": 5}}


async def test_insights_read_each_frame_of_the_asked_days_in_the_homes_time_zone(database, tmp_path):
    engine, _times = await _house(database, tmp_path)
    got = await _result(engine, INSIGHTS)
    assert sorted(got) == ["days", "dwell", "entries", "objects", "occupancy"]
    assert got["objects"] == {PHONE: "Example phone", TAG: "Example tag"}
    # The window and the zone that the store gets: the last `days` days to now, and the home's zone from the bridge.
    asked: list[tuple] = []

    async def _dwell(start_ts, end_ts, tz_name):
        asked.append((round(end_ts - start_ts), abs(end_ts - time.time()) < 5, tz_name))
        return {"days": []}
    engine.data[DOMAIN][DATA_TRACEBACK] = SimpleNamespace(async_dwell=_dwell)
    assert await _result(engine, INSIGHTS) == {"days": []}
    engine.home["time_zone"] = "Europe/Berlin"
    await _result(engine, INSIGHTS, {"days": 2})
    assert asked == [(7 * 86400, True, "UTC"), (2 * 86400, True, "Europe/Berlin")]


async def test_with_no_store_each_command_gives_its_empty_answer(database, tmp_path):
    engine = Engine(database=database, data_dir=tmp_path / "data")
    assert await _result(engine, GET, {"start_ts": 1.0}) == {"frames": [], "range": NO_RANGE}
    assert await _result(engine, OBJECTS) == {"objects": [], "range": NO_RANGE}
    assert await _result(engine, INSIGHTS) == {"objects": {}, "days": [], "dwell": {}, "entries": {}, "occupancy": {}}
