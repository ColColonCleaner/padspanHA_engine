# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Unit tests for padspan_engine.lost_and_found_store (gap #10
of the best-in-class roadmap, docs/BEST_IN_CLASS_ROADMAP.md).

The one property that matters: this store NEVER evicts a record on its own
(no age prune, no count cap) — that is the whole reason it exists instead
of reusing movement_store.py's MovementStore, which has both.
"""
from __future__ import annotations

import copy
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DATA_DEVICE_REGISTRY, DATA_LOST_AND_FOUND, DATA_OBJECTS, DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.lost_and_found_store import LostAndFoundStore
from padspan_engine.storage import db, stored
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE


def _make_store() -> LostAndFoundStore:
    store = LostAndFoundStore.__new__(LostAndFoundStore)
    store.engine = MagicMock()
    store.store = AsyncMock()
    store.store.async_load = AsyncMock(return_value=None)
    store.store.async_save = AsyncMock()
    store.store.async_delay_save = MagicMock()
    store.records = {}
    return store


@pytest.mark.asyncio
async def test_record_stores_room_and_a_timestamp():
    store = _make_store()
    await store.record("ble:AA", "Kitchen")
    rec = store.get_all()["ble:AA"]
    assert rec["room"] == "Kitchen"
    assert isinstance(rec["ts"], float) and rec["ts"] > 0


@pytest.mark.asyncio
async def test_record_persists_to_the_backing_store_coalesced_not_inline():
    store = _make_store()
    await store.record("ble:AA", "Kitchen")
    store.store.async_delay_save.assert_called_once()
    assert store.store.async_delay_save.call_args[0][0]() is store.records
    store.store.async_save.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_same_room_again_is_not_a_new_record_and_writes_nothing():
    """ws_live_snapshot sees every away object on every poll (a fresh copy
    of the shared snapshot each time). Re-recording the same room rewrote the
    whole file per object per poll, and live_snapshot never answered."""
    store = _make_store()
    await store.record("ble:AA", "Kitchen", label="Keys")
    ts = store.get_all()["ble:AA"]["ts"]
    store.store.async_delay_save.reset_mock()
    for _ in range(50):
        await store.record("ble:AA", "Kitchen", label="Keys")
    store.store.async_delay_save.assert_not_called()
    assert store.get_all()["ble:AA"]["ts"] == ts, "an unchanged room keeps its time"
    await store.record("ble:AA", "Garage", label="Keys")
    store.store.async_delay_save.assert_called_once()


@pytest.mark.asyncio
async def test_a_new_confirmation_overwrites_the_old_one_not_appends():
    store = _make_store()
    await store.record("ble:AA", "Kitchen")
    await store.record("ble:AA", "Garage")
    assert store.get_all()["ble:AA"]["room"] == "Garage"
    assert len(store.get_all()) == 1


@pytest.mark.asyncio
async def test_label_and_padspan_id_are_optional(tmp_path=None):
    store = _make_store()
    await store.record("ble:AA", "Kitchen")
    assert "label" not in store.get_all()["ble:AA"]
    assert "padspan_id" not in store.get_all()["ble:AA"]
    await store.record("ble:BB", "Garage", label="Keys", padspan_id="p1")
    rec = store.get_all()["ble:BB"]
    assert rec["label"] == "Keys" and rec["padspan_id"] == "p1"


@pytest.mark.asyncio
async def test_an_empty_key_or_room_is_a_no_op():
    store = _make_store()
    await store.record("", "Kitchen")
    await store.record("ble:AA", "")
    assert store.get_all() == {}
    store.store.async_save.assert_not_awaited()
    store.store.async_delay_save.assert_not_called()


@pytest.mark.asyncio
async def test_records_are_never_pruned_by_age_or_count():
    """The defining property: unlike MovementStore, nothing here ever
    evicts a record on its own — only explicit forget() does."""
    store = _make_store()
    for i in range(2000):
        await store.record(f"ble:{i}", "Kitchen")
    assert len(store.get_all()) == 2000


@pytest.mark.asyncio
async def test_forget_is_the_only_way_a_record_disappears():
    store = _make_store()
    await store.record("ble:AA", "Kitchen")
    await store.forget("ble:AA")
    assert "ble:AA" not in store.get_all()


@pytest.mark.asyncio
async def test_forgetting_an_unknown_key_does_not_error_or_save():
    store = _make_store()
    store.store.async_save.reset_mock()
    await store.forget("ble:never-existed")
    store.store.async_save.assert_not_awaited()


@pytest.mark.asyncio
async def test_async_load_reads_a_dict_from_the_backing_store():
    store = _make_store()
    store.store.async_load = AsyncMock(return_value={"ble:AA": {"room": "Kitchen", "ts": 1.0}})
    result = await store.async_load()
    assert result == {"ble:AA": {"room": "Kitchen", "ts": 1.0}}
    assert store.records == result


@pytest.mark.asyncio
async def test_async_load_tolerates_corrupt_or_missing_data():
    store = _make_store()
    store.store.async_load = AsyncMock(return_value=["not", "a", "dict"])
    result = await store.async_load()
    assert result == {}
    assert store.records == {}


@pytest.mark.asyncio
async def test_leaving_the_same_room_again_later_is_a_new_record_with_its_own_time():
    """Monday it left the Kitchen; it came back and left the Kitchen again on
    Wednesday. "Last seen in the Kitchen" must say Wednesday, not Monday."""
    store = _make_store()
    monday, wednesday = 1_790_000_000.0, 1_790_172_800.0
    await store.record("ble:AA", "Kitchen", seen_at=monday)
    for _ in range(5):                                   # the same departure, every poll
        await store.record("ble:AA", "Kitchen", seen_at=monday + 3)
    assert store.get_all()["ble:AA"]["ts"] == monday
    store.store.async_delay_save.reset_mock()
    await store.record("ble:AA", "Kitchen", seen_at=wednesday)
    assert store.get_all()["ble:AA"]["ts"] == wednesday
    store.store.async_delay_save.assert_called_once()


@pytest.mark.asyncio
async def test_a_restore_keeps_the_newer_record_per_object_and_saves_what_it_holds():
    store = _make_store()
    store.records = {"ble:TAG": {"room": "Garage", "ts": 300.0},
                     "ble:KEYS": {"room": "Hall", "ts": 300.0},
                     "ble:PHONE": {"room": "Office", "ts": 150.0}}
    await store.async_merge({"ble:KEYS": {"room": "Kitchen", "ts": 100.0},
                             "ble:PHONE": {"room": "Lounge", "ts": 200.0},
                             "ble:WALLET": {"room": "Bedroom", "ts": 100.0}})
    assert {k: v["room"] for k, v in store.get_all().items()} == {
        "ble:TAG": "Garage", "ble:KEYS": "Hall", "ble:PHONE": "Lounge", "ble:WALLET": "Bedroom"}
    store.store.async_save.assert_awaited_once_with(store.records)


@pytest.mark.asyncio
async def test_a_restored_record_with_a_bad_time_is_skipped_not_the_whole_merge():
    store = _make_store()
    store.records = {"ble:TAG": {"room": "Garage", "ts": 300.0}}
    await store.async_merge({"ble:TAG": {"room": "Kitchen", "ts": "monday"},
                             "ble:ODD": {"room": "Hall", "ts": [1]},
                             "ble:WALLET": {"room": "Bedroom", "ts": 100.0}})
    assert {k: v["room"] for k, v in store.get_all().items()} == {"ble:TAG": "Garage", "ble:WALLET": "Bedroom"}
    store.store.async_save.assert_awaited_once()


# ── The screen copy's prune and record (snapshot_builder.screen_copy) ────────

@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def test_a_record_for_someones_device_survives_the_startup_prune(database, tmp_path):
    """The once-per-start prune judged records by whether the device was still
    heard, so an HA-linked tag away for two days lost its record at restart.
    Records are marked when made; only unmarked (pre-0.38.106 stranger)
    records are judged."""
    lf = LostAndFoundStore(Engine(database=database, data_dir=tmp_path / "data"))
    await lf.record("ble:02:00:00:5A:5A:02", "Garage", label="Suitcase tag", seen_at=time.time() - 2 * 86400)
    lf.records["ble:02:00:00:5A:5A:09"] = {"room": "Street", "ts": 1.0}     # an old stranger
    dev_reg = MagicMock()
    dev_reg.get_label_by_key.return_value = None
    dev_reg.get.return_value = None
    dev_reg.resolve.return_value = None
    obj_store = MagicMock()
    obj_store.get_label.return_value = None
    engine = SimpleNamespace(data={DOMAIN: {DATA_DEVICE_REGISTRY: dev_reg, DATA_OBJECTS: obj_store,
                                            DATA_SETTINGS: SimpleNamespace(data={"followed_addrs": []})}})
    SB._prune_lost_and_found_strangers(engine, lf, [])
    assert list(lf.records) == ["ble:02:00:00:5A:5A:02"]


class _RecordingLostAndFound:
    """A Lost and Found store that keeps each record call's room and its `identified` argument."""

    def __init__(self) -> None:
        self.recorded: dict[str, tuple[str, bool | None]] = {}

    async def record(self, key, room, **kw):
        self.recorded[key] = (room, kw.get("identified"))


