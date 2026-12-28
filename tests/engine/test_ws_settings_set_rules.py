# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The legacy rules of single engine keys of settings_set (ws_settings.py), ported from the legacy test files.

Each case runs the engine's command on the real stores of the engine's start, on an SQLite database in `tmp_path`
(tests/engine/ws_fabric_commands.py, house). Each message holds the engine's keys alone, in the form that the bridge's
schema gives. tests/engine/test_ws_settings_set_rules_part2.py holds the rest.
"""
from __future__ import annotations

import asyncio
import math
import time
from types import SimpleNamespace
from typing import Any

import pytest

from padspan_engine import onboarding
from padspan_engine import ws_settings as W
from padspan_engine.calibration_store import train_in_executor
from padspan_engine.const import DATA_CALIBRATION, DATA_OBJECTS, DATA_SETTINGS, DOMAIN
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE, SETTINGS_LIST_MAX

from tests.engine.ws_fabric_commands import P, call, counting, house, opened, saves  # noqa: F401

SET = P + "settings_set"
_A, _B = "02:00:00:5A:5A:01", "02:00:00:5A:5A:02"
_C = "IBEACON:5A5A5A5A:1:2"
_TAG_NAME = "Den tag"


def settings(engine):
    return engine.data[DOMAIN][DATA_SETTINGS]


def objects(engine):
    return engine.data[DOMAIN][DATA_OBJECTS]


def heard(monkeypatch) -> None:
    """The Bluetooth feed's snapshot hears the tag `_A` with a name, and `_B` with none."""
    live = SimpleNamespace(get_snapshot=lambda **kw: {"advertisements": [
        {"address": _A, "name": _TAG_NAME}, {"address": _B, "name": ""}]})
    monkeypatch.setattr(W, "get_bluetooth_live", lambda engine: live)


def cleared_keys(engine, monkeypatch) -> list[str]:
    """Each key whose object state the solver clears from now on."""
    cleared: list[str] = []
    monkeypatch.setattr(engine.data[DOMAIN]["presence_coordinator"], "clear_object_state", cleared.append, raising=False)
    return cleared


# ── Follow and Unfollow of one key ───────────────────────────────────────────

async def test_a_follow_joins_the_list_held_and_keeps_every_other_key(house, monkeypatch) -> None:
    """Ported. tests/test_follow_one_key.py, test_a_follow_joins_the_list_held_and_keeps_every_other_key."""
    heard(monkeypatch)
    settings(house).data["followed_addrs"] = [_B, _C]
    out = await call(house, SET, follow_add=[_A.lower()])
    assert "error" not in out
    assert settings(house).data["followed_addrs"] == [_B, _C, _A]
    assert objects(house).get_label(_A) == _TAG_NAME


async def test_an_unfollow_takes_out_its_key_only(house, monkeypatch) -> None:
    """Ported. tests/test_follow_one_key.py, test_an_unfollow_takes_out_its_key_only."""
    cleared = cleared_keys(house, monkeypatch)
    settings(house).data["followed_addrs"] = [_A, _B, _C]
    await call(house, SET, follow_remove=[_B.lower()])
    assert settings(house).data["followed_addrs"] == [_A, _C]
    assert cleared == [_B]


async def test_a_full_list_keeps_every_key_and_takes_no_more(house, monkeypatch) -> None:
    """Ported. tests/test_follow_one_key.py, test_a_full_list_keeps_every_key_and_takes_no_more. The merged list
    holds to the limit of a whole list sent (ws_common.SETTINGS_LIST_MAX)."""
    heard(monkeypatch)
    full = [f"DEVICE_TRACKER.TAG_{i}" for i in range(SETTINGS_LIST_MAX)]
    settings(house).data["followed_addrs"] = list(full)
    out = await call(house, SET, follow_add=[_A])
    assert "error" not in out
    assert settings(house).data["followed_addrs"] == full
    settings(house).data["followed_addrs"] = list(full)
    await call(house, SET, follow_remove=[full[0]], follow_add=[_A])
    assert settings(house).data["followed_addrs"] == full[1:] + [_A]


