# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Ignore device removes every place an ignored device holds, in the engine (ignored_strip.py, T0389).

The first three cases came from the legacy file tests/test_ignored_strip.py, which gave the strip stand-ins for the
model, the plans and the calibration points, and replaced the legacy backup function. A case here keeps those
stand-ins. The backup is the engine's request to the bridge, so a case answers it with the bridge's stand-in and
reads what the strip asked. Each other case is new, and its docstring says so.
"""
from __future__ import annotations

import asyncio
import io
import queue
from types import SimpleNamespace

import pytest

from padspan_engine import codec, start
from padspan_engine import ignored_strip as S
from padspan_engine import quiet_errors as Q
from padspan_engine.const import CALIBRATION_STORE_KEY, DATA_CALIBRATION, DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import CONTRACT_VERSION, frames, messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.maps_store import MapsStore
from padspan_engine.process import EXIT_OK, EngineProcess
from padspan_engine.storage import db, stored

WAIT_S = 20.0


class _Model:
    def __init__(self, pins):
        self.pins = dict(pins)

    def beacon_positions_m(self):
        return dict(self.pins)

    async def async_remove_beacon_position_m(self, key):
        self.pins.pop(key, None)


class _Maps:
    def __init__(self, maps):
        self.data = {"maps": maps}
        self.saves = 0
        self.store = SimpleNamespace(async_save=self._save)

    async def async_remove_beacons(self, matches):
        return await MapsStore.async_remove_beacons(self, matches)

    async def _save(self, data):
        self.saves += 1


class _Cal:
    def __init__(self, points):
        self.data = {"points": points}

    async def async_delete_points(self, ids):
        before = len(self.data["points"])
        self.data["points"] = [p for p in self.data["points"] if p["id"] not in ids]
        return before - len(self.data["points"])


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _house():
    model = _Model({"ble:D0:AF:5A:5A:5A:15": {"x_m": 1}, "ble:50:A4:5A:5A:5A:05": {"x_m": 2}})
    maps = _Maps([
        {"id": "m1", "beacons": [{"key": "ble:D0:AF:5A:5A:5A:15"}, {"key": "ble:D2:B2:5A:5A:5A:18"}, {"key": "ble:50:A4:5A:5A:5A:05"}]},
        {"id": "m2", "beacons": [{"key": "ble:D2:B5:5A:5A:5A:1B"}]},
    ])
    cal = _Cal([
        {"id": "p1", "device_id": "ble:D0:AF:5A:5A:5A:15"},
        {"id": "p2", "label": "d0:af:5a:5a:5a:15"},
        {"id": "p3", "device_id": "ble:50:A4:5A:5A:5A:05"},
        {"id": "p4", "device_id": "D2:B2:5A:5A:5A:18"},
    ])
    return model, maps, cal


def _engine(database, tmp_path, model, maps, cal, backup: bool = True, ignored=None) -> Engine:
    """An engine with the three stand-ins, a bridge that makes a backup or makes none, and the ignored keys in the
    settings."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {DATA_MODEL: model, DATA_MAPS: maps, DATA_CALIBRATION: cal,
                           DATA_SETTINGS: SimpleNamespace(data={"excluded_objects": list(ignored or [])})}
    engine.bridge.handler = lambda kind, data: (messages.Result(ok=True, result="backup-1") if backup
                                                else messages.Result(ok=False, error="the bridge made no backup"))
    return engine


def _backups(engine: Engine) -> list[dict]:
    return [request.data for request in engine.bridge.asked if request.type == "auto_backup"]


async def test_each_place_of_each_ignored_key_goes_and_the_rest_stays(database, tmp_path) -> None:
    model, maps, cal = _house()
    engine = _engine(database, tmp_path, model, maps, cal)
    out = await S.async_strip_ignored(engine, ["D0:AF:5A:5A:5A:15", "ble:D2:B2:5A:5A:5A:18"])
    assert out == {"pins": 1, "plan_beacons": 2, "points": 3}
    assert list(model.pins) == ["ble:50:A4:5A:5A:5A:05"]
    assert [b["key"] for b in maps.data["maps"][0]["beacons"]] == ["ble:50:A4:5A:5A:5A:05"]
    assert [p["id"] for p in cal.data["points"]] == ["p3"]
    assert maps.saves == 1
    # The backup of the calibration points is one request to the bridge, before the points go.
    asked = _backups(engine)
    assert len(asked) == 1 and asked[0]["store_keys"] == [CALIBRATION_STORE_KEY]
    assert asked[0]["note"] == "Before an ignored device's calibration points were removed"


