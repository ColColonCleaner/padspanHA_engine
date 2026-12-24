# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The Forensics store on the engine's database, its sampler in the engine's process, and its gate (forensics_store.py).

The legacy tests of the store give it a stand-in for Home Assistant's Store. These cases use the real database: what
one store saved, a second store loads; the engine's start makes the store and writes nothing; the engine's stop saves
the sessions that wait for the save interval; the process runs the sampler at its interval and stops it with the
engine; a sample records what the feed holds; and the recording gate reads the bridge's answer in the input
`features`.
"""
from __future__ import annotations

import asyncio
import io
import queue
from pathlib import Path

import pytest

from padspan_engine import codec, forensics_store as F, licence, start
from padspan_engine import quiet_errors as Q
from padspan_engine.const import DATA_FORENSICS, DATA_SETTINGS, DOMAIN, FORENSICS_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.contract import CONTRACT_VERSION, frames, messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.process import EXIT_OK, EngineProcess
from padspan_engine.storage import db, stored

WAIT_S = 20.0
SAMPLE_S = 0.1
DEVICE = "02:00:00:5A:5A:01"
RECEIVER = "02:00:00:5A:5A:F1"


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    (tmp_path / "config" / ".storage").mkdir(parents=True)
    yield Engine(database=connection, data_dir=tmp_path / "data", config_dir=tmp_path / "config")
    stored.Store.waiting.clear()
    connection.close()


def _batch(address: str = DEVICE) -> messages.Batch:
    return messages.Batch(now=100.0, wall=1_790_000_000.0, records=[
        [messages.PATH_CALLBACK, address, RECEIVER, -61, 99.5,
         {"name": "Example tag", "manufacturer_data": {"65535": "0102"}, "service_data": {}, "service_uuids": [],
          "connectable": False}]])


def _recording_on(engine: Engine, answer: dict | None = None) -> None:
    """Forensics on, in live mode, with the bridge's answer that allows the add-on."""
    settings = engine.data[DOMAIN][DATA_SETTINGS].data
    settings["forensics_enabled"], settings["data_mode"] = True, "live"
    licence.take_input(engine, answer if answer is not None else {"tier": "free", "addons": ["forensics"]})


async def _rows(engine: Engine):
    return await stored.Store(engine.database, FORENSICS_STORE_KEY).async_load()


# ── The store on the database ───────────────────────────────────────────────


async def test_a_save_is_there_for_a_new_store_on_the_same_database(engine) -> None:
    first = F.ForensicsStore(engine)
    await first.async_load()
    assert first.addrs == {}
    assert first.record_sightings([{"address": DEVICE, "rssi": -58, "source": "office_receiver", "name": "Example tag",
                                    "age_s": 2}], now=1_790_000_000) == 1
    assert await first.async_save_if_due(force=True) is True
    assert list((await _rows(engine))["addrs"]) == [DEVICE], "the rows are under the store's legacy name"
    second = F.ForensicsStore(engine)
    await second.async_load()
    assert second.addrs == {DEVICE: {"name": "Example tag", "sessions": [[1_790_000_000, 1_790_000_000, -58, ["office_receiver"]]]}}
    assert second.query(1_789_999_000, 1_790_001_000)[0]["address"] == DEVICE


async def test_a_clear_is_there_for_a_new_store_on_the_same_database(engine) -> None:
    first = F.ForensicsStore(engine)
    await first.async_load()
    first.record_sightings([{"address": DEVICE, "rssi": -58, "source": "office_receiver", "age_s": 2}], now=1_790_000_000)
    await first.async_save_if_due(force=True)
    assert await first.async_clear() == 1
    second = F.ForensicsStore(engine)
    await second.async_load()
    assert second.addrs == {}


async def test_a_save_that_is_not_due_writes_nothing(engine) -> None:
    store = F.ForensicsStore(engine)
    await store.async_load()
    store.record_sightings([{"address": DEVICE, "rssi": -58, "source": "office_receiver", "age_s": 2}])
    assert await store.async_save_if_due() is False          # the load counts as the last save
    assert await _rows(engine) is None


# ── The start and the stop ──────────────────────────────────────────────────


