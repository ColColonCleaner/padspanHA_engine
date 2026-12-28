# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's ingest hands each record of a batch to the path that it names, and the feed keeps its legacy rules.

`test_feed_replay.py` proves the whole feed against the legacy feed's
snapshots. These cases prove what no reference script holds: the path of the
callback for one address, a receiver list in the input message, a content that
a record leaves out, and the copy of each receiver's own list.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from padspan_engine import bluetooth_live
from padspan_engine.const import DATA_SETTINGS, DOMAIN, PUBLIC_ADDRESSES_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.contract.messages import PATH_CALLBACK, PATH_LIST, PATH_LIST_END, PATH_SAMPLE, Batch
from padspan_engine.ingest import Ingest
from padspan_engine.receiver_lists import ReceiverLists
from padspan_engine.storage import db
from padspan_engine.storage.stored import Store

TAG, PHONE = "02:00:00:5A:5A:01", "02:00:00:5A:5A:02"
HALL, DESK = "0A:00:00:5A:5A:11", "0A:00:00:5A:5A:12"
NOW, WALL = 5_000.0, 1_790_000_000.0
CONTENT = {"name": "Example Tag", "tx_power": -9, "manufacturer_data": {"65535": "0a0b"}, "service_data": {"feaa": "10"},
           "service_uuids": ["feaa"], "connectable": False}


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    connection.close()


@pytest.fixture
def ingest(engine) -> Ingest:
    return Ingest(bluetooth_live.BluetoothLive(engine))


def _batch(at: float, *records: list, lists_read: list[str] | None = None) -> Batch:
    return Batch(now=NOW + at, wall=WALL + at, records=list(records), lists_read=lists_read)


def _tick(ingest: Ingest, at: float) -> dict:
    return ingest.tick(NOW + at, WALL + at)


def _by_source(snapshot: dict, address: str = TAG) -> dict:
    return {ad["source"]: ad for ad in snapshot["advertisements"] if ad["address"] == address}


def test_a_reading_of_the_general_callback_writes_the_cache_record_with_the_legacy_text_of_its_data(ingest) -> None:
    ingest.apply(_batch(0.0, [PATH_CALLBACK, TAG, HALL, -61, NOW - 0.5, CONTENT]))
    ad = _by_source(_tick(ingest, 1.0))[HALL]
    assert ad["rssi"] == -61 and ad["name"] == "Example Tag" and ad["tx_power"] == -9 and ad["connectable"] is False
    assert ad["manufacturer_data"] == {"65535": "0x0A 0x0B"} and ad["service_data"] == {"feaa": "0x10"}
    assert ad["service_uuids"] == ["feaa"] and ad["age_s"] == pytest.approx(1.5)
    assert ingest.counts == {"records": 1, "unknown_paths": 0, "content_missing": 0, "mqtt": 0, "mqtt_off": 0, "mqtt_unknown": 0}


def test_a_record_with_no_content_takes_the_last_content_of_its_path_its_address_and_its_source(ingest) -> None:
    ingest.apply(_batch(0.0, [PATH_CALLBACK, TAG, HALL, -61, NOW, CONTENT]))
    ingest.apply(_batch(1.0, [PATH_CALLBACK, TAG, HALL, -64, NOW + 1.0]))
    ad = _by_source(_tick(ingest, 1.0))[HALL]
    assert ad["rssi"] == -64 and ad["name"] == "Example Tag" and ad["manufacturer_data"] == {"65535": "0x0A 0x0B"}
    # Another receiver's record has a content of its own, so a record with none there is counted and reads as empty.
    ingest.apply(_batch(2.0, [PATH_CALLBACK, TAG, DESK, -70, NOW + 2.0]))
    assert ingest.counts["content_missing"] == 1
    assert _by_source(_tick(ingest, 2.0))[DESK]["manufacturer_data"] == {}


def test_the_engine_holds_a_content_for_the_hold_time_and_no_longer(ingest) -> None:
    ingest.apply(_batch(0.0, [PATH_CALLBACK, TAG, HALL, -61, NOW, CONTENT]))
    ingest.apply(_batch(messages.CONTENT_HOLD_S - 1.0, [PATH_CALLBACK, TAG, HALL, -62, NOW + messages.CONTENT_HOLD_S - 1.0]))
    assert ingest.counts["content_missing"] == 0
    late = messages.CONTENT_HOLD_S + 40.0
    ingest.apply(_batch(late, [PATH_CALLBACK, PHONE, HALL, -50, NOW + late, CONTENT]))    # the sweep runs with this batch
    ingest.apply(_batch(late + 1.0, [PATH_CALLBACK, TAG, HALL, -63, NOW + late + 1.0]))
    assert ingest.counts["content_missing"] == 1 and (PATH_CALLBACK, TAG, HALL) not in ingest._content