async def test_with_no_backup_the_points_stay_and_the_pins_still_go(database, tmp_path) -> None:
    model, maps, cal = _house()
    engine = _engine(database, tmp_path, model, maps, cal, backup=False)
    out = await S.async_strip_ignored(engine, ["D0:AF:5A:5A:5A:15"])
    assert out == {"pins": 1, "plan_beacons": 1, "points": 0}
    assert len(cal.data["points"]) == 4


async def test_a_second_run_removes_nothing_and_saves_nothing(database, tmp_path) -> None:
    model, maps, cal = _house()
    engine = _engine(database, tmp_path, model, maps, cal)
    await S.async_strip_ignored(engine, ["D0:AF:5A:5A:5A:15"])
    saves, asked = maps.saves, len(_backups(engine))
    out = await S.async_strip_ignored(engine, ["D0:AF:5A:5A:5A:15"])
    assert out == {"pins": 0, "plan_beacons": 0, "points": 0} and maps.saves == saves
    assert len(_backups(engine)) == asked, "no point is left to remove, so no backup is asked"


async def test_the_starts_strip_takes_the_ignored_keys_from_the_settings(database, tmp_path) -> None:
    """New: the legacy setup read the list `excluded_objects` and ran the strip after its stores. The engine's
    start has that step as `strip_ignored`. With no ignored key it changes nothing and asks the bridge for nothing."""
    model, maps, cal = _house()
    engine = _engine(database, tmp_path, model, maps, cal, ignored=["ble:D0:AF:5A:5A:5A:15"])
    assert await start.strip_ignored(engine) == {"pins": 1, "plan_beacons": 1, "points": 2}
    assert [p["id"] for p in cal.data["points"]] == ["p3", "p4"]
    quiet = _engine(database, tmp_path, *_house())
    assert await start.strip_ignored(quiet) == {"pins": 0, "plan_beacons": 0, "points": 0}
    assert _backups(quiet) == []


async def test_a_strip_that_fails_at_the_start_is_counted_and_costs_the_start_nothing(database, tmp_path) -> None:
    """New: a fault of the strip gives None and one count of the quiet error site, as the legacy setup's block did."""
    model, maps, cal = _house()

    async def _fails(key):
        raise RuntimeError("a made-up fault of the model")

    model.async_remove_beacon_position_m = _fails
    engine = _engine(database, tmp_path, model, maps, cal, ignored=["ble:D0:AF:5A:5A:5A:15"])
    assert await start.strip_ignored(engine) is None
    assert Q.COUNTS["setup:strip_ignored"] == 1


def test_the_process_runs_the_strip_once_after_the_engines_start(database, tmp_path, monkeypatch) -> None:
    """New: the strip is a task of the process, never a part of the start: the removal of calibration points waits
    for the bridge's backup, and that answer comes through the frame loop. The process runs it once, with its own
    engine, and holds no task after its stop."""
    seen: list[Engine] = []

    async def _counted(engine: Engine):
        seen.append(engine)
        return {"pins": 0, "plan_beacons": 0, "points": 0}

    monkeypatch.setattr(start, "strip_ignored", _counted)

    async def main() -> EngineProcess:
        pieces: queue.Queue = queue.Queue()
        process = EngineProcess(pieces.get, io.BytesIO(), heartbeat_s=60.0, database=database, data_dir=tmp_path / "data")
        running = asyncio.create_task(process.run())
        init = messages.Init(config_dir=str(tmp_path / "config"), data_dir=str(tmp_path / "data"), contract_version=CONTRACT_VERSION)
        pieces.put(frames.encode(Frame(Kind.INIT, 0, 0, codec.dumps(messages.to_dict(init)))))
        for _ in range(int(WAIT_S / 0.02)):
            if seen:
                break
            await asyncio.sleep(0.02)
        assert process.started is not None and process._after_start_task is not None
        # A second INIT starts nothing again.
        pieces.put(frames.encode(Frame(Kind.INIT, 0, 0, codec.dumps(messages.to_dict(init)))))
        await asyncio.sleep(0.2)
        pieces.put(b"")                                       # the end of stdin
        assert await asyncio.wait_for(running, WAIT_S) == EXIT_OK
        return process

    process = asyncio.run(main())
    assert seen == [process.engine], "the strip ran once, with the process's engine"
    assert process._after_start_task is None