async def test_the_start_makes_the_store_with_what_the_database_holds_and_writes_nothing(engine) -> None:
    # A first start writes the stores of a new install. The second start is the one under test.
    await start.start(engine)
    saved = engine.data[DOMAIN].pop(DATA_FORENSICS)
    saved.record_sightings([{"address": DEVICE, "rssi": -58, "source": "office_receiver", "age_s": 2}], now=1_790_000_000)
    await saved.async_save_if_due(force=True)

    def stamps() -> list:
        return engine.database.execute("SELECT name, updated_at FROM json_rows ORDER BY name").fetchall()

    before = stamps()
    assert FORENSICS_STORE_KEY in {name for name, _ in before}
    engine.data.pop(DOMAIN)
    started = await start.start(engine)
    assert "forensics" in started.ready and "forensics" not in started.failed
    store = engine.data[DOMAIN][DATA_FORENSICS]
    assert isinstance(store, F.ForensicsStore) and store is not saved and list(store.addrs) == [DEVICE]
    assert stamps() == before, "a start with no change saved a store"


async def test_the_engines_stop_saves_the_sessions_that_wait_for_the_save_interval(engine) -> None:
    await start.start(engine)
    store = engine.data[DOMAIN][DATA_FORENSICS]
    store.record_sightings([{"address": DEVICE, "rssi": -58, "source": "office_receiver", "age_s": 2}])
    assert await store.async_save_if_due() is False and await _rows(engine) is None
    await start.stop(engine)
    again = F.ForensicsStore(engine)
    await again.async_load()
    assert list(again.addrs) == [DEVICE] and store._dirty is False


async def test_a_save_that_fails_at_the_stop_costs_the_other_stops_nothing(engine, monkeypatch) -> None:
    await start.start(engine)
    store = engine.data[DOMAIN][DATA_FORENSICS]
    store.record_sightings([{"address": DEVICE, "rssi": -58, "source": "office_receiver", "age_s": 2}])

    async def _broken(_data) -> None:
        raise OSError("a made-up fault")

    monkeypatch.setattr(store.store, "async_save", _broken)
    before = Q.COUNTS["setup:stop_forensics"]
    tb_flushed = []
    monkeypatch.setattr(engine.data[DOMAIN]["traceback"], "async_flush", lambda: tb_flushed.append(1) or asyncio.sleep(0))
    await start.stop(engine)
    assert Q.COUNTS["setup:stop_forensics"] == before + 1 and tb_flushed == [1]


# ── One sample ──────────────────────────────────────────────────────────────


async def test_a_sample_records_what_the_feed_holds_while_recording_is_allowed(engine) -> None:
    started = await start.start(engine)
    started.ingest.apply(_batch())
    _recording_on(engine)
    await F._tick(engine)
    store = engine.data[DOMAIN][DATA_FORENSICS]
    assert list(store.addrs) == [DEVICE] and store.addrs[DEVICE]["sessions"][0][2] == -61 and store._dirty


async def test_a_sample_records_nothing_without_the_bridges_answer(engine) -> None:
    started = await start.start(engine)
    started.ingest.apply(_batch())
    _recording_on(engine)
    engine.data[DOMAIN].pop(licence.FEATURES)
    await F._tick(engine)
    assert engine.data[DOMAIN][DATA_FORENSICS].addrs == {}


async def test_a_sample_prunes_old_sessions_also_while_recording_is_off(engine) -> None:
    await start.start(engine)
    store = engine.data[DOMAIN][DATA_FORENSICS]
    store.addrs = {DEVICE: {"name": "", "sessions": [[1_000, 1_000, -60, []]]}}
    store._last_save_ts = 0.0                                 # the save is due
    await F._tick(engine)
    assert store.addrs == {} and await _rows(engine) == {"addrs": {}}


async def test_a_sample_with_no_store_does_nothing(engine) -> None:
    before = Q.COUNTS["forensics_store:tick"]
    await F._tick(engine)
    assert DOMAIN not in engine.data and Q.COUNTS["forensics_store:tick"] == before


async def test_a_sample_with_no_feed_records_nothing_and_notes_no_error(engine) -> None:
    store = F.ForensicsStore(engine)
    await store.async_load()
    engine.data[DOMAIN] = {DATA_FORENSICS: store,
                           DATA_SETTINGS: type("Settings", (), {"data": {"forensics_enabled": True, "data_mode": "live"}})()}
    licence.take_input(engine, {"tier": "free", "addons": ["forensics"]})
    before = Q.COUNTS["forensics_store:tick"]
    await F._tick(engine)
    assert store.addrs == {} and Q.COUNTS["forensics_store:tick"] == before


# ── The recording gate reads the bridge's answer ────────────────────────────