def test_a_reading_of_the_callback_for_one_address_adds_a_sample_and_writes_no_cache_record(ingest) -> None:
    ingest.apply(_batch(0.0, [PATH_SAMPLE, TAG, DESK, -70, NOW, CONTENT]))
    assert ingest.live._seen_by_source == {} and ingest.live._rssi_samples == {}      # the address is not cached yet
    ingest.apply(_batch(0.1, [PATH_CALLBACK, TAG, HALL, -60, NOW + 0.1, CONTENT]))
    for step, rssi in enumerate((-70, -74, -72), start=1):
        ingest.apply(_batch(0.1 + step, [PATH_SAMPLE, TAG, DESK, rssi, NOW + 0.1 + step]))
    assert set(ingest.live._seen_by_source[TAG]) == {HALL}
    assert [r for _t, r in ingest.live._rssi_samples[TAG][DESK]] == [-70.0, -74.0, -72.0]


def test_with_the_callbacks_for_one_address_on_the_general_callback_gives_a_followed_address_no_sample(ingest) -> None:
    ingest.receivers({"receivers": [], "callbacks": True, "per_address": True})
    for step in range(4):
        ingest.apply(_batch(step, [PATH_CALLBACK, TAG, HALL, -60 - step, NOW + step, CONTENT if step == 0 else None]))
        ingest.apply(_batch(step + 0.01, [PATH_SAMPLE, TAG, HALL, -80 - step, NOW + step]))
    assert TAG in ingest.live._adv_unsubs
    assert [r for _t, r in ingest.live._rssi_samples[TAG][HALL]] == [-80.0, -81.0, -82.0, -83.0]
    snapshot = _tick(ingest, 3.5)
    assert _by_source(snapshot)[HALL]["rssi"] == -81.5 and snapshot["diag"]["callback_active"] is True
    # When the cache drops the address, the record of its subscription ends, and the bridge gets the address.
    assert ingest.live.unfollowed == []
    ingest.tick(NOW + 20_000.0, WALL + 20_000.0)
    assert TAG not in ingest.live._seen_by_source and TAG not in ingest.live._adv_unsubs and ingest.live.unfollowed == [TAG]


def test_the_receivers_of_the_input_message_are_the_receiver_list_of_the_snapshot(ingest) -> None:
    ingest.receivers({"callbacks": True, "per_address": False, "receivers": [
        {"source": HALL, "name": "Hall proxy", "connectable": True, "scanning": True, "scan_mode": "active",
         "requested_scan_mode": "auto", "adapter": "esp", "class_name": "ESPHomeScanner", "esphome_version": "2025.10.2"},
        {"source": DESK, "name": "Desk plug", "connectable": False, "scanning": True, "scan_mode": None,
         "requested_scan_mode": None, "adapter": None, "class_name": "ShellyBLEScanner", "esphome_version": None}]})
    ingest.apply(_batch(0.0, [PATH_CALLBACK, TAG, HALL, -61, NOW, CONTENT]))
    radios = {radio["source"]: radio for radio in _tick(ingest, 2.0)["radios"]}
    assert radios[HALL] == {"source": HALL, "name": "Hall proxy", "connectable": True, "scanning": True, "scan_mode": "active",
                            "requested_scan_mode": "auto", "adapter": "esp", "last_heard_s": 2.0, "receiver_type": "esphome"}
    assert radios[DESK] == {"source": DESK, "name": "Desk plug", "connectable": False, "scanning": True, "scan_mode": None,
                            "requested_scan_mode": None, "adapter": "", "last_heard_s": None, "receiver_type": "shelly"}
    assert ingest.live.esphome_version(HALL.lower()) == "2025.10.2" and ingest.live.esphome_version(DESK) is None


def test_a_scan_mode_that_changed_between_two_snapshots_is_counted_for_the_opt_in_report(ingest, engine) -> None:
    receiver = {"source": HALL, "name": "Hall proxy", "scan_mode": "passive", "requested_scan_mode": "auto"}
    ingest.receivers({"receivers": [receiver]})
    _tick(ingest, 0.0)
    ingest.receivers({"receivers": [{**receiver, "scan_mode": "active"}]})
    _tick(ingest, 5.0)
    assert engine.counts == {}, "the report is off, so nothing is counted"
    engine.data.setdefault(DOMAIN, {})[DATA_SETTINGS] = SimpleNamespace(data={"telemetry_enabled": True})
    ingest.receivers({"receivers": [receiver]})
    _tick(ingest, 10.0)
    assert engine.counts == {"scan_mode_flip_auto": 1}


def test_an_address_type_of_a_receiver_reaches_the_record(ingest) -> None:
    ingest.receivers({"receivers": [{"source": HALL, "class_name": "ESPHomeScanner", "esphome_version": "2025.10.2"}]})
    ingest.apply(_batch(0.0,
                        [PATH_CALLBACK, TAG, HALL, -61, NOW, {**CONTENT, "address_type": 1, "details_source": HALL}],
                        [PATH_CALLBACK, PHONE, HALL, -61, NOW, {**CONTENT, "address_type": 0, "details_source": HALL}],
                        [PATH_CALLBACK, "02:00:00:5A:5A:03", DESK, -61, NOW, {**CONTENT, "bluez_address_type": "public"}]))
    snapshot = _tick(ingest, 0.0)
    assert {ad["address"]: ad["address_type"] for ad in snapshot["advertisements"]} == {
        TAG: "random", PHONE: "public", "02:00:00:5A:5A:03": "public"}
    assert ingest.live.known_type(TAG) == "random" and ingest.live.known_type(PHONE) == "public"


