# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The scanner (radio) commands of the engine's side (ws_radios.py).

Each case is new: the legacy build held no test that called the handler of `scanner_offset_set`, `radio_lost_set`,
`radio_disabled_set` or `radio_reset`. tests/test_size_limits.py checks the legacy schemas of two of them, which stay
with the bridge. A case calls the command through `commands.run`, on the real settings store, maps store, learning
store, calibration store and Bluetooth feed on the engine's database. No legacy body of these four commands dropped
the cached snapshot, so each case asserts that the cache stays.
"""
from __future__ import annotations

import copy
import time
from types import SimpleNamespace

import pytest

from padspan_engine import clock, commands
from padspan_engine.adaptive_store import AdaptiveStore
from padspan_engine.bluetooth_live import DATA_KEY as BLUETOOTH_LIVE, BluetoothLive
from padspan_engine.calibration_store import CalibrationStore
from padspan_engine.const import DATA_ADAPTIVE, DATA_CALIBRATION, DATA_MAPS, DATA_SETTINGS, DOMAIN, NOT_LOADED_MESSAGE
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.maps_store import MapsStore
from padspan_engine.settings_store import SettingsStore
from padspan_engine.storage import db, stored
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE

OFFSET, LOST, DISABLED, RESET = (f"padspan_ha/{name}" for name in (
    "scanner_offset_set", "radio_lost_set", "radio_disabled_set", "radio_reset"))
KITCHEN = "02:00:00:5A:5A:11"          # a receiver's source
HALL = "02:00:00:5A:5A:12"
TAG = "02:00:00:5A:5A:21"              # a device that both receivers hear
NOW = "2026-12-24T06:00:00+00:00"


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def _engine(database, tmp_path, *, settings: bool = True) -> Engine:
    """An engine with, with `settings`, the real settings store on its database, and a cached snapshot."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {_DATA_SNAPSHOT_CACHE: (time.monotonic(), {})}
    if settings:
        st = SettingsStore(engine)
        await st.async_load()
        engine.data[DOMAIN][DATA_SETTINGS] = st
    return engine


async def _saved_settings(engine: Engine) -> dict:
    """What the engine's database holds for the settings store."""
    again = SettingsStore(engine)
    await again.async_load()
    return again.data


def _result(reply: messages.Reply):
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


def _refused(reply: messages.Reply) -> tuple[str, str]:
    assert not reply.ok, f"the command sent a result: {reply.result}"
    return reply.code, reply.error


def _cache_kept(engine: Engine) -> bool:
    return _DATA_SNAPSHOT_CACHE in engine.data[DOMAIN]


@pytest.fixture
def fixed_clock(monkeypatch):
    """The engine's clock at NOW, so a mark's time is known."""
    import datetime as dt
    monkeypatch.setattr(clock, "utcnow", lambda: dt.datetime.fromisoformat(NOW))


# ── scanner_offset_set ──────────────────────────────────────────────────

async def test_an_offset_is_kept_rounded_and_limited_and_zero_removes_it(database, tmp_path):
    """New: the offset is rounded to 0.1 dB in the store and limited to ±50 dB, the answer gives the limited value,
    and an offset of 0 removes the receiver's entry. The database holds each change."""
    engine = await _engine(database, tmp_path)
    assert _result(await commands.run(engine, OFFSET, {"source": f" {KITCHEN} ", "offset_db": 3.26})) == {
        "source": KITCHEN, "offset_db": 3.26}
    assert _result(await commands.run(engine, OFFSET, {"source": HALL, "offset_db": -80.0})) == {
        "source": HALL, "offset_db": -50.0}
    assert (await _saved_settings(engine))["scanner_offsets"] == {KITCHEN: 3.3, HALL: -50.0}
    assert _result(await commands.run(engine, OFFSET, {"source": KITCHEN, "offset_db": 0.0})) == {
        "source": KITCHEN, "offset_db": 0.0}
    assert (await _saved_settings(engine))["scanner_offsets"] == {HALL: -50.0}
    assert _cache_kept(engine)