async def test_following_one_already_followed_changes_nothing(house, monkeypatch) -> None:
    """Ported. tests/test_follow_one_key.py, test_following_one_already_followed_changes_nothing. No object is
    labelled and no object state is cleared."""
    heard(monkeypatch)
    cleared = cleared_keys(house, monkeypatch)
    settings(house).data["followed_addrs"] = [_A, _B]
    await call(house, SET, follow_add=[_A])
    assert settings(house).data["followed_addrs"] == [_A, _B]
    assert objects(house).get(_A) is None and objects(house).get(_B) is None and cleared == []


async def test_a_whole_list_is_still_taken_as_sent(house) -> None:
    """Ported. tests/test_follow_one_key.py, test_a_whole_list_is_still_taken_as_sent."""
    settings(house).data["followed_addrs"] = [_B, _C]
    await call(house, SET, followed_addrs=[_A.lower()])
    assert settings(house).data["followed_addrs"] == [_A]


# ── The first Showcase look of a forested home ───────────────────────────────

@pytest.mark.parametrize("home, want", [
    ({"country": "AT", "latitude": 47.0, "longitude": 13.0}, True),
    ({"country": " fi ", "latitude": 61.0, "longitude": 25.0}, True),
    ({"country": "US", "latitude": 45.0, "longitude": -123.0}, True),
    ({"country": "CA", "latitude": 49.0, "longitude": -124.0}, True),
    ({"country": "US", "latitude": 46.0, "longitude": -118.0}, False),
    ({"country": "US", "latitude": 36.0, "longitude": -121.0}, False),
    ({"country": "CA", "latitude": 45.0, "longitude": -75.0}, False),
    ({"country": "NZ", "latitude": -41.0, "longitude": 174.0}, False),
    ({"country": None, "latitude": 48.0, "longitude": -122.5}, True),
    ({"country": None, "latitude": None, "longitude": None}, False),
])
def test_what_counts_as_forested(home, want) -> None:
    """Ported. tests/test_showcase_forest_default.py, test_what_counts_as_forested. The engine reads the input
    `home` as a dict, where the legacy form read Home Assistant's config."""
    assert W._forested_home(home) is want


def showcase_house(engine, country="AT", lat=47.0, lon=13.0, **stored) -> None:
    """The home's place, and the Showcase settings as a new home stores them."""
    engine.home.clear()
    engine.home.update(country=country, latitude=lat, longitude=lon)
    settings(engine).data.update(lights_showcase=False, lights_showcase_theme="classic", lights_showcase_seen=False)
    settings(engine).data.update(stored)


async def test_the_first_time_showcase_goes_on_a_forested_home_starts_on_the_forest(house) -> None:
    """Ported. tests/test_showcase_forest_default.py,
    test_the_first_time_showcase_goes_on_a_forested_home_starts_on_the_forest."""
    showcase_house(house)
    await call(house, SET, lights_showcase=True)
    st = settings(house).data
    assert st["lights_showcase"] is True and st["lights_showcase_theme"] == "west_coast_forest"


async def test_elsewhere_it_stays_classic(house) -> None:
    """Ported. tests/test_showcase_forest_default.py, test_elsewhere_it_stays_classic."""
    showcase_house(house, country="NZ", lat=-41.0, lon=174.0)
    await call(house, SET, lights_showcase=True)
    st = settings(house).data
    assert st["lights_showcase_theme"] == "classic" and st["lights_showcase_seen"] is True


async def test_a_theme_someone_has_is_never_replaced(house) -> None:
    """Ported. tests/test_showcase_forest_default.py, test_a_theme_someone_has_is_never_replaced."""
    showcase_house(house, lights_showcase_theme="hygge")
    await call(house, SET, lights_showcase=True)
    assert settings(house).data["lights_showcase_theme"] == "hygge"


async def test_a_theme_sent_with_the_switch_wins(house) -> None:
    """Ported. tests/test_showcase_forest_default.py, test_a_theme_sent_with_the_switch_wins."""
    showcase_house(house)
    await call(house, SET, lights_showcase=True, lights_showcase_theme="classic")
    assert settings(house).data["lights_showcase_theme"] == "classic"


