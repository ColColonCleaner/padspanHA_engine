# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A reading's age comes from the clocks of the newest batch, also when that batch holds no record.

The bridge sends a batch at each ingest window (contract/messages.py, Batch).
The first two cases read the feed itself. The last case runs the engine's
process with a solve each second.
"""
from __future__ import annotations

import time

import pytest

from padspan_engine import bluetooth_live, live_snapshot
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract.frames import Kind
from padspan_engine.contract.messages import PATH_CALLBACK, Batch
from padspan_engine.ingest import Ingest
from padspan_engine.storage import db, stored
from tests.engine.test_process_poll import PHONE, _polls, _raw, _start_polls
from tests.engine.test_process_streams import Loop, _run

TAG, HALL = "02:00:00:5A:5A:01", "0A:00:00:5A:5A:11"
NOW, WALL = 5_000.0, 1_790_000_000.0
CONTENT = {"name": "Example Tag", "manufacturer_data": {"65535": "0a0b"}, "service_data": {}, "service_uuids": [], "connectable": False}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


@pytest.fixture
def ingest(database, tmp_path) -> Ingest:
    return Ingest(bluetooth_live.BluetoothLive(Engine(database=database, data_dir=tmp_path / "data")))


def _age(ingest: Ingest) -> float:
    """The age of the one reading in the feed's snapshot. The read sets no clock."""
    (ad,) = ingest.live.get_snapshot()["advertisements"]
    assert (ad["address"], ad["source"]) == (TAG, HALL)
    return ad["age_s"]


def test_a_batch_with_no_record_moves_the_feeds_clocks_and_the_age_of_a_reading(ingest) -> None:
    ingest.apply(Batch(now=NOW, wall=WALL, records=[[PATH_CALLBACK, TAG, HALL, -61, NOW - 0.5, CONTENT]]))
    assert _age(ingest) == pytest.approx(0.5)
    ingest.apply(Batch(now=NOW + 3.0, wall=WALL + 3.0))
    assert _age(ingest) == pytest.approx(3.5)
    assert (bluetooth_live.time.monotonic(), bluetooth_live.time.time()) == (NOW + 3.0, WALL + 3.0)


def test_the_age_of_a_reading_stays_the_same_between_two_reads_with_no_batch_between_them(ingest) -> None:
    ingest.apply(Batch(now=NOW, wall=WALL, records=[[PATH_CALLBACK, TAG, HALL, -61, NOW - 0.5, CONTENT]]))
    first = _age(ingest)
    time.sleep(0.05)                                                # this machine's clocks move, and the bridge's do not
    assert _age(ingest) == first == pytest.approx(0.5)


def test_a_solve_after_batches_with_no_record_takes_the_age_that_the_newest_batch_gives(database, tmp_path) -> None:
    taken: list[dict] = []

    async def steps(loop: Loop) -> None:
        await loop.init()
        held = loop.process.engine.data[DOMAIN]
        real = held[live_snapshot.DATA_SOURCE]

        async def source(engine) -> dict:
            taken.append(await real(engine))
            return taken[-1]
        held[live_snapshot.DATA_SOURCE] = source
        await _start_polls(loop, init=False)                        # one reading, 0.5s old at the first batch
        await loop.until(lambda: len(_polls(loop)) >= 1)
        for later in (1.5, 3.0):
            loop.put(Kind.BATCH, Batch(now=100.0 + later, wall=1_790_000_000.0 + 100.0 + later))
        await loop.until(lambda: len(_polls(loop)) >= 2)

    loop = _run(tmp_path, database, steps)
    ages = [[ad["age_s"] for ad in snap["ble"]["advertisements"] if ad["address"] == PHONE] for snap in taken[:2]]
    assert ages == [[pytest.approx(0.5)], [pytest.approx(3.5)]]
    # The solver's result of each poll holds the same ages.
    heard = [[(source["rssi"], source["age_s"]) for device, row in payload["result"].items() if not device.startswith("__")
              for source in row["sources"]] for payload in _polls(loop)[:2]]
    assert heard == [[(-60, 0.5)], [(-60, 3.5)]]
    assert loop.process.counts["batches"] == 3 and loop.process.counts["bad_payloads"] == 0


def test_a_batch_with_no_content_starts_no_solve_and_the_mark_of_a_lists_read_starts_one(database, tmp_path) -> None:
    """A batch of a quiet window can be the bridge's first batch. A solve of an empty feed takes each device as gone,
    so the first solve waits for a record, an MQTT message, or the mark of a whole read of the receivers' lists."""
    async def steps(loop: Loop) -> None:
        await loop.init()
        await loop.process.engine.data[DOMAIN][DATA_SETTINGS].async_set(presence_poll_interval_s=1)
        _raw(loop, Kind.INPUT, {"kind": "receivers", "data": {"receivers": [], "callbacks": True, "per_address": False}})
        loop.put(Kind.BATCH, Batch(now=99.0, wall=WALL))
        await loop.until(lambda: loop.process.counts["batches"] == 1)
        assert loop.process.info()["polls"]["waits_for_batch"] is True and _polls(loop) == []
        loop.put(Kind.BATCH, Batch(now=99.1, wall=WALL + 0.1, lists_read=[]))
        await loop.until(lambda: len(_polls(loop)) >= 1)
        assert loop.process.info()["polls"]["waits_for_batch"] is False

    loop = _run(tmp_path, database, steps)
    assert loop.process.counts["batches"] == 2 and loop.process.counts["bad_payloads"] == 0
