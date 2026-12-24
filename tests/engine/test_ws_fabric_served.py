# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine serves each of the first eleven commands of the fabric (ws_fabric.py), and each one refuses a field
that it needs and does not get. Each case here is new.

The bridge checks each command's schema before it forwards the command, so these cases hold what the engine adds:
a field that the legacy schema marks `vol.Required` (x_m and y_m) is read with `field_of`, and its absence or a
wrong kind answers `invalid_format`. A field that the legacy schema names with no marker is optional to voluptuous, so
the handler reads it as the legacy handler did: an absent one gets the legacy handler's own refusal, and a value of
another kind fails the command with a reply that names the error. A missing model store gets the legacy refusal
no_model from each command.
"""
from __future__ import annotations

import pytest

from padspan_engine import commands
from padspan_engine.command_registry import INVALID
from padspan_engine.const import DATA_MODEL, DOMAIN, NOT_LOADED_MESSAGE

from tests.engine.ws_fabric_commands import (BEACON_HEIGHT, BEACON_REMOVE, BEACON_SET, ELEVEN, LIGHT_HEIGHT,  # noqa: F401
                                             LIGHT_REMOVE, LIGHT_SET, ROOM_ADD, ROOM_REMOVE, SCANNER_REMOVE,
                                             SCANNER_SET, SYNC_MODE, house, model, opened)

# A message that each command takes, with the field that names the thing.
VALID = {
    SCANNER_REMOVE: {"source": "AA:BB"},
    LIGHT_SET: {"entity_id": "light.den", "x_m": 1.0, "y_m": 2.0},
    LIGHT_HEIGHT: {"entity_id": "light.den", "z_m": 1.0},
    LIGHT_REMOVE: {"entity_id": "light.den"},
    BEACON_SET: {"key": "ble:aa", "x_m": 1.0, "y_m": 2.0},
    BEACON_HEIGHT: {"key": "ble:aa", "z_m": 1.0},
    BEACON_REMOVE: {"key": "ble:aa"},
    ROOM_ADD: {"room": "Den"},
    ROOM_REMOVE: {"room": "Den"},
    SYNC_MODE: {"mode": "manual"},
    SCANNER_SET: {"source": "AA:BB", "x_m": 1.0, "y_m": 2.0},
}
# The field that names the thing, which the legacy schema gives with no marker.
NAMED_BY = {SCANNER_REMOVE: "source", LIGHT_SET: "entity_id", LIGHT_HEIGHT: "entity_id", LIGHT_REMOVE: "entity_id",
            BEACON_SET: "key", BEACON_HEIGHT: "key", BEACON_REMOVE: "key", ROOM_ADD: "room", ROOM_REMOVE: "room",
            SYNC_MODE: "mode", SCANNER_SET: "source"}
# The commands whose legacy schema marks x_m and y_m as required.
METRES = (LIGHT_SET, BEACON_SET, SCANNER_SET)


def test_each_of_the_eleven_commands_is_served() -> None:
    for name in ELEVEN:
        assert name in commands.COMMANDS, name
        assert commands.COMMANDS[name].__module__ == "padspan_engine.ws_fabric", name
    assert set(VALID) == set(ELEVEN) == set(NAMED_BY)


@pytest.mark.parametrize("name", METRES)
@pytest.mark.parametrize("field", ["x_m", "y_m"])
@pytest.mark.parametrize("value", [None, "1.5", True], ids=["absent", "text", "bool"])
async def test_a_required_position_that_is_absent_or_of_another_kind_is_refused(house, name, field, value) -> None:
    msg = {k: v for k, v in VALID[name].items() if k != field}
    if value is not None:
        msg[field] = value
    before = (model(house).light_positions_m(), model(house).beacon_positions_m(), model(house).scanner_positions_m())
    reply = await commands.run(house, name, msg)
    assert (reply.ok, reply.code, reply.error) == (False, INVALID, f"the command needs the field {field}")
    assert (model(house).light_positions_m(), model(house).beacon_positions_m(), model(house).scanner_positions_m()) == before


@pytest.mark.parametrize("name", ELEVEN)
async def test_a_command_without_the_field_that_names_the_thing_gets_the_legacy_refusal(house, name) -> None:
    msg = {k: v for k, v in VALID[name].items() if k != NAMED_BY[name]}
    if name in (LIGHT_HEIGHT, BEACON_HEIGHT):
        msg.pop("z_m")
    reply = await commands.run(house, name, msg)
    assert not reply.ok and reply.code == "invalid", (reply.code, reply.error)


@pytest.mark.parametrize("name", [n for n in ELEVEN if n not in (LIGHT_HEIGHT, BEACON_HEIGHT)])
async def test_a_command_with_a_name_of_another_kind_fails_with_a_reply(house, name) -> None:
    reply = await commands.run(house, name, {**VALID[name], NAMED_BY[name]: 5})
    assert not reply.ok and reply.code == commands.FAILED and "AttributeError" in reply.error


@pytest.mark.parametrize("name", ELEVEN)
async def test_each_command_refuses_while_the_model_store_is_missing(house, name) -> None:
    house.data[DOMAIN].pop(DATA_MODEL)
    reply = await commands.run(house, name, VALID[name])
    assert (reply.ok, reply.code, reply.error) == (False, "no_model", NOT_LOADED_MESSAGE)
