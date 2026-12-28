# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The errors that are handled quietly on the hot path (quiet_errors.py), by a run.

A handler that catches everything and carries on says so in one line, so the
ones that really fire can be found. A fault in the poll, the smoothing or the
advertisement callback adds one to its count and keeps nothing else.

The linter holds the form of a counting line and of a handler that catches
everything (pyproject.toml, INT001 to INT003, S110 and S112). The part
quiet-sites of tools/conversion/static_checks.py holds that each handler has
its own site name and that SITES lists each one.

Each case came from the legacy file tests/test_quiet_errors.py.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from padspan_engine import bluetooth_live, presence_coordinator
from padspan_engine import quiet_errors as Q
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from tests.engine.test_poll_room_and_presence_fixes import _House


class _BrokenAdvert:
    """An advertisement whose source cannot be read."""

    address = "02:00:00:5A:5A:01"

    @property
    def source(self):
        raise RuntimeError("a made-up fault")


def _poll_with_a_fault() -> None:
    house = _House()
    try:
        house.coord.engine.data[DOMAIN][DATA_SETTINGS].data["presence_poll_interval_s"] = "no number"
        house.poll({})
    finally:
        house.close()


def _smooth_with_a_fault() -> None:
    engine = MagicMock()
    engine.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={"kalman_q": "no number"})}}
    coord = presence_coordinator.PresenceCoordinator(engine)
    coord._pending_room_changes = []
    coord._smooth_room("k", "k", {"k": {"den_radio": -60.0}}, {"den_radio": "Den"})


def _advert_with_a_fault() -> None:
    bluetooth_live.BluetoothLive(MagicMock())._on_adv(_BrokenAdvert())


def _record_with_a_fault() -> None:
    record = bluetooth_live._service_info_to_record(SimpleNamespace(
        address="02:00:00:5A:5A:01", source="den_radio", rssi=-60, manufacturer_data=7))
    assert record["address"] == "02:00:00:5A:5A:01" and record["manufacturer_data"] == {}


@pytest.mark.parametrize("site, run", [
    ("presence:poll_interval", _poll_with_a_fault), ("presence:smooth_kalman_settings", _smooth_with_a_fault),
    ("ble:on_adv", _advert_with_a_fault), ("ble:record_manufacturer", _record_with_a_fault)])
def test_a_fault_on_the_hot_path_adds_one_to_its_count_and_nothing_else(site, run, caplog):
    """The poll, the smoothing, the advertisement callback and its record each go on after a fault. The helper `note`
    also keeps the error's text and its time, which costs more. On the hot path only the count changes."""
    assert site not in Q.COUNTS, "a name never counted before must not raise"
    with caplog.at_level(logging.INFO):
        run()
    kept = {row["site"]: row for row in Q.listing()}
    assert kept[site] == {"site": site, "count": 1, "type": "", "text": "", "at": None}
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING] == []
