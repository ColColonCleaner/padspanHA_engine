# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The live snapshot as a screen gets it (snapshot_builder.screen_copy).

The function is the body of the legacy read `padspan_ha/live_snapshot`: a copy of the shared build with each overlay
of that read. Each case here is new. It runs the function on a real engine, with the engine's database, the real
Lost and Found store and a build that stands in the cache where the engine's build puts it. The solver is a stand-in
that holds what the function reads of it.
"""
from __future__ import annotations

import copy
import time
from types import SimpleNamespace

import pytest

from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DATA_LOST_AND_FOUND, DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.lost_and_found_store import LostAndFoundStore
from padspan_engine.receiver_beacons import receiver_beacon_key
from padspan_engine.storage import db, stored
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE

KEYS = "ble:02:00:00:5A:5A:61"
CAR = "ble:02:00:00:5A:5A:62"
PASSER_BY = "ble:02:00:00:5A:5A:63"
RECEIVER = "02:00:00:5A:5A:6F"
BEACON = receiver_beacon_key(RECEIVER)


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _build() -> dict:
    """A build of three devices and one receiver's own beacon. The keys were heard 10s ago in the Office. The car
    and the passer-by were heard 20 minutes ago in the Garage, which is past the away timeout of 5 minutes."""
    return {
        "objects": {
            "list": [
                {"key": KEYS, "kind": "ble", "address": KEYS[4:], "user_label": "Example keys", "room": "Office", "age_s": 10},
                {"key": CAR, "kind": "ble", "address": CAR[4:], "user_label": "Example car", "room": "Garage", "age_s": 1200,
                 "padspan_id": "ps_car"},
                {"key": PASSER_BY, "kind": "ble", "address": PASSER_BY[4:], "room": "Garage", "age_s": 1200},
                {"key": receiver_beacon_key(RECEIVER), "kind": "ibeacon", "receiver_beacon_of": RECEIVER, "room": "Hall",
                 "age_s": 3, "identified": True},
            ],
            "summary": {"total": 4, "unidentified": 1},
        },
        "ble": {"radios": []},
    }


async def _engine(database, tmp_path, *, build: dict | None = None, solver=None, **settings) -> tuple[Engine, dict]:
    engine = Engine(database=database, data_dir=tmp_path / "data")
    build = _build() if build is None else build
    lost = LostAndFoundStore(engine)
    await lost.async_load()
    engine.data[DOMAIN] = {
        DATA_SETTINGS: SimpleNamespace(data={"telemetry_enabled": True, **settings}),
        DATA_LOST_AND_FOUND: lost,
        _DATA_SNAPSHOT_CACHE: (time.monotonic(), build),
    }
    if solver is not None:
        engine.data[DOMAIN]["presence_coordinator"] = solver
    return engine, build


def _solver(**more) -> SimpleNamespace:
    return SimpleNamespace(**{"data": {}, "suspended": False, "_suspend_permanent": False, "_suspend_until": 0.0,
                              "update_interval": None, **more})


def _by_key(snap: dict) -> dict[str, dict]:
    return {o["key"]: o for o in snap["objects"]["list"]}


async def test_the_copy_changes_nothing_of_the_shared_build(database, tmp_path):
    engine, build = await _engine(database, tmp_path, solver=_solver(data={KEYS: {"x_m": 2.5, "y_m": 1.0, "room": "Den"}}))
    before = copy.deepcopy(build)
    snap = await SB.screen_copy(engine)
    assert build == before, "the shared build changed, and the solver's next poll reads it"
    assert snap is not build and snap["objects"]["list"][0] is not build["objects"]["list"][0]


async def test_the_solvers_place_and_room_lie_over_the_builds(database, tmp_path):
    """Each of the merged fields that the solver holds for a device, and no field with the value None."""
    solver = _solver(data={KEYS: {"x_m": 2.5, "y_m": 1.0, "floor_id": "main", "room": "Den", "room_confidence": 0.9,
                                  "outside": None, "_pinned": True, "anchor_drift_m": 0.4, "name": "not merged"}})
    engine, _build_ = await _engine(database, tmp_path, solver=solver)
    keys = _by_key(await SB.screen_copy(engine))[KEYS]
    assert (keys["x_m"], keys["y_m"], keys["floor_id"], keys["room"], keys["room_confidence"]) == (2.5, 1.0, "main", "Den", 0.9)
    assert keys["_pinned"] is True and keys["anchor_drift_m"] == 0.4
    assert "outside" not in keys and "name" not in keys


async def test_a_device_past_the_away_timeout_has_no_room_and_its_last_room_goes_to_lost_and_found(database, tmp_path):
    engine, _build_ = await _engine(database, tmp_path)
    snap = await SB.screen_copy(engine)
    car, keys, passer_by = (_by_key(snap)[k] for k in (CAR, KEYS, PASSER_BY))
    assert (car["room"], car["last_room"], car["away"]) == ("", "Garage", True)
    assert keys["room"] == "Office" and "away" not in keys and "last_room" not in keys
    assert (passer_by["room"], passer_by["last_room"], passer_by["away"]) == ("", "Garage", True)
    records = engine.data[DOMAIN][DATA_LOST_AND_FOUND].get_all()
    # A stranger that nobody named or follows is nobody's lost item: only the car has a record.
    assert set(records) == {CAR}
    assert (records[CAR]["room"], records[CAR]["label"], records[CAR]["padspan_id"]) == ("Garage", "Example car", "ps_car")
    # The map of each room's tags is present tense: the Garage lists nobody. The legacy read made the map before it
    # set each receiver's own beacon aside, so the map holds that beacon in its room.
    assert snap["room_tag_map"] == {"Office": [KEYS], "Hall": [BEACON]} and snap["room_tag_map_live"] == snap["room_tag_map"]


async def test_a_followed_device_with_no_label_gets_its_record_too(database, tmp_path):
    engine, _build_ = await _engine(database, tmp_path, followed_addrs=[PASSER_BY[4:].lower()])
    await SB.screen_copy(engine)
    assert set(engine.data[DOMAIN][DATA_LOST_AND_FOUND].get_all()) == {CAR, PASSER_BY}


async def test_a_longer_away_timeout_keeps_the_room(database, tmp_path):
    engine, _build_ = await _engine(database, tmp_path, away_timeout_m=30)
    snap = await SB.screen_copy(engine)
    assert _by_key(snap)[CAR]["room"] == "Garage" and "away" not in _by_key(snap)[CAR]
    assert engine.data[DOMAIN][DATA_LOST_AND_FOUND].get_all() == {}
    assert snap["room_tag_map"] == {"Office": [KEYS], "Garage": [CAR, PASSER_BY], "Hall": [BEACON]}


async def test_the_room_hold_shows_the_room_before_a_short_gap_and_counts_each_hold_once(database, tmp_path):
    build = _build()
    build["objects"]["list"][0]["room"] = ""                     # back from a short gap: no room confirmed yet
    asked: list[tuple[str, float]] = []

    def held_room(key: str, hold_s: float) -> str:
        asked.append((key, hold_s))
        return "Office" if key == KEYS else ""

    engine, _build_ = await _engine(database, tmp_path, build=build, solver=_solver(held_room=held_room), hold_last_room_s=30)
    keys = _by_key(await SB.screen_copy(engine))[KEYS]
    assert (keys["room"], keys["room_held"]) == ("Office", True)
    # An away device is never held, so the function asks for the keys alone.
    assert asked == [(KEYS, 30.0)]
    await SB.screen_copy(engine)
    assert engine.counts.get("room_hold_used") == 1, "a hold counts once, not once for each copy"


async def test_the_room_hold_is_off_by_default(database, tmp_path):
    build = _build()
    build["objects"]["list"][0]["room"] = ""
    engine, _build_ = await _engine(database, tmp_path, build=build, solver=_solver(held_room=lambda _k, _s: "Office"))
    keys = _by_key(await SB.screen_copy(engine))[KEYS]
    assert keys["room"] == "" and "room_held" not in keys and "room_hold_used" not in engine.counts


async def test_the_copy_says_that_no_calibration_store_is_there(database, tmp_path):
    engine, _build_ = await _engine(database, tmp_path)
    assert (await SB.screen_copy(engine))["calibration_status"] == {
        "total_points": 0, "store_initialized": False, "knn_active": False, "knn_positioned_objects": 0,
        "spatial_positioned_objects": 0}


async def test_the_copy_carries_the_suspend_state_and_a_failed_poll(database, tmp_path):
    engine, _build_ = await _engine(database, tmp_path, solver=_solver())
    snap = await SB.screen_copy(engine)
    assert snap["suspended"] is False and "suspend_remaining_s" not in snap and "positioning_failed" not in snap

    solver = engine.data[DOMAIN]["presence_coordinator"]
    solver.suspended, solver._suspend_until, solver.last_update_success = True, time.monotonic() + 90, False
    snap = await SB.screen_copy(engine)
    assert snap["suspended"] is True and 88 <= snap["suspend_remaining_s"] <= 90 and snap["positioning_failed"] is True
    solver._suspend_permanent = True
    assert (await SB.screen_copy(engine))["suspend_remaining_s"] == 0


async def test_a_receivers_own_beacon_leaves_the_device_list(database, tmp_path):
    engine, build = await _engine(database, tmp_path)
    objects = (await SB.screen_copy(engine))["objects"]
    assert [o["key"] for o in objects["list"]] == [KEYS, CAR, PASSER_BY]
    assert [o["receiver_beacon_of"] for o in objects["receiver_beacons"]] == [RECEIVER]
    assert objects["summary"] == {"total": 3, "unidentified": 1}
    assert build["objects"]["summary"] == {"total": 4, "unidentified": 1} and len(build["objects"]["list"]) == 4


async def test_the_prune_of_the_strangers_waits_for_the_label_stores_and_runs_once(database, tmp_path):
    """The legacy rule: once for each start, and only after the label stores loaded, because a labelled tag would
    look like a stranger with no label store."""
    engine, _build_ = await _engine(database, tmp_path)
    lost = engine.data[DOMAIN][DATA_LOST_AND_FOUND]
    lost.records[PASSER_BY] = {"room": "Garage", "ts": 1.0}      # a record of a version that recorded strangers
    await SB.screen_copy(engine)
    assert PASSER_BY in lost.get_all() and SB._LF_PRUNED not in engine.data[DOMAIN]

    from padspan_engine.const import DATA_DEVICE_REGISTRY, DATA_OBJECTS
    from padspan_engine.device_registry import DeviceRegistry
    from padspan_engine.object_store import ObjectStore

    labels, registry = ObjectStore(engine), DeviceRegistry(engine)
    await labels.async_load()
    await registry.async_load()
    engine.data[DOMAIN].update({DATA_OBJECTS: labels, DATA_DEVICE_REGISTRY: registry})
    await SB.screen_copy(engine)
    assert set(lost.get_all()) == {CAR} and engine.data[DOMAIN][SB._LF_PRUNED] is True
    assert engine.counts.get("lost_and_found_pruned") == 1
    lost.records[PASSER_BY] = {"room": "Garage", "ts": 1.0}
    await SB.screen_copy(engine)
    assert PASSER_BY in lost.get_all(), "the prune ran a second time in one start"
