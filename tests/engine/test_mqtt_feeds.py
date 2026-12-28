# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The two feeds over MQTT in the engine: the field `mqtt` of a batch, the two keys of the input `receivers`, the
request `tasmota_list_request`, and the fake receivers of tests/engine/feed_fakes.py (ingest.py, espresense_mqtt.py,
tasmota_ble.py).

The bridge subscribes to the topics of ESPresense and of Tasmota, and it puts
each message into a batch. The ingest hands each message to its feed's object
in the object table, at the clock of the message's time. The input `receivers`
says which feed is on.
"""
from __future__ import annotations

import ast
import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from padspan_engine import bluetooth_live, ha_views
from padspan_engine import quiet_errors as Q
from padspan_engine import snapshot_builder as SB
from padspan_engine.bridge_calls import BridgeCalls
from padspan_engine.const import DATA_ESPRESENSE_MQTT, DATA_OBJECT_HISTORY, DATA_OBJECTS, DATA_SETTINGS, DATA_TASMOTA_BLE, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.contract.messages import Batch
from padspan_engine.espresense_mqtt import EspresenseMqtt
from padspan_engine.ingest import Ingest
from padspan_engine.private_ble_resolver import PrivateBLEResolver
from padspan_engine.storage import db, stored
from padspan_engine.tasmota_ble import TasmotaBle
from tests.engine import feed_fakes as F

REPO = Path(__file__).resolve().parents[2]
LEGACY = REPO / "custom_components" / "padspan_ha"
PACKAGE = LEGACY / "engine" / "padspan_engine"
NOW, WALL = F.MONO0, F.WALL0
TAG, PHONE = "02:00:00:5A:5A:01", "02:00:00:5A:5A:02"
ON = {"receivers": [], "espresense_prefix": "espresense", "tasmota": True}


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    connection.close()


@pytest.fixture
def ingest(engine) -> Ingest:
    return Ingest(bluetooth_live.BluetoothLive(engine), engine)


def _feeds(engine) -> tuple:
    held = engine.data.get(DOMAIN, {})
    return held.get(DATA_ESPRESENSE_MQTT), held.get(DATA_TASMOTA_BLE)


def _device(rssi: str = "-70.00", distance: str = "2.00", mac: str = "0200005a5a01", esp_id: str = "irk:5a01") -> str:
    return json.dumps({"mac": mac, "id": esp_id, "name": "Example Tag", "rssi": rssi, "distance": distance, "rssi@1m": -59})


def _list(rssi: int = -70, key: str = "0200005A5A02") -> str:
    return json.dumps({"Time": "2026-01-01T00:00:00", "BLEDevices": {"total": 1, key: {"i": 0, "r": rssi}}})


def _batch(at: float, *mqtt: list) -> Batch:
    return Batch(now=NOW + at, wall=WALL + at, mqtt=list(mqtt))


# ── The field `mqtt` of a batch ──────────────────────────────────────────────

def test_a_message_of_each_feed_reaches_its_handler_and_the_messages_arrive_in_their_order(ingest, engine) -> None:
    ingest.receivers(ON)
    ingest.apply(_batch(1.0,
                        ["espresense", "espresense/rooms/node_den/name", "Den", NOW + 0.5],
                        ["espresense", "espresense/devices/irk:5a01/node_den", _device(rssi="-70.00"), NOW + 0.6],
                        ["espresense", "espresense/devices/irk:5a01/node_den", _device(rssi="-64.00"), NOW + 0.7],
                        ["tasmota", "tele/plug_den/BLE", _list(-81), NOW + 0.8]))
    esp, tas = _feeds(engine)
    assert esp._scanners["node_den"].room_name == "Den"
    assert esp._seen[TAG]["espresense_node_den"].rssi == pytest.approx(-64.0), "the later message is the reading"
    assert tas._seen[PHONE]["tasmota_plug_den"].rssi == -81.0
    assert ingest.counts["mqtt"] == 4 and ingest.counts["mqtt_off"] == 0 and ingest.counts["mqtt_unknown"] == 0


def test_a_message_takes_its_own_time_and_one_with_no_time_takes_the_batchs(ingest, engine) -> None:
    ingest.receivers(ON)
    ingest.apply(_batch(2.0,
                        ["espresense", "espresense/devices/irk:5a01/node_den", _device(), NOW + 0.5],
                        ["tasmota", "stat/plug_den/BLE", _list(), None]))
    esp, tas = _feeds(engine)
    assert esp._seen[TAG]["espresense_node_den"].seen.timestamp() == pytest.approx(WALL + 0.5)
    assert tas._seen[PHONE]["tasmota_plug_den"].seen.timestamp() == pytest.approx(WALL + 2.0)
    assert tas._scanners["plug_den"].last_seen.timestamp() == pytest.approx(WALL + 2.0)


def test_the_clock_takes_each_messages_time_before_its_handler_and_the_batchs_time_after_the_last(ingest, engine, monkeypatch) -> None:
    ingest.receivers(ON)
    esp, tas = _feeds(engine)
    seen: list[tuple[float, float]] = []
    monkeypatch.setattr(esp, "_on_device_message", lambda msg: seen.append((bluetooth_live.time.now, bluetooth_live.time.wall)))
    monkeypatch.setattr(tas, "_on_message", lambda msg: seen.append((bluetooth_live.time.now, bluetooth_live.time.wall)))
    ingest.apply(_batch(3.0,
                        ["espresense", "espresense/devices/irk:5a01/node_den", _device(), NOW + 2.25],
                        ["tasmota", "tele/plug_den/BLE", _list(), NOW + 2.5],
                        ["tasmota", "tele/plug_den/BLE", _list(), None]))
    assert seen == [(NOW + 2.25, WALL + 2.25), (NOW + 2.5, WALL + 2.5), (NOW + 3.0, WALL + 3.0)]
    assert (bluetooth_live.time.now, bluetooth_live.time.wall) == (NOW + 3.0, WALL + 3.0)
    # The last message set the clock to an earlier time, and the batch's time comes back after it.
    ingest.apply(_batch(4.0, ["tasmota", "tele/plug_den/BLE", _list(), NOW + 3.5]))
    assert seen[-1] == (NOW + 3.5, WALL + 3.5) and (bluetooth_live.time.now, bluetooth_live.time.wall) == (NOW + 4.0, WALL + 4.0)


def test_an_espresense_topic_goes_to_the_handler_of_its_kind(ingest, engine, monkeypatch) -> None:
    ingest.receivers({"espresense_prefix": "home/ble"})
    esp, _tas = _feeds(engine)
    went: list[tuple[str, str]] = []
    monkeypatch.setattr(esp, "_on_device_message", lambda msg: went.append(("device", msg.topic)))
    monkeypatch.setattr(esp, "_on_room_message", lambda msg: went.append(("room", msg.topic)))
    ingest.apply(_batch(1.0,
                        ["espresense", "home/ble/devices/irk:5a01/node_den", _device(), None],
                        ["espresense", "home/ble/rooms/node_den/status", "online", None],
                        ["espresense", "espresense/devices/irk:5a01/node_den", _device(), None],
                        ["espresense", "home/ble/settings/node_den", "{}", None]))
    assert went == [("device", "home/ble/devices/irk:5a01/node_den"), ("room", "home/ble/rooms/node_den/status")]
    assert ingest.counts["mqtt"] == 2 and ingest.counts["mqtt_unknown"] == 2


def test_a_message_for_a_feed_that_is_off_is_counted_and_dropped(ingest, engine) -> None:
    ingest.receivers({"espresense_prefix": "espresense", "tasmota": False})
    ingest.apply(_batch(1.0, ["tasmota", "tele/plug_den/BLE", _list(), None],
                        ["espresense", "espresense/devices/irk:5a01/node_den", _device(), None]))
    assert ingest.counts["mqtt_off"] == 1 and ingest.counts["mqtt"] == 1
    # An ingest with no engine holds no feed over MQTT.
    alone = Ingest(bluetooth_live.BluetoothLive(engine))
    alone.receivers(ON)
    alone.apply(_batch(2.0, ["tasmota", "tele/plug_den/BLE", _list(), None]))
    assert alone.counts["mqtt_off"] == 1 and alone.counts["mqtt"] == 0


def test_an_unknown_feed_and_a_short_message_are_counted_and_the_rest_arrive(ingest, engine) -> None:
    ingest.receivers(ON)
    ingest.apply(_batch(1.0, ["zigbee", "tele/plug_den/BLE", _list(), None], ["tasmota", "tele/plug_den/BLE"], "no list",
                        ["tasmota", "tele/plug_den/BLE", _list(), None]))
    assert ingest.counts["mqtt_unknown"] == 3 and ingest.counts["mqtt"] == 1
    assert PHONE in _feeds(engine)[1]._seen


def test_a_message_of_three_places_arrives_at_the_batchs_time(ingest, engine) -> None:
    ingest.receivers(ON)
    ingest.apply(_batch(2.0, ["tasmota", "stat/plug_den/BLE", _list()]))
    assert ingest.counts["mqtt"] == 1 and ingest.counts["mqtt_unknown"] == 0
    assert _feeds(engine)[1]._seen[PHONE]["tasmota_plug_den"].seen.timestamp() == pytest.approx(WALL + 2.0)


def test_a_time_that_is_no_finite_number_counts_as_no_time(ingest, engine, monkeypatch) -> None:
    ingest.receivers(ON)
    tas = _feeds(engine)[1]
    seen: list[tuple[float, float]] = []
    monkeypatch.setattr(tas, "_on_message", lambda msg: seen.append((bluetooth_live.time.now, bluetooth_live.time.wall)))
    times = [True, "10000.5", float("nan"), float("inf"), float("-inf"), 10 ** 400, [NOW], {"at": NOW}]
    ingest.apply(_batch(3.0, *(["tasmota", "tele/plug_den/BLE", _list(), at] for at in times)))
    assert seen == [(NOW + 3.0, WALL + 3.0)] * len(times)
    assert ingest.counts["mqtt"] == len(times) and (bluetooth_live.time.now, bluetooth_live.time.wall) == (NOW + 3.0, WALL + 3.0)
    # A whole number is a time.
    ingest.apply(_batch(4.0, ["tasmota", "tele/plug_den/BLE", _list(), int(NOW) + 3]))
    assert seen[-1] == (NOW + 3.0, WALL + 3.0)


def test_a_field_mqtt_that_is_no_list_is_counted_and_the_batch_goes_on(ingest, engine) -> None:
    ingest.receivers(ON)
    for field in (5, "tasmota", {"tasmota": []}):
        ingest.apply(Batch(now=NOW + 1.0, wall=WALL + 1.0, mqtt=field))
    assert ingest.counts["mqtt_unknown"] == 3 and ingest.counts["mqtt"] == 0
    assert (bluetooth_live.time.now, bluetooth_live.time.wall) == (NOW + 1.0, WALL + 1.0)


def test_a_tasmota_topic_that_the_legacy_subscription_did_not_take_is_counted_and_dropped(ingest, engine, monkeypatch) -> None:
    ingest.receivers(ON)
    tas = _feeds(engine)[1]
    went: list[str] = []
    monkeypatch.setattr(tas, "_on_message", lambda msg: went.append(msg.topic))
    ingest.apply(_batch(1.0, *([name, topic, _list(), None] for name, topic in (
        ("tasmota", "cmnd/plug_den/BLE"), ("tasmota", "zzz/plug_den/BLE"), ("tasmota", "tele/plug_den/BLE/more"),
        ("tasmota", "tele/plug_den/SENSOR"), ("tasmota", "tele/plug_den"), ("tasmota", ""), ("tasmota", None),
        ("tasmota", "stat/plug_den/BLE"), ("tasmota", "tele/plug_hall/BLE")))))
    assert went == ["stat/plug_den/BLE", "tele/plug_hall/BLE"]
    assert ingest.counts["mqtt"] == 2 and ingest.counts["mqtt_unknown"] == 7


async def test_a_message_on_another_first_word_never_makes_a_list_request(ingest, engine) -> None:
    ingest.receivers(ON)
    asked = _stand_in(engine)
    counts = json.dumps({"BLE": {"scans": 7}})
    ingest.apply(_batch(0.0, ["tasmota", "zzz/plug_den/BLE", counts, None], ["tasmota", "cmnd/plug_den/BLE", counts, None]))
    await asyncio.sleep(0)
    assert asked == [] and _feeds(engine)[1]._scanners == {}


def test_a_feed_name_that_is_no_text_is_counted_and_the_rest_arrive(ingest, engine) -> None:
    ingest.receivers(ON)
    ingest.apply(_batch(1.0, [["tasmota"], "tele/plug_den/BLE", _list(), None], [{"feed": "tasmota"}, "tele/plug_den/BLE", _list(), None],
                        [None, "tele/plug_den/BLE", _list(), None], ["tasmota", "tele/plug_den/BLE", _list(), None]))
    assert ingest.counts["mqtt_unknown"] == 3 and ingest.counts["mqtt"] == 1
    assert PHONE in _feeds(engine)[1]._seen


def test_a_handler_that_raises_is_counted_and_the_batch_goes_on(ingest, engine, monkeypatch) -> None:
    ingest.receivers(ON)
    esp, tas = _feeds(engine)

    def broken(msg) -> None:
        raise RuntimeError("a broken handler")

    monkeypatch.setattr(esp, "_on_device_message", broken)
    ingest.apply(_batch(1.0, ["espresense", "espresense/devices/irk:5a01/node_den", _device(), None],
                        ["tasmota", "tele/plug_den/BLE", _list(), None]))
    assert Q.COUNTS["ingest:mqtt_message"] == 1 and PHONE in tas._seen
    assert ingest.counts["mqtt"] == 2 and (bluetooth_live.time.now, bluetooth_live.time.wall) == (NOW + 1.0, WALL + 1.0)


def test_a_batch_with_no_mqtt_field_is_a_batch_of_the_contract_as_before() -> None:
    assert messages.from_dict(Batch, {}).mqtt is None
    sent = Batch(now=1.0, wall=2.0, mqtt=[["tasmota", "tele/plug_den/BLE", "{}", 0.5]])
    assert messages.from_dict(Batch, messages.to_dict(sent)) == sent
    assert messages.MQTT_FEEDS == ("espresense", "tasmota") == (messages.MQTT_ESPRESENSE, messages.MQTT_TASMOTA)


# ── The two keys of the input `receivers` ────────────────────────────────────

def test_the_espresense_prefix_makes_keeps_replaces_and_removes_the_feed(ingest, engine) -> None:
    ingest.receivers({"receivers": [], "espresense_prefix": "home/ble/"})
    first = _feeds(engine)[0]
    assert isinstance(first, EspresenseMqtt) and first._prefix == "home/ble" and first.engine is engine
    ingest.receivers({"receivers": [], "espresense_prefix": "home/ble"})
    assert _feeds(engine)[0] is first, "the same prefix keeps the feed and its cache"
    ingest.receivers({"receivers": []})
    assert _feeds(engine)[0] is first, "an input with no key changes nothing"
    ingest.receivers({"receivers": [], "espresense_prefix": "espresense"})
    second = _feeds(engine)[0]
    assert second is not first and second._prefix == "espresense"
    ingest.apply(_batch(1.0, ["espresense", "espresense/devices/irk:5a01/node_den", _device(), None]))
    assert second._seen and second._scanners
    ingest.receivers({"receivers": [], "espresense_prefix": None})
    assert _feeds(engine)[0] is None and DATA_ESPRESENSE_MQTT not in engine.data[DOMAIN]
    assert second._seen == {} and second._scanners == {} and second._random_kind == set(), "the stop part cleared the caches"
    for off in ("", "   ", "/", " // ", 5, ["espresense"], True):
        ingest.receivers({"receivers": [], "espresense_prefix": "espresense"})
        assert _feeds(engine)[0] is not None
        ingest.receivers({"receivers": [], "espresense_prefix": off})
        assert _feeds(engine)[0] is None, f"{off!r} leaves no prefix, so the feed is off"


def test_the_tasmota_key_makes_keeps_and_removes_the_feed(ingest, engine) -> None:
    ingest.receivers({"receivers": [], "tasmota": True})
    first = _feeds(engine)[1]
    assert isinstance(first, TasmotaBle) and first.engine is engine
    ingest.receivers({"receivers": [], "tasmota": True})
    assert _feeds(engine)[1] is first
    ingest.receivers({"receivers": [], "callbacks": True})
    assert _feeds(engine)[1] is first, "an input with no key changes nothing"
    ingest.apply(_batch(1.0, ["tasmota", "tele/plug_den/BLE", _list(), None]))
    assert first._seen and first._scanners
    ingest.receivers({"receivers": [], "tasmota": "yes"})
    assert _feeds(engine)[1] is None and first._seen == {} and first._scanners == {}
    ingest.receivers({"receivers": [], "tasmota": True})
    ingest.receivers({"receivers": [], "tasmota": False})
    assert DATA_TASMOTA_BLE not in engine.data[DOMAIN]


def test_with_no_engine_the_input_receivers_does_what_it_did_and_nothing_more(engine) -> None:
    alone = Ingest(bluetooth_live.BluetoothLive(engine))
    alone.receivers({**ON, "receivers": [{"source": "02:00:00:5A:5A:11", "name": "Hall proxy"}], "callbacks": True})
    assert [r.source for r in alone.live.receivers] == ["02:00:00:5A:5A:11"] and alone.live.callbacks_held is True
    assert _feeds(engine) == (None, None)


def test_the_contract_names_the_two_keys_of_the_input_receivers() -> None:
    assert messages.RECEIVERS_KEYS[-2:] == ("espresense_prefix", "tasmota")


def test_the_stop_part_of_each_engine_class_clears_its_caches(engine) -> None:
    esp, tas = EspresenseMqtt(engine), TasmotaBle(engine)
    esp._on_device_message(SimpleNamespace(topic="espresense/devices/sd:0xfef1/node_den", payload=_device(esp_id="sd:0xfef1")))
    tas.handle("plug_den", json.loads(_list()), bluetooth_live._now())
    assert esp._seen and esp._random_kind and esp._scanners and tas._seen and tas._scanners
    asyncio.run(esp.async_stop())
    asyncio.run(tas.async_stop())
    assert (esp._seen, esp._random_kind, esp._scanners, tas._seen, tas._scanners) == ({}, set(), {}, {}, {})


# ── The two caches ───────────────────────────────────────────────────────────

def test_the_tasmota_cache_drops_a_reading_past_its_age_and_the_snapshot_one_past_max_age(ingest, engine) -> None:
    ingest.receivers(ON)
    tas = _feeds(engine)[1]
    tas.cache_age_s = 100.0
    ingest.apply(_batch(0.0, ["tasmota", "tele/plug_den/BLE", _list(key="0200005A5A02"), None]))
    ingest.apply(_batch(50.0, ["tasmota", "tele/plug_hall/BLE", _list(key="0200005A5A03"), None]))
    ingest.tick(NOW + 99.0, WALL + 99.0)
    assert {ad["address"] for ad in tas.get_snapshot(max_age_s=60)["advertisements"]} == {"02:00:00:5A:5A:03"}
    assert set(tas._seen) == {PHONE, "02:00:00:5A:5A:03"}, "inside the cache's age, so still cached"
    bluetooth_live.time.set(NOW + 101.0, WALL + 101.0)
    tas.get_snapshot(max_age_s=900)
    assert set(tas._seen) == {"02:00:00:5A:5A:03"}


def test_the_espresense_cache_drops_a_reading_past_its_age(engine) -> None:
    esp = EspresenseMqtt(engine)
    esp.cache_age_s = 100.0
    bluetooth_live.time.set(NOW, WALL)
    esp._on_device_message(SimpleNamespace(topic="espresense/devices/irk:5a01/node_den", payload=_device()))
    bluetooth_live.time.set(NOW + 99.0, WALL + 99.0)
    assert [ad["age_s"] for ad in esp.get_snapshot(max_age_s=900)["advertisements"]] == [99.0]
    bluetooth_live.time.set(NOW + 101.0, WALL + 101.0)
    assert esp.get_snapshot(max_age_s=900)["advertisements"] == [] and esp._seen == {}


def test_quiet_random_names_a_quiet_throwaway_address_and_forget_drops_it(engine) -> None:
    esp = EspresenseMqtt(engine)
    throwaway, resolvable, public = "1C:00:00:5A:5A:01", "5C:00:00:5A:5A:02", "24:00:00:5A:5A:03"
    bluetooth_live.time.set(NOW, WALL)
    for addr, esp_id in ((throwaway, "sd:0xfef1"), (resolvable, "sd:0xfef1"), (public, "240000005a5a03")):
        esp._on_device_message(SimpleNamespace(topic=f"espresense/devices/{esp_id}/node_den",
                                               payload=_device(mac=addr.replace(":", "").lower(), esp_id=esp_id)))
    bluetooth_live.time.set(NOW + 900.0, WALL + 900.0)
    assert esp.quiet_random(899.0) == [throwaway], "top two bits 00 and a random-kind id, unheard for longer"
    assert esp.quiet_random(900.0) == []
    assert esp.forget([throwaway, public], 900.0) == 0, "heard within the window: kept"
    assert esp.forget([throwaway, "1C:00:00:5A:5A:09"], 899.0) == 1
    assert throwaway not in esp._seen and throwaway not in esp._random_kind and resolvable in esp._random_kind


# ── The request tasmota_list_request ─────────────────────────────────────────

def _stand_in(engine, ok: bool = True) -> list:
    asked: list = []

    def handler(request_type: str, data: dict) -> messages.Result:
        asked.append((request_type, data))
        return messages.Result(ok=ok, result=True if ok else None, error="" if ok else "the bridge refused the topic")

    engine.bridge.handler = handler
    return asked


async def test_a_device_with_scan_counts_and_no_list_is_asked_once_in_900_s(ingest, engine) -> None:
    ingest.receivers(ON)
    asked = _stand_in(engine)
    counts = json.dumps({"Time": "2026-01-01T00:00:00", "BLE": {"scans": 7, "adverts": 30, "devices": 1}})
    for at in (0.0, 899.9):
        ingest.apply(_batch(at, ["tasmota", "tele/plug_den/BLE", counts, None]))
        await asyncio.sleep(0)
    assert asked == [("tasmota_list_request", {"topic": "plug_den"})]
    ingest.apply(_batch(900.0, ["tasmota", "tele/plug_den/BLE", counts, None]))
    await asyncio.sleep(0)
    assert len(asked) == 2, "900 s after the last request it asks again"
    assert [r.type for r in engine.bridge.asked] == ["tasmota_list_request"] * 2


async def test_a_device_that_sent_its_list_is_not_asked_for_900_s(ingest, engine) -> None:
    ingest.receivers(ON)
    asked = _stand_in(engine)
    counts = json.dumps({"BLE": {"scans": 7}})
    ingest.apply(_batch(0.0, ["tasmota", "tele/plug_den/BLE", _list(), None]))
    ingest.apply(_batch(899.9, ["tasmota", "tele/plug_den/BLE", counts, None]))
    await asyncio.sleep(0)
    assert asked == []
    ingest.apply(_batch(900.0, ["tasmota", "tele/plug_den/BLE", counts, None]))
    await asyncio.sleep(0)
    assert asked == [("tasmota_list_request", {"topic": "plug_den"})]


async def test_a_bridge_that_refuses_the_request_gets_it_again_only_after_900_s(ingest, engine) -> None:
    ingest.receivers(ON)
    asked = _stand_in(engine, ok=False)
    counts = json.dumps({"BLE": {"scans": 7}})
    for at in range(0, 900, 10):
        ingest.apply(_batch(float(at), ["tasmota", "tele/plug_den/BLE", counts, None]))
        await asyncio.sleep(0)
    assert len(asked) == 1 and _feeds(engine)[1]._scanners["plug_den"].last_list is None
    ingest.apply(_batch(900.0, ["tasmota", "tele/plug_den/BLE", counts, None]))
    await asyncio.sleep(0)
    assert len(asked) == 2, "900 s after the refused request it asks again"


def test_with_no_loop_the_request_is_a_quiet_error_and_the_message_is_still_read(ingest, engine) -> None:
    ingest.receivers(ON)
    asked = _stand_in(engine)
    ingest.apply(_batch(0.0, ["tasmota", "tele/plug_den/BLE", json.dumps({"BLE": {"scans": 7}}), None]))
    assert asked == [] and Q.COUNTS["tasmota_ble:maybe_request"] == 1
    assert _feeds(engine)[1]._scanners["plug_den"].last_request is not None


def test_the_bridge_calls_take_the_new_request_type() -> None:
    calls = BridgeCalls()
    calls.handler = lambda request_type, data: messages.Result(ok=True, result=True)
    result = asyncio.run(calls.ask("tasmota_list_request", {"topic": "plug_den"}))
    assert result.ok and result.result is True and calls.counts["refused"] == 0
    assert "tasmota_list_request" in messages.BRIDGE_REQUESTS
    refused = asyncio.run(calls.ask("mqtt_publish", {"topic": "cmnd/plug_den/Power", "payload": "ON"}))
    assert not refused.ok and calls.counts["refused"] == 1, "the contract has no general publish"


# ── The snapshot build ───────────────────────────────────────────────────────

def _house(tmp_path, monkeypatch) -> SimpleNamespace:
    """The engine's snapshot build on an empty house: no receiver of Home Assistant, no device, no label."""
    connection = db.open_database(tmp_path / "house" / db.DATABASE_NAME)
    settings: dict = {}
    clock = {"t": WALL}
    monkeypatch.setattr(time, "time", lambda: clock["t"])
    engine = SimpleNamespace(data={}, states=SimpleNamespace(async_all=lambda *a: [], get=lambda e: None),
                             config_entries=SimpleNamespace(async_entries=lambda *a: []),
                             areas=ha_views.Areas(), floors=ha_views.Floors(), devices=ha_views.Devices(), entities=ha_views.Entities(),
                             database=connection)
    empty = SimpleNamespace(get_snapshot=lambda max_ads=5000, max_age_s=14400: {"radios": [], "advertisements": [], "diag": {"ok": True, "errors": []}})
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data=settings, get=lambda k, d=None: settings.get(k, d)),
                           DATA_OBJECTS: SimpleNamespace(get_label=lambda k: None, get=lambda k: None, all=lambda: {}),
                           DATA_OBJECT_HISTORY: {}}
    resolver = PrivateBLEResolver(engine)

    async def _resolver(_engine):
        return resolver

    monkeypatch.setattr(SB, "get_bluetooth_live", lambda _engine: empty)
    monkeypatch.setattr(SB, "_get_ble_resolver", _resolver)
    ingest = Ingest(bluetooth_live.BluetoothLive(engine), engine)

    async def build(at: float) -> dict:
        clock["t"] = WALL + at
        bluetooth_live.time.set(NOW + at, WALL + at)
        return await SB._build_live_snapshot(engine)

    return SimpleNamespace(engine=engine, ingest=ingest, build=build, connection=connection)