@pytest.mark.parametrize("answer, records", [
    (None, False),                                            # no answer yet: the engine runs at the tier free
    ({"tier": "free", "addons": []}, False),
    ({"tier": "free", "addons": ["forensics"]}, True),
    ({"tier": "free", "addons": ["insights"]}, False),        # the bridge's answer names forensics when insights holds it
    ({"tier": "pro", "addons": []}, False),                   # the bridge's answer names each add-on for the tier pro
])
def test_the_recording_gate_gives_what_the_bridges_answer_names(engine, answer, records) -> None:
    engine.data[DOMAIN] = {DATA_SETTINGS: type("Settings", (), {"data": {"forensics_enabled": True, "data_mode": "live"}})()}
    if answer is not None:
        licence.take_input(engine, answer)
    assert F._recording_enabled(engine) is records


# ── The sampler in the engine's process ─────────────────────────────────────


async def _until(what, timeout_s: float = WAIT_S):
    for _ in range(int(timeout_s / 0.02)):
        found = what()
        if found:
            return found
        await asyncio.sleep(0.02)
    raise AssertionError("the process did not get there in time")


async def _run(tmp_path: Path, database, steps) -> EngineProcess:
    """A real frame loop with a short sampler interval: INIT, the test's steps, then the end of stdin."""
    pieces: queue.Queue = queue.Queue()
    process = EngineProcess(pieces.get, io.BytesIO(), heartbeat_s=60.0, database=database, data_dir=tmp_path / "data",
                            forensics_s=SAMPLE_S)
    running = asyncio.create_task(process.run())
    init = messages.Init(config_dir=str(tmp_path / "config"), data_dir=str(tmp_path / "data"), contract_version=CONTRACT_VERSION)
    pieces.put(frames.encode(Frame(Kind.INIT, 0, 0, codec.dumps(messages.to_dict(init)))))
    await _until(lambda: process.started is not None)
    try:
        await steps(process, pieces)
    finally:
        pieces.put(b"")                                       # the end of stdin
        assert await asyncio.wait_for(running, WAIT_S) == EXIT_OK
    return process


def test_the_process_runs_the_sampler_at_its_interval_and_stops_it_with_the_engine(engine, tmp_path, monkeypatch) -> None:
    times: list[float] = []

    async def _counted(seen: Engine) -> None:
        assert seen is process_holder[0].engine
        times.append(asyncio.get_running_loop().time())

    monkeypatch.setattr(F, "_tick", _counted)
    process_holder: list[EngineProcess] = []

    async def steps(process: EngineProcess, _pieces) -> None:
        process_holder.append(process)
        assert process._forensics_task is not None and process._forensics_s == SAMPLE_S
        await _until(lambda: len(times) >= 4)

    async def main() -> EngineProcess:
        process = await _run(tmp_path, engine.database, steps)
        count = len(times)
        await asyncio.sleep(SAMPLE_S * 4)
        assert len(times) == count, "the sampler ran after the engine stopped"
        return process

    process = asyncio.run(main())
    assert process._forensics_task is None
    gaps = [later - earlier for earlier, later in zip(times, times[1:])]
    assert all(gap >= SAMPLE_S * 0.9 for gap in gaps), gaps


def test_the_process_starts_no_sampler_when_the_start_made_no_store(engine, tmp_path, monkeypatch) -> None:
    async def _broken(_self) -> None:
        raise ValueError("a made-up fault")

    monkeypatch.setattr(F.ForensicsStore, "async_load", _broken)

    async def steps(process: EngineProcess, _pieces) -> None:
        assert "forensics" in process.started.failed and process._forensics_task is None

    asyncio.run(_run(tmp_path, engine.database, steps))


def test_a_batch_reaches_the_store_through_the_sampler_and_the_stop_saves_it(engine, tmp_path) -> None:
    async def steps(process: EngineProcess, pieces) -> None:
        _recording_on(process.engine)
        pieces.put(frames.encode(Frame(Kind.BATCH, 0, 0, codec.dumps(messages.to_dict(_batch())))))
        store = process.engine.data[DOMAIN][DATA_FORENSICS]
        await _until(lambda: DEVICE in store.addrs)
        assert await _rows(process.engine) is None            # the save interval has not passed

    asyncio.run(_run(tmp_path, engine.database, steps))
    again = F.ForensicsStore(engine)
    asyncio.run(again.async_load())
    assert list(again.addrs) == [DEVICE]