async def _screen_copy_with_lost_and_found(settings: dict, objects: list[dict], lf) -> dict:
    """screen_copy on a build of `objects` in the cache, with the settings and a Lost and Found store, and no solver."""
    build = {"objects": {"list": copy.deepcopy(objects)}, "ble": {"advertisements": [], "radios": []}}
    engine = SimpleNamespace(data={DOMAIN: {DATA_SETTINGS: SimpleNamespace(data=dict(settings)), "presence_coordinator": None,
                                            DATA_LOST_AND_FOUND: lf, _DATA_SNAPSHOT_CACHE: (time.monotonic(), build)}})
    return await SB.screen_copy(engine)


async def test_a_followed_unlabelled_device_is_recorded():
    """The Follow button needs no label; the snapshot passed identified=
    obj_is_identified(obj) alone, so a followed device was never recorded."""
    lf = _RecordingLostAndFound()
    gone = {"kind": "ble", "age_s": 3600.0, "room": "Garage"}
    objects = [{**gone, "key": "ble:02:00:00:5A:5A:01", "address": "02:00:00:5a:5a:01"},   # followed, no label
               {**gone, "key": "ble:02:00:00:5A:5A:02", "address": "02:00:00:5A:5A:02"}]   # nobody's
    settings = {"followed_addrs": ["02:00:00:5A:5A:01"], "away_timeout_m": 5}
    snap = await _screen_copy_with_lost_and_found(settings, objects, lf)
    assert lf.recorded == {"ble:02:00:00:5A:5A:01": ("Garage", True), "ble:02:00:00:5A:5A:02": ("Garage", False)}, lf.recorded
    assert all(o["room"] == "" and o["last_room"] == "Garage" for o in snap["objects"]["list"])