async def test_an_offset_with_no_receiver_is_refused_and_one_with_no_store_is_only_answered(database, tmp_path):
    """New. The schema names `source` with a plain key, so an absent one gets the legacy handler's own refusal. With
    no settings store the legacy handler stored nothing and answered as usual. The bridge's schema gives `offset_db`
    its default of 0."""
    engine = await _engine(database, tmp_path)
    for data in ({}, {"source": "  ", "offset_db": 2.0}):
        assert _refused(await commands.run(engine, OFFSET, data)) == ("invalid_source", "Pick a receiver first.")
    assert (await _saved_settings(engine))["scanner_offsets"] == {}
    bare = await _engine(database, tmp_path, settings=False)
    assert _result(await commands.run(bare, OFFSET, {"source": KITCHEN, "offset_db": 4.0})) == {
        "source": KITCHEN, "offset_db": 4.0}
    assert _result(await commands.run(bare, OFFSET, {"source": KITCHEN})) == {"source": KITCHEN, "offset_db": 0.0}


# ── radio_lost_set and radio_disabled_set ───────────────────────────────

@pytest.mark.parametrize("name,flag,key", [(LOST, "lost", "lost_radios"), (DISABLED, "disabled", "disabled_radios")])
async def test_a_receiver_is_marked_with_its_time_and_unmarked(database, tmp_path, fixed_clock, name, flag, key):
    """New: a mark holds the time of the engine's clock, an unmark removes it, and the database holds each change.
    An absent flag marks, as the legacy handler's `msg.get(flag, True)` did."""
    engine = await _engine(database, tmp_path)
    assert _result(await commands.run(engine, name, {"source": f" {KITCHEN} ", flag: True})) == {
        "ok": True, "source": KITCHEN, flag: True}
    assert _result(await commands.run(engine, name, {"source": HALL})) == {"ok": True, "source": HALL, flag: True}
    assert (await _saved_settings(engine))[key] == {KITCHEN: {"marked_at": NOW}, HALL: {"marked_at": NOW}}
    assert _result(await commands.run(engine, name, {"source": KITCHEN, flag: False})) == {
        "ok": True, "source": KITCHEN, flag: False}
    assert (await _saved_settings(engine))[key] == {HALL: {"marked_at": NOW}}
    assert _cache_kept(engine)


@pytest.mark.parametrize("name,flag", [(LOST, "lost"), (DISABLED, "disabled")])
async def test_a_mark_with_no_receiver_or_no_settings_is_refused(database, tmp_path, name, flag):
    """New: each refusal of the legacy handler, with its code and its sentence, and nothing is stored."""
    engine = await _engine(database, tmp_path)
    assert _refused(await commands.run(engine, name, {flag: True})) == ("invalid_source", "Pick a receiver first.")
    bare = await _engine(database, tmp_path, settings=False)
    assert _refused(await commands.run(bare, name, {"source": KITCHEN, flag: True})) == ("no_settings", NOT_LOADED_MESSAGE)
    saved = await _saved_settings(engine)
    assert not saved.get("lost_radios") and not saved.get("disabled_radios")


# ── radio_reset ─────────────────────────────────────────────────────────

def _reading(source: str, rssi: float) -> dict:
    return {"source": source, "rssi_samples": [rssi], "mean_rssi": rssi}


async def _house(database, tmp_path) -> SimpleNamespace:
    """Each record of KITCHEN and HALL in each of the six places that a reset clears, on the real stores."""
    engine = await _engine(database, tmp_path)
    st = engine.data[DOMAIN][DATA_SETTINGS]
    await st.async_set(scanner_offsets={KITCHEN: 2.0, HALL: -1.0}, lost_radios={KITCHEN: {"marked_at": NOW}},
                       disabled_radios={HALL: {"marked_at": NOW}})
    maps = MapsStore(engine)
    maps.data = {"maps": [{"id": "m1", "receivers": [{"id": "r1", "source": KITCHEN}, {"id": KITCHEN},
                                                     {"id": "r3", "source": HALL}]},
                          {"id": "m2", "receivers": [{"id": "r4", "source": KITCHEN}]}]}
    adaptive = AdaptiveStore(engine)
    await adaptive.async_load()
    adaptive.data["room_fingerprints"] = {"Kitchen": {KITCHEN: -50.0, HALL: -70.0}, "Hall": {HALL: -48.0},
                                          "Office": {KITCHEN: -75.0}}
    cal = CalibrationStore(engine)
    cal.data = {"points": [{"id": "cp_1", "scanner_readings": [_reading(KITCHEN, -55.0), _reading(HALL, -66.0)]},
                           {"id": "cp_2", "scanner_readings": [_reading(KITCHEN, -60.0)]}],
                "model": {"scanner_stats": {KITCHEN: {"n": 2}, HALL: {"n": 1}}, "path_loss": {KITCHEN: {"n": 2.0}}}}
    feed = BluetoothLive(engine)
    feed._seen_by_source = {TAG: {KITCHEN: object(), HALL: object()}, "02:00:00:5A:5A:22": {KITCHEN: object()}}
    cleared: list[str] = []
    engine.data[DOMAIN].update({DATA_MAPS: maps, DATA_ADAPTIVE: adaptive, DATA_CALIBRATION: cal,
                                BLUETOOTH_LIVE: feed,
                                "presence_coordinator": SimpleNamespace(clear_scanner=lambda s: cleared.append(s) or 3)})
    return SimpleNamespace(engine=engine, st=st, maps=maps, adaptive=adaptive, cal=cal, feed=feed, cleared=cleared)


