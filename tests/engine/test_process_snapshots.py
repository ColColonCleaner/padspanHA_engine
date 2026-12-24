# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's process writes a snapshot of its database after an import and at its timer (process.py)."""
from __future__ import annotations

import asyncio
import io
import queue
from pathlib import Path

import pytest

from padspan_engine import codec
from padspan_engine.const import CAPTURE_STORE_KEY
from padspan_engine.contract import CONTRACT_VERSION, frames, messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.process import EXIT_OK, EngineProcess
from padspan_engine.storage import db, snapshots, stored

WAIT_S = 20.0
LOOK_S = 0.2


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def _until(what, timeout_s: float = WAIT_S):
    """The first true value of `what()`, which the loop gets time to make."""
    for _ in range(int(timeout_s / 0.05)):
        found = what()
        if found:
            return found
        await asyncio.sleep(0.05)
    raise AssertionError("the process did not get there in time")


async def _run(tmp_path: Path, database, config: Path, steps) -> EngineProcess:
    """A real frame loop with a short timer: INIT, the test's steps, then the end of stdin."""
    pieces: queue.Queue = queue.Queue()
    process = EngineProcess(pieces.get, io.BytesIO(), heartbeat_s=60.0, database=database, data_dir=tmp_path / "data",
                            snapshot_s=LOOK_S)
    running = asyncio.create_task(process.run())
    init = messages.Init(config_dir=str(config), data_dir=str(tmp_path / "data"), contract_version=CONTRACT_VERSION)
    pieces.put(frames.encode(Frame(Kind.INIT, 0, 0, codec.dumps(messages.to_dict(init)))))
    await _until(lambda: process.started is not None)
    try:
        await steps(process)
    finally:
        pieces.put(b"")                                             # the end of stdin
        assert await asyncio.wait_for(running, WAIT_S) == EXIT_OK
    return process


def test_the_timer_writes_a_snapshot_when_the_database_changed_and_none_when_it_did_not(database, tmp_path) -> None:
    folder = tmp_path / "data" / snapshots.FOLDER
    (tmp_path / "config" / ".storage").mkdir(parents=True)

    async def steps(process: EngineProcess) -> None:
        # No legacy data, so no snapshot for an import. The first look of the timer writes one: before the first
        # snapshot of a run, the database counts as changed.
        first = await _until(lambda: snapshots.list_snapshots(folder))
        assert [snapshot.reason for snapshot in first] == ["auto"]
        assert process._snapshots().told() == {"last": first[0].name, "failed": None, "changed": False}
        # Five looks of the timer with no write: no snapshot more.
        await asyncio.sleep(LOOK_S * 5)
        assert snapshots.list_snapshots(folder) == first
        # A write, and the next look writes a snapshot.
        await stored.Store(database, CAPTURE_STORE_KEY).async_save({"sessions": []})
        both = await _until(lambda: len(snapshots.list_snapshots(folder)) == 2 and snapshots.list_snapshots(folder))
        assert [snapshot.reason for snapshot in both] == ["auto", "auto"] and both[1] == first[0]

    process = asyncio.run(_run(tmp_path, database, tmp_path / "config", steps))
    assert process._snapshot_task is None, "the timer's task outlived the process"


def test_an_import_of_legacy_data_gets_a_snapshot_at_once(database, synthetic_config, tmp_path) -> None:
    folder = tmp_path / "data" / snapshots.FOLDER

    async def steps(process: EngineProcess) -> None:
        assert process.storage["imported"], "the made-up config folder gave nothing to import"
        found = await _until(lambda: [s for s in snapshots.list_snapshots(folder) if s.reason == "import"])
        # The snapshot holds the imported data: its copy of the database has the record of the imports.
        copy = tmp_path / "copy.db"
        snapshots.restore_to(found[0].path, copy)
        restored = db.open_database(copy)
        try:
            names = {row[0] for row in restored.execute("SELECT name FROM imports")}
        finally:
            restored.close()
        assert set(process.storage["imported"]) <= names

    asyncio.run(_run(tmp_path, database, synthetic_config, steps))