async def test_the_snapshot_build_merges_each_feeds_part_while_it_is_on_and_none_while_it_is_off(tmp_path, monkeypatch) -> None:
    house = _house(tmp_path, monkeypatch)
    try:
        house.ingest.receivers(ON)
        house.ingest.apply(_batch(1.0, ["espresense", "espresense/rooms/node_den/name", "Den", None],
                                  ["espresense", "espresense/devices/irk:5a01/node_den", _device(), NOW + 0.5],
                                  ["tasmota", "tele/plug_den/BLE", _list(), NOW + 0.8]))
        on = (await house.build(2.0))["ble"]
        sources = {radio["source"] for radio in on["radios"]}
        assert {"espresense_node_den", "tasmota_plug_den"} <= sources
        ages = {(ad["address"], ad["source"]): ad["age_s"] for ad in on["advertisements"]}
        assert ages[(TAG, "espresense_node_den")] == 1.5 and ages[(PHONE, "tasmota_plug_den")] == 1.2
        assert on["diag"]["espresense"]["scanners"] == 1 and on["diag"]["tasmota"]["scanners"] == 1
        house.ingest.receivers({"receivers": [], "espresense_prefix": None, "tasmota": False})
        off = (await house.build(3.0))["ble"]
        assert not {radio["source"] for radio in off["radios"]} & {"espresense_node_den", "tasmota_plug_den"}
        assert not [ad for ad in off["advertisements"] if ad["source"] in ("espresense_node_den", "tasmota_plug_den")]
        assert "espresense" not in off.get("diag", {}) and "tasmota" not in off.get("diag", {})
    finally:
        stored.Store.waiting.clear()
        house.connection.close()