async def test_a_reset_clears_the_receiver_in_each_of_the_six_places_and_nothing_of_another(database, tmp_path):
    """New: on the real stores, each record of KITCHEN goes, each record of HALL stays, the summary counts each
    place, and the database holds each store's change."""
    h = await _house(database, tmp_path)
    out = _result(await commands.run(h.engine, RESET, {"source": f" {KITCHEN} "}))
    assert out == {"ok": True, "source": KITCHEN, "summary": {
        "settings": {"offset_cleared": True, "lost_cleared": True, "disabled_cleared": False},
        "maps": {"receivers_removed": 3},
        "calibration": {"readings_removed": 2, "points_pruned": 1, "model_keys_removed": 2},
        "adaptive": {"room_pairs_removed": 2},
        "presence": {"devices_cleared": 3},
        "bluetooth": {"addresses_cleared": 2}}}
    saved = await _saved_settings(h.engine)
    assert (saved["scanner_offsets"], saved["lost_radios"], saved["disabled_radios"]) == (
        {HALL: -1.0}, {}, {HALL: {"marked_at": NOW}})
    maps_saved = await MapsStore(h.engine).store.async_load()
    assert [[r["id"] for r in m["receivers"]] for m in maps_saved["maps"]] == [["r3"], []]
    cal_again = CalibrationStore(h.engine)
    await cal_again.async_setup_fast()
    assert [(p["id"], [r["source"] for r in p["scanner_readings"]]) for p in cal_again.data["points"]] == [("cp_1", [HALL])]
    assert cal_again.data["model"] == {"scanner_stats": {HALL: {"n": 1}}, "path_loss": {}}
    assert KITCHEN in cal_again.data["cleared"]
    adaptive_again = AdaptiveStore(h.engine)
    await adaptive_again.async_load()
    assert adaptive_again.data["room_fingerprints"] == {"Kitchen": {HALL: -70.0}, "Hall": {HALL: -48.0}, "Office": {}}
    assert h.cleared == [KITCHEN]
    assert list(h.feed._seen_by_source) == [TAG] and list(h.feed._seen_by_source[TAG]) == [HALL]
    assert _cache_kept(h.engine)


async def test_a_reset_with_no_receiver_is_refused_and_one_with_no_stores_clears_what_there_is(database, tmp_path):
    """New. An absent source gets the legacy handler's own refusal, and nothing changes. With no settings, maps,
    learning, solver or feed, the summary holds only the calibration store, which `_get_cal_store` makes on the
    engine's database."""
    h = await _house(database, tmp_path)
    before = copy.deepcopy(h.st.data)
    for data in ({}, {"source": " "}):
        assert _refused(await commands.run(h.engine, RESET, data)) == ("invalid_source", "Pick a receiver first.")
    assert h.st.data == before and h.cleared == [] and len(h.feed._seen_by_source) == 2
    bare = await _engine(database, tmp_path, settings=False)
    out = _result(await commands.run(bare, RESET, {"source": KITCHEN}))
    assert out == {"ok": True, "source": KITCHEN, "summary": {
        "calibration": {"readings_removed": 0, "points_pruned": 0, "model_keys_removed": 0}}}
    assert isinstance(bare.data[DOMAIN][DATA_CALIBRATION], CalibrationStore)
    assert _cache_kept(bare)


async def test_a_calibration_cleanup_that_fails_is_a_warning_and_the_reset_goes_on(database, tmp_path, caplog):
    """New: the legacy handler logged a failed calibration cleanup and cleared the other places."""
    h = await _house(database, tmp_path)

    async def _fails(_source):
        raise RuntimeError("calibration store unreadable")
    h.cal.async_remove_scanner = _fails
    out = _result(await commands.run(h.engine, RESET, {"source": KITCHEN}))
    assert "calibration" not in out["summary"] and out["summary"]["maps"] == {"receivers_removed": 3}
    assert "Radio reset: calibration cleanup failed: calibration store unreadable" in caplog.text
