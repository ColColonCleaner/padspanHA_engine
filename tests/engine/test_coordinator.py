# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The holder under the key `coordinator` in the engine (coordinator.py): the config entry's values, the saved room
list and the health times.

Each case is new. The legacy setup of the config entry made the holder, copied the config entry's values into it,
restored the saved room list from the settings and made a room of the model for each room of that list. In the
engine the start does the same (start.py), and the config entry's values come in the bridge's input
`bridge_settings`. The holder has no field for the cloud hub's key.
"""
from __future__ import annotations

import dataclasses
import re

import pytest

from padspan_engine import coordinator, inputs, start
from padspan_engine.const import DATA_COORDINATOR, DATA_MODEL, DATA_SETTINGS, DEFAULT_SCAN_INTERVAL, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.coordinator import PadSpanCoordinator
from padspan_engine.storage import db, stored

FIELDS = ["status", "cloud_enabled", "cloud_reachable", "hub_url", "scan_interval", "devices", "room_tag_map", "test_presence",
          "last_success", "last_error"]


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    (tmp_path / "config" / ".storage").mkdir(parents=True)
    yield Engine(database=connection, data_dir=tmp_path / "data", config_dir=tmp_path / "config")
    stored.Store.waiting.clear()
    connection.close()


def test_the_holder_gives_the_ten_legacy_fields_and_has_no_field_for_a_credential() -> None:
    holder = PadSpanCoordinator()
    assert list(holder.as_dict()) == FIELDS
    assert holder.as_dict() == {
        "status": "local_only", "cloud_enabled": False, "cloud_reachable": False, "hub_url": "",
        "scan_interval": DEFAULT_SCAN_INTERVAL, "devices": [], "room_tag_map": {}, "test_presence": False,
        "last_success": None, "last_error": None}
    names = {item.name for item in dataclasses.fields(PadSpanCoordinator)}
    assert not [name for name in names if "key" in name or "token" in name or "secret" in name or "password" in name], names
    assert set(messages.BRIDGE_SETTINGS_KEYS) == {"scan_interval", "enable_cloud", "hub_url"} <= names


def test_the_config_entrys_values_take_the_legacy_kinds_and_an_absent_one_keeps_its_value() -> None:
    holder = PadSpanCoordinator()
    holder.take_config({"scan_interval": "45", "enable_cloud": 1, "hub_url": None})
    assert (holder.scan_interval, holder.enable_cloud, holder.hub_url) == (45, True, "")
    holder.take_config({"hub_url": "https://hub.example"})
    assert (holder.scan_interval, holder.enable_cloud, holder.hub_url) == (45, True, "https://hub.example")
    # A scan interval that is no number keeps the last one, and a key that the contract does not name changes nothing.
    holder.take_config({"scan_interval": "soon", "enable_cloud": False, "other": 7})
    assert (holder.scan_interval, holder.enable_cloud) == (45, False) and not hasattr(holder, "other")


async def test_the_start_makes_the_holder_with_the_saved_room_list_and_a_room_for_each_of_its_rooms(engine) -> None:
    # The bridge's values came before the start, and the settings hold a saved room list from an earlier run.
    inputs.apply(engine, "bridge_settings", {"scan_interval": 20, "enable_cloud": True, "hub_url": "https://hub.example"})
    first = await start.start(engine)
    assert first.failed == {}
    await engine.data[DOMAIN][DATA_SETTINGS].async_set(
        room_tag_map={"Kitchen": ["ble:02:00:00:5A:5A:71", 7], "Hall": ("ble:02:00:00:5A:5A:72",), "Den": "no list"})
    engine.data[DOMAIN].pop(DATA_COORDINATOR)
    engine.data[DOMAIN].pop(DATA_MODEL)
    started = await start.start(engine)
    assert started.failed == {} and "coordinator" in started.ready
    holder = engine.data[DOMAIN][DATA_COORDINATOR]
    assert isinstance(holder, PadSpanCoordinator)
    assert (holder.scan_interval, holder.enable_cloud, holder.hub_url) == (20, True, "https://hub.example")
    # Each key as text, and a room whose value is no list is left out, as the legacy restore did.
    assert holder.room_tag_map == {"Kitchen": ["ble:02:00:00:5A:5A:71", "7"], "Hall": ["ble:02:00:00:5A:5A:72"]}
    assert set(engine.data[DOMAIN][DATA_MODEL].room_meta()) >= {"Kitchen", "Hall"}
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", holder.last_success) and holder.last_error is None
    # A later message of the bridge reaches the holder at once.
    inputs.apply(engine, "bridge_settings", {"scan_interval": 60})
    assert (holder.scan_interval, holder.enable_cloud) == (60, True)


async def test_the_status_read_gives_the_holder_as_its_one_entry_and_no_entry_before_the_start(engine) -> None:
    assert coordinator.status_get(engine) == {"entries": []}
    await start.start(engine)
    holder = engine.data[DOMAIN][DATA_COORDINATOR]
    assert coordinator.status_get(engine) == {"entries": [holder.as_dict()]}
    assert holder.as_dict()["status"] == "local_only" and holder.as_dict()["room_tag_map"] == {}