async def test_someone_already_on_showcase_keeps_classic_even_after_turning_it_off_and_on(house) -> None:
    """Ported. tests/test_showcase_forest_default.py,
    test_someone_already_on_showcase_keeps_classic_even_after_turning_it_off_and_on."""
    showcase_house(house, lights_showcase=True)
    await call(house, SET, lights_showcase=False)
    await call(house, SET, lights_showcase=True)
    assert settings(house).data["lights_showcase_theme"] == "classic"


async def test_going_back_to_classic_stays_classic(house) -> None:
    """Ported. tests/test_showcase_forest_default.py, test_going_back_to_classic_stays_classic."""
    showcase_house(house)
    await call(house, SET, lights_showcase=True)
    await call(house, SET, lights_showcase_theme="classic")
    await call(house, SET, lights_showcase=False)
    await call(house, SET, lights_showcase=True)
    assert settings(house).data["lights_showcase_theme"] == "classic"


# ── The Random Forest after a switch or an excluded receiver ─────────────────

_RECEIVERS = {"Den": (0.0, 0.0), "Hall": (7.0, 0.0), "Loft": (3.0, 5.0)}
_ROOMS = ("Den", "Hall", "Loft")


def _spot(i: int) -> dict:
    """A made-up calibration point with a reading from each receiver."""
    x, y = (i % 3) * 2.0, (i // 3) * 2.0
    readings = []
    for src, (sx, sy) in _RECEIVERS.items():
        rssi = -55.0 - 18.0 * math.log10(1.0 + math.hypot(x - sx, y - sy))
        readings.append({"source": src, "rssi_samples": [rssi, rssi - 2, rssi + 2, rssi]})
    return {"map_id": "", "x_m": x, "y_m": y, "room": _ROOMS[i % 3], "label": f"spot {i}", "duration_s": 10,
            "scanner_readings": readings}


def forest_house(engine, monkeypatch, algorithm: str, n_points: int = 6) -> tuple[Any, list[list[str]]]:
    """The house's calibration store with `n_points` points, trained in the engine's worker with no gap between
    trainings. The second value lists the point labels of each training."""
    cal = engine.data[DOMAIN][DATA_CALIBRATION]
    settings(engine).data["positioning_algorithm"] = algorithm
    monkeypatch.setattr(cal, "_rf_gap_s", 0.0)
    monkeypatch.setattr(cal, "_rf_trainer", train_in_executor)
    cal.data["points"] = [cal._clean_point(_spot(i)) for i in range(n_points)]
    trainings: list[list[str]] = []

    async def _job(fn, *args):
        if getattr(fn, "__name__", "") == "train":
            trainings.append(sorted(p["label"] for p in args[0]))
        return fn(*args)

    monkeypatch.setattr(engine, "async_add_executor_job", _job)
    return cal, trainings


async def settle(cal) -> None:
    """The forest's background task finished."""
    if cal._rf_task is not None:
        await asyncio.wait_for(cal._rf_task, 60)


async def test_switching_to_rf_trains_with_the_new_setting(house, monkeypatch) -> None:
    """Ported. tests/test_rf_background.py, test_switching_to_rf_trains_with_the_new_setting."""
    cal, trainings = forest_house(house, monkeypatch, "knn")
    await call(house, SET, positioning_algorithm="rf")
    assert settings(house).data["positioning_algorithm"] == "rf"
    await settle(cal)
    assert len(trainings) == 1 and cal.rf_trained and cal.rf_state == "ready"


async def test_switching_to_knn_or_saving_other_settings_trains_nothing(house, monkeypatch) -> None:
    """Ported. tests/test_rf_background.py, test_switching_to_knn_or_saving_other_settings_trains_nothing."""
    cal, trainings = forest_house(house, monkeypatch, "knn")
    for msg in ({"positioning_algorithm": "knn"}, {"excluded_scanners": ["Loft"]}):
        await call(house, SET, **msg)
    await settle(cal)
    assert trainings == [] and cal.rf_stale


async def test_excluding_a_scanner_with_rf_retrains_without_it(house, monkeypatch) -> None:
    """Ported. tests/test_rf_background.py, test_excluding_a_scanner_with_rf_retrains_without_it."""
    cal, trainings = forest_house(house, monkeypatch, "rf")
    cal.rf_train_if_used()
    await settle(cal)
    assert "Loft" in cal._rf._sources
    await call(house, SET, excluded_scanners=["Loft"])
    await settle(cal)
    assert len(trainings) == 2 and "Loft" not in cal._rf._sources


# ── A data mode chosen during a new install's first steps ────────────────────

_RADIO = {"source": "02:00:00:5A:5A:10", "name": "Den proxy", "area_name": "Den"}


async def test_choosing_a_mode_first_is_never_overridden(house, monkeypatch) -> None:
    """Ported. tests/test_live_first.py, test_choosing_a_mode_first_is_never_overridden."""
    st = settings(house)
    st.data["onboarding"] = {"setup_ts": time.time(), "live_first": "pending"}
    out = await call(house, SET, data_mode="sample")
    assert "error" not in out
    assert st.data["data_mode"] == "sample" and st.data["onboarding"]["live_first"] == "chosen"
    tasks: list = []
    monkeypatch.setattr(house, "async_create_task", lambda coro, *a, **kw: tasks.append(coro))
    onboarding.note_snapshot(house, {"ble": {"radios": [_RADIO]}, "objects": {"list": []}})
    for task in tasks:
        await task
    assert st.data["data_mode"] == "sample" and st.data["onboarding"]["live_first"] == "chosen"


async def test_a_mode_set_after_the_switch_leaves_the_record_alone(house) -> None:
    """Ported. tests/test_live_first.py, test_a_mode_set_after_the_switch_leaves_the_record_alone."""
    st = settings(house)
    st.data["onboarding"] = {"setup_ts": 1.0, "live_first": "switched"}
    out = await call(house, SET, data_mode="sample")
    assert "error" not in out
    assert st.data["data_mode"] == "sample" and st.data["onboarding"]["live_first"] == "switched"


async def test_an_install_from_before_choosing_a_mode_gets_no_record(house) -> None:
    """Ported. tests/test_live_first.py, test_an_install_from_before_choosing_a_mode_gets_no_record."""
    st = settings(house)
    st.data.pop("onboarding", None)
    out = await call(house, SET, data_mode="live")
    assert "error" not in out
    assert st.data["data_mode"] == "live" and "onboarding" not in st.data


# ── Things nobody carries keep their room ────────────────────────────────────

async def test_settings_set_takes_it_clamped(house) -> None:
    """Ported. tests/test_thing_away.py, test_settings_set_takes_it_clamped. The schema's vol.Coerce(float) gives
    each value as a float, so the text "12.5" arrives as 12.5. The schema refuses the text "x", so it has no engine
    form. The check that the schema takes the key stays with the bridge."""
    for sent, kept in ((3.0, 3.0), (12.5, 12.5), (0.0, 0.0), (-4.0, 0.0), (0.1, 0.5), (500.0, 48.0)):
        out = await call(house, SET, thing_away_timeout_h=sent)
        assert "error" not in out, sent
        assert settings(house).data["thing_away_timeout_h"] == kept, sent


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
async def test_settings_set_refuses_hours_that_are_not_a_finite_number(house, monkeypatch, value) -> None:
    """Ported. tests/test_thing_away.py, test_settings_set_refuses_hours_that_are_not_a_finite_number. The schema's
    vol.Coerce(float) turns the texts "nan", "inf" and "-inf" into these floats. Refused by name, and nothing is
    saved, counted or dropped."""
    assert "thing_away_timeout_h" in W._NUMBER_KEYS
    st = settings(house)
    st.data["thing_away_timeout_h"] = 6
    written = saves(monkeypatch)
    counts = counting(house)
    house.data[DOMAIN][_DATA_SNAPSHOT_CACHE] = {"a": "cached"}
    out = await call(house, SET, thing_away_timeout_h=value)
    assert out == {"error": "invalid", "message": "thing_away_timeout_h must be a finite number"}
    assert written == [] and counts == {} and house.data[DOMAIN][_DATA_SNAPSHOT_CACHE] == {"a": "cached"}
    assert st.data["thing_away_timeout_h"] == 6