# ── The fake receivers ───────────────────────────────────────────────────────

def test_the_fake_espresense_node_reports_by_its_skip_rules_and_the_ages_are_the_messages(ingest, engine) -> None:
    ingest.receivers(ON)
    node = F.FakeEspresenseNode()
    # In place for 20 s, then a walk of 1 m each second for 3 s, then gone at 30 s.
    node.track("irk:5a01", TAG, lambda t: None if t >= 30.0 else 2.0 if t < 20.0 else 2.0 + min(t - 20.0, 3.0), name="Example Tag")
    for second, batch in F.batches_until([node], 0.0, 40.0):
        ingest.apply(batch)
    reports = [message[3] - F.MONO0 for message in node.sent if "/devices/" in message[1]]
    # The id's slot is 28 of 64, so its first report is due 2184ms into the first interval. The device is 2m from
    # where a new id starts, which is four doublings of skip_distance, so the report can go 5000 / 6 = 833ms sooner.
    assert F.FakeEspresenseNode.slot("irk:5a01") == 28
    still = [round(t, 1) for t in reports if t < 20.0]
    assert still == [1.4, 5.0, 10.0, 15.0], "the first report waits for the id's slot, and each later one for the interval's end"
    # At 23s the device is 3m from its last report: six doublings, so a report can go 5000 / 4 = 1250ms before 25s.
    walking = [round(t, 1) for t in reports if 20.0 <= t < 30.0]
    assert walking == [20.0, 23.8, 25.0], "a device that moved gets one report in the interval's last part"
    esp = _feeds(engine)[0]
    assert esp._scanners["node_den"].room_name == "Den" and esp._scanners["node_den"].online is True
    assert esp._scanners["node_den"].device_count >= 1 and esp._scanners["node_den"].firmware == "v5.0.1"
    # The clock stands at the end of the last batch. Each reading is as old as its message.
    snap = esp.get_snapshot(max_age_s=900)
    last = max(reports)
    end = bluetooth_live.time.now - F.MONO0
    assert [ad["age_s"] for ad in snap["advertisements"]] == [round(end - last, 1)]
    assert snap["advertisements"][0]["espresense_distance"] == pytest.approx(5.0)


