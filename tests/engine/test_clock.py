# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's clock gives the home's local time under the names of Home Assistant's `dt_util` (clock.py)."""
from __future__ import annotations

import datetime as dt

import pytest

from padspan_engine import clock, inputs
from padspan_engine.context import Engine
from padspan_engine.storage import db

# 2026-07-01 12:00:00 UTC and 2026-01-15 12:00:00 UTC: one time in summer and one in winter.
SUMMER, WINTER = 1_782_907_200.0, 1_768_478_400.0


@pytest.fixture(autouse=True)
def _zone_as_it_was(monkeypatch):
    monkeypatch.setattr(clock, "DEFAULT_TIME_ZONE", clock.UTC)


def test_the_two_times_are_what_the_comment_says() -> None:
    assert clock.utc_from_timestamp(SUMMER) == dt.datetime(2026, 7, 1, 12, 0, tzinfo=dt.timezone.utc)
    assert clock.utc_from_timestamp(WINTER) == dt.datetime(2026, 1, 15, 12, 0, tzinfo=dt.timezone.utc)


def test_before_the_bridge_names_a_zone_the_local_time_is_utc() -> None:
    local = clock.as_local(clock.utc_from_timestamp(SUMMER))
    assert (local.hour, local.utcoffset()) == (12, dt.timedelta(0))


def test_the_local_time_follows_the_homes_zone_with_its_summer_time() -> None:
    assert clock.set_time_zone("Europe/Berlin")
    summer, winter = clock.as_local(clock.utc_from_timestamp(SUMMER)), clock.as_local(clock.utc_from_timestamp(WINTER))
    assert (summer.hour, summer.utcoffset()) == (14, dt.timedelta(hours=2))
    assert (winter.hour, winter.utcoffset()) == (13, dt.timedelta(hours=1))
    # As Home Assistant's as_local: a time in the zone already comes back as it is, and a time with no zone counts
    # as local.
    assert clock.as_local(summer) is summer
    naive = clock.as_local(dt.datetime(2026, 7, 1, 9, 30))
    assert (naive.hour, naive.minute, naive.utcoffset()) == (9, 30, dt.timedelta(hours=2))


def test_a_name_that_is_no_zone_leaves_the_zone_as_it_was() -> None:
    assert clock.set_time_zone("America/Chicago")
    for wrong in ("Nowhere/At_All", "", None, 7, "../etc/passwd"):
        assert not clock.set_time_zone(wrong), f"{wrong!r} was taken as a zone"
    assert str(clock.DEFAULT_TIME_ZONE) == "America/Chicago"


def test_the_home_input_sets_the_zone_and_keeps_each_setting_that_a_later_message_leaves_out(tmp_path) -> None:
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    try:
        engine = Engine(database=connection, data_dir=tmp_path / "data")
        assert inputs.apply(engine, "home", {"time_zone": "Europe/Berlin", "unit_system": "metric", "language": "de", "other": 1})
        assert engine.home == {"time_zone": "Europe/Berlin", "unit_system": "metric", "language": "de"}
        assert inputs.apply(engine, "home", {"time_zone": "Nowhere/At_All", "language": "en"})
        assert engine.home["language"] == "en" and engine.home["unit_system"] == "metric"
        assert str(clock.DEFAULT_TIME_ZONE) == "Europe/Berlin", "a wrong zone name changed the clock's zone"
    finally:
        connection.close()
