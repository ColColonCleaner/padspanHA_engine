# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each input message of the contract reaches the engine module that holds its fact (inputs.py, ripple_kinds.py)."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from padspan_engine import bluetooth_live, clock, coordinator, inputs, licence, ripple_kinds, robot_links
from padspan_engine.const import DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.ingest import Ingest
from padspan_engine.storage import db

LEGACY_RIPPLE = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "ripple.py"


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    connection.close()


def test_each_input_kind_of_the_contract_is_taken_or_is_named_as_not_yet_taken() -> None:
    assert sorted((*inputs.TAKEN, *inputs.NOT_YET)) == sorted(messages.INPUT_KINDS)
    assert not set(inputs.TAKEN) & set(inputs.NOT_YET)


def test_each_taken_kind_reaches_its_module_and_no_other_kind_is_taken(engine, monkeypatch) -> None:
    ingest = Ingest(bluetooth_live.BluetoothLive(engine))
    data = {
        "areas": {"areas": [{"id": "hall", "name": "Hall"}], "floors": [{"floor_id": "ground", "name": "Ground"}]},
        "entity_states": {"states": [{"entity_id": "binary_sensor.hall_motion", "state": "on"}]},
        "devices": {"devices": [{"id": "dev-1", "name": "hall-proxy"}]},
        "entities": {"entities": [{"entity_id": "binary_sensor.hall_motion", "device_id": "dev-1"}]},
        "receivers": {"receivers": [{"source": "0A:00:00:5A:5A:11", "name": "hall-proxy"}], "callbacks": True, "per_address": True},
        "ripple": {"kinds": {"binary_sensor.hall_motion": "room"}},
        "home": {"time_zone": "Europe/Berlin", "language": "de"},
        "phone_keys": {"keys": [{"irk": "000102030405060708090a0b0c0d0e0f", "name": "Example Phone", "source": "mobile_app"}]},
        "config_entries": {"entries": [{"entry_id": "entry-app", "domain": "mobile_app", "title": "Example Phone",
                                        "data": {"model": "Example Model"}}]},
        "alert_rules": {"rules": [{"key": "0A:00:00:5A:5A:21", "on_room_change": True, "has_target": True}]},
        "bridge_settings": {"scan_interval": 45, "enable_cloud": True, "hub_url": "https://hub.example"},
        "features": {"tier": "bright", "addons": ["maps"]},
        "robots": {"robots": [{"id": "robot-1", "link": {"map_id": "rv1", "robot_map_id": "robot-map-7"}}]},
    }
    monkeypatch.setattr(clock, "DEFAULT_TIME_ZONE", clock.UTC)       # the clock's zone is as it was after this test
    assert sorted(data) == sorted(inputs.TAKEN)
    for kind in inputs.TAKEN:
        assert inputs.apply(engine, kind, data[kind], ingest), f"the kind {kind} was not taken"
    assert engine.areas.async_get_area("hall").name == "Hall" and len(engine.floors.async_list_floors()) == 1
    assert engine.states.get("binary_sensor.hall_motion").state == "on"
    assert engine.devices.async_get("dev-1").name == "hall-proxy"
    assert engine.entities.async_get("binary_sensor.hall_motion").device_id == "dev-1"
    assert [r.source for r in ingest.live.receivers] == ["0A:00:00:5A:5A:11"] and ingest.live.gives_every_packet()
    assert ripple_kinds.kinds(engine) == {"binary_sensor.hall_motion": "room"}
    assert engine.home == {"time_zone": "Europe/Berlin", "language": "de"} and str(clock.DEFAULT_TIME_ZONE) == "Europe/Berlin"
    assert engine.data[DOMAIN]["phone_keys"]["keys"][0]["name"] == "Example Phone"
    assert [e.data for e in engine.config_entries.async_entries("mobile_app")] == [{"model": "Example Model"}]
    assert engine.data[DOMAIN]["alerts"].get_config("0A:00:00:5A:5A:21")["on_room_change"] is True
    # No holder exists before the engine's start, so the config entry's values wait for it in the object table.
    assert engine.data[DOMAIN][coordinator.BRIDGE_SETTINGS] == data["bridge_settings"]
    assert licence.hass_tier(engine) == "bright" and licence.hass_addon_allowed(engine, "maps")
    assert [r.data for r in robot_links.loaded(engine)] == [{"link": {"map_id": "rv1", "robot_map_id": "robot-map-7"}}]
    for kind in inputs.NOT_YET:
        assert not inputs.apply(engine, kind, {}, ingest)
    assert not inputs.apply(engine, "no such kind", {}, ingest)
    assert not inputs.apply(engine, "receivers", data["receivers"]), "the receivers went somewhere with no ingest"


def test_the_ripple_input_gives_the_legacy_read_its_map_and_a_wrong_entry_is_left_out(engine) -> None:
    assert ripple_kinds.kinds(engine) == {}, "with no input, each caller reads a Ripple sensor as any other motion sensor"
    ripple_kinds.take_input(engine, {"kinds": {"binary_sensor.den": "room", "binary_sensor.den_switch": "device",
                                               "binary_sensor.den_line": "line", "binary_sensor.den_other": "window", 7: "room"}})
    found = ripple_kinds.kinds(engine)
    assert found == {"binary_sensor.den": "room", "binary_sensor.den_switch": "device", "binary_sensor.den_line": "line", "7": "room"}
    # The legacy rule of each caller: a switch's or a line's motion is kept out, and a room's motion and any other
    # motion sensor count.
    area_entities = {"binary_sensor.den", "binary_sensor.den_switch", "binary_sensor.den_line", "binary_sensor.den_pir"}
    assert {e for e in area_entities if found.get(e) not in ripple_kinds.KEPT_OUT} == {"binary_sensor.den", "binary_sensor.den_pir"}
    # The read gives a copy, so a caller cannot change the engine's map.
    found["binary_sensor.den"] = "line"
    assert ripple_kinds.kinds(engine)["binary_sensor.den"] == "room"
    # A new message is whole: PadSpan stopped reading Ripple.
    ripple_kinds.take_input(engine, {"kinds": {}})
    assert ripple_kinds.kinds(engine) == {} and engine.data[DOMAIN][ripple_kinds.DATA_KEY] == {}
    ripple_kinds.take_input(engine, {"kinds": "no map"})
    assert ripple_kinds.kinds(engine) == {}


def test_the_legacy_ripple_module_takes_the_three_words_from_the_engines_module() -> None:
    """Each word has one place. The legacy module stays with the bridge, and it defines none of the names again."""
    tree = ast.parse(LEGACY_RIPPLE.read_text(encoding="utf-8"))
    defined = {target.id for node in tree.body if isinstance(node, ast.Assign) for target in ast.walk(node) if isinstance(target, ast.Name)
               and isinstance(target.ctx, ast.Store)}
    assert not defined & {"ROOM", "DEVICE", "LINE", "KEPT_OUT"}
    imported = {alias.name for node in tree.body if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("ripple_kinds")
                for alias in node.names}
    assert imported == {"ROOM", "DEVICE", "LINE", "KEPT_OUT"}
    assert (ripple_kinds.ROOM, ripple_kinds.DEVICE, ripple_kinds.LINE, ripple_kinds.KEPT_OUT) == ("room", "device", "line", ("device", "line"))