def test_a_device_that_the_fake_node_stopped_reporting_ages_out(ingest, engine) -> None:
    ingest.receivers(ON)
    node = F.FakeEspresenseNode()
    node.track("irk:5a01", TAG, lambda t: 1.5 if t < 10.0 else None)
    node.track("irk:5a02", PHONE, lambda t: 3.0)
    for _second, batch in F.batches_until([node], 0.0, 80.0):
        ingest.apply(batch)
    esp = _feeds(engine)[0]
    snap = esp.get_snapshot(max_age_s=60)
    assert {ad["address"] for ad in snap["advertisements"]} == {PHONE}, "the device the node stopped reporting aged out"
    assert TAG in esp._seen, "inside the cache's age, so still cached"
    esp.cache_age_s = 60.0
    esp.get_snapshot(max_age_s=60)
    assert TAG not in esp._seen


async def test_the_fake_tasmota_lists_only_after_the_request_and_one_request_is_enough(ingest, engine) -> None:
    ingest.receivers(ON)
    device = F.FakeTasmota(devices={"0200005A5A02": -72}, tele_period_s=F.TASMOTA_TELE_PERIOD_PRESENCE_S)
    clock = {"second": 0.0}

    def handler(request_type: str, data: dict) -> messages.Result:
        return messages.Result(ok=device.request(data["topic"], clock["second"]), result=True)

    engine.bridge.handler = handler
    for second, batch in F.batches_until([device], 0.0, 1000.0):
        clock["second"] = second
        ingest.apply(batch)
        await asyncio.sleep(0)
    assert device.requests == [pytest.approx(0.1)], "exactly one request: each message after the answer holds the list"
    kinds = [(message[1].split("/")[0], "BLEDevices" in message[2]) for message in device.sent]
    assert kinds[0] == ("tele", False) and kinds[1] == ("stat", True), "the next message after the request holds the list"
    assert all(has_list for _kind, has_list in kinds[1:])
    tas = _feeds(engine)[1]
    snap = tas.get_snapshot(max_age_s=900)
    assert [ad["address"] for ad in snap["advertisements"]] == [PHONE] and snap["radios"][0]["device_count"] == 1
    # The device's last list came at second 1000 and the clock stands at the end of its batch.
    assert snap["advertisements"][0]["age_s"] == round(bluetooth_live.time.now - (F.MONO0 + 1000.0), 1)