def test_the_reseed_runs_at_the_first_poll_after_a_whole_read_of_the_lists_and_not_at_the_next_one(ingest) -> None:
    ingest.apply(_batch(0.0, [PATH_CALLBACK, TAG, HALL, -61, NOW, CONTENT]))
    assert _tick(ingest, 0.0)["diag"]["seeded"] is True                # the first poll of a feed's life always reseeds
    assert _tick(ingest, 5.0)["diag"]["seeded"] is False
    ingest.apply(_batch(9.9, [PATH_LIST, TAG, DESK, -72, NOW + 9.0, {"name": "Example Tag", "manufacturer_data": {"65535": "0a0b"}}],
                        lists_read=[HALL, DESK]))
    assert DESK not in ingest.live._seen_by_source[TAG], "the reseed waits for the poll"
    snapshot = _tick(ingest, 10.0)
    assert snapshot["diag"]["seeded"] is True and _by_source(snapshot)[DESK]["age_s"] == pytest.approx(1.0)
    assert _by_source(snapshot)[DESK]["rssi"] == -72 and DESK not in ingest.live._rssi_samples.get(TAG, {})
    assert ingest.live.seed_scanner_count == 2 and ingest.live.seed_device_readings == 1
    assert _tick(ingest, 15.0)["diag"]["seeded"] is False


def test_an_entry_that_left_a_receivers_list_leaves_the_copy_and_the_cache_keeps_its_record(ingest) -> None:
    entry = {"name": "Example Tag", "manufacturer_data": {"65535": "0a0b"}}
    ingest.apply(_batch(0.0, [PATH_LIST, TAG, DESK, -72, NOW, entry], lists_read=[DESK]))
    assert _by_source(_tick(ingest, 0.0))[DESK]["rssi"] == -72
    ingest.apply(_batch(5.0, [PATH_LIST_END, TAG, DESK], lists_read=[DESK]))
    snapshot = _tick(ingest, 5.0)
    assert ingest.live.lists.async_current_scanners()[0].discovered_devices_and_advertisement_data == {}
    assert ingest.live.seed_device_readings == 0 and _by_source(snapshot)[DESK]["age_s"] == pytest.approx(5.0)


def test_an_unknown_path_is_counted_and_the_other_records_of_its_batch_arrive(ingest) -> None:
    ingest.apply(_batch(0.0, [9, TAG, HALL, -61, NOW, CONTENT], [PATH_CALLBACK, TAG, HALL, -61, NOW, CONTENT]))
    assert ingest.counts["unknown_paths"] == 1 and TAG in ingest.live._seen_by_source


def test_the_copy_of_the_lists_keeps_the_bridges_order_and_the_order_in_which_the_entries_arrived() -> None:
    lists = ReceiverLists()
    lists.entry(TAG, DESK, -70, 10.0, {"name": "Tag"})
    lists.entry(PHONE, DESK, -60, 11.0, {"name": "Phone"})
    lists.whole_read([HALL, DESK])
    assert [r.source for r in lists.async_current_scanners()] == [HALL, DESK]
    hall, desk = lists.async_current_scanners()
    assert hall.discovered_devices_and_advertisement_data == {} and list(desk.discovered_devices_and_advertisement_data) == [TAG, PHONE]
    lists.entry(TAG, DESK, -75, None, None)                      # a new signal strength, the same content, and no time
    device, advert = desk.discovered_devices_and_advertisement_data[TAG]
    assert (device.name, advert.rssi) == ("Tag", -75) and desk.discovered_device_timestamps == {PHONE: 11.0}
    assert list(desk.discovered_devices_and_advertisement_data) == [TAG, PHONE]
    lists.entry_left(TAG, DESK)
    lists.entry(TAG, DESK, -71, 20.0, None)                      # it came back with no content: the old one is gone
    assert list(desk.discovered_devices_and_advertisement_data) == [PHONE, TAG]
    assert desk.discovered_devices_and_advertisement_data[TAG][0].name == ""
    lists.whole_read([DESK, "0A:00:00:5A:5A:13"])                # the bridge's order changed, and a receiver left
    assert [r.source for r in lists.async_current_scanners()] == [DESK, "0A:00:00:5A:5A:13"]
    assert lists.async_last_service_info(TAG, True) is None


@pytest.mark.asyncio
async def test_the_setup_makes_the_feed_and_loads_the_confirmed_public_addresses_from_the_engines_store(engine) -> None:
    await Store(engine.database, PUBLIC_ADDRESSES_STORE_KEY).async_save(
        {"rule": bluetooth_live.PUBLIC_STORE_RULE, "addresses": {PHONE: 1_761_900_000}})
    live = await bluetooth_live.async_setup_bluetooth_live(engine)
    assert bluetooth_live.get_bluetooth_live(engine) is live and live.known_type(PHONE) == "public"
    assert live.callback_active is False and engine.data == {DOMAIN: {bluetooth_live.DATA_KEY: live}}