async def test_the_fake_tasmota_at_its_default_period_waits_for_the_request_with_a_bridge_that_refuses(ingest, engine) -> None:
    ingest.receivers(ON)
    device = F.FakeTasmota(devices={"0200005A5A02": -72})
    engine.bridge.handler = lambda request_type, data: messages.Result(ok=False, error="the bridge refused the topic")
    for _second, batch in F.batches_until([device], 0.0, 1300.0):
        ingest.apply(batch)
        await asyncio.sleep(0)
    assert [r.type for r in engine.bridge.asked] == ["tasmota_list_request"] * 2, "at 0 s and at 900 s, of five reports"
    assert len(device.sent) == 5 and not any("BLEDevices" in message[2] for message in device.sent)
    assert _feeds(engine)[1]._seen == {}


# ── The two engine files and the two legacy files ────────────────────────────

def test_neither_engine_module_imports_home_assistant() -> None:
    for name in ("espresense_mqtt.py", "tasmota_ble.py"):
        tree = ast.parse((PACKAGE / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("homeassistant"), f"{name}: {ast.unparse(node)}"
            elif isinstance(node, ast.Import):
                assert not any(a.name.startswith("homeassistant") for a in node.names), f"{name}: {ast.unparse(node)}"
            elif isinstance(node, ast.Name):
                assert node.id not in ("hass", "callback"), f"{name}, line {node.lineno}: {node.id}"


def test_each_legacy_file_imports_each_moved_name_from_the_engines_file() -> None:
    for name, moved, base in (("espresense_mqtt.py", {"RANDOM_KIND_IDS", "random_kind_id", "_normalize_mac", "_now"}, "EspresenseMqtt"),
                              ("tasmota_ble.py", {"_REQUEST_EVERY_S", "_Scanner", "_mac"}, "TasmotaBle")):
        tree = ast.parse((LEGACY / name).read_text(encoding="utf-8"))
        imported = {alias.name: alias.asname for node in tree.body if isinstance(node, ast.ImportFrom)
                    and node.module == f"engine.padspan_engine.{name[:-3]}" for alias in node.names}
        assert moved <= set(imported), name
        engine_names = {node.name for node in ast.parse((PACKAGE / name).read_text(encoding="utf-8")).body
                        if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
        defined = {node.name: node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        assert set(defined) & engine_names == {base}, f"{name} defines a name of the engine's file again"
        assert [b.id for b in defined[base].bases] == [imported[base]], f"{name}: the legacy class takes the engine's class as its base"
