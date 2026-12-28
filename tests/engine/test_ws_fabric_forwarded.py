# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine serves the fifteen commands of the second part of the fabric (ws_fabric.py), and each one refuses a field
that it needs and does not get. Each case here is new.

The bridge checks each command's schema before it forwards the command, so these cases hold what the engine adds. A
field that the legacy schema marks `vol.Required` (z_m of fabric_scanner_z_set, rails of
fabric_rf_barrier_rails_stamp, action of fabric_open_edges_apply) is read with `field_of`, and its absence or a wrong
kind answers `invalid_format`. A field that the legacy schema names with no marker, or with `vol.Optional`, is read
as the legacy handler read it: a value of another kind fails the command with a reply that names the error.

The handler of the command receivers_to_rooms is the function receivers_to_rooms_command, because the pure rule of
the command holds the name receivers_to_rooms in the same module. fabric_health stays in the legacy file by design,
because it reads Home Assistant's recorder and each state of Home Assistant.
"""
from __future__ import annotations

import pytest

from padspan_engine import commands
from padspan_engine.command_registry import INVALID

from tests.engine.ws_fabric_commands import (BARRIER_REMOVE, CORRECT_ROOM, FIFTEEN, FOURTEEN, OPEN_EDGES, P,  # noqa: F401
                                             RAILS_STAMP, REANCHOR, RECEIVERS_TO_ROOMS, ROOMS_MERGE, SCANNER_Z,
                                             TRANSFORM_SET, fabric, house, opened)

# The commands whose legacy schema marks a field vol.Required, with that field, a message that the command takes, and
# a value of another kind.
_REQUIRED = {
    SCANNER_Z: ("z_m", {"source": "AA:01", "z_m": 2.0}, "2.0"),
    RAILS_STAMP: ("rails", {"rails": {"edge": "none"}}, ["edge"]),
    OPEN_EDGES: ("action", {"action": "tap", "set_barriers": [], "remove_barrier_ids": []}, 5),
}


def test_each_of_the_fifteen_commands_is_served() -> None:
    for name in FIFTEEN:
        assert name in commands.COMMANDS, name
        assert commands.COMMANDS[name].__module__ == "padspan_engine.ws_fabric", name
    assert len(set(FIFTEEN)) == 15


def test_each_handler_has_its_commands_name_except_the_receivers_command() -> None:
    """The pure rule receivers_to_rooms keeps its name, so the command's handler is receivers_to_rooms_command, and
    the pure rule is no handler."""
    from padspan_engine import ws_fabric
    for name in FOURTEEN:
        assert commands.COMMANDS[name].__name__ == name[len(P):], name
    assert commands.COMMANDS[RECEIVERS_TO_ROOMS] is ws_fabric.receivers_to_rooms_command
    assert ws_fabric.receivers_to_rooms not in commands.COMMANDS.values()


def test_fabric_health_is_not_served() -> None:
    assert P + "fabric_health" not in commands.COMMANDS


@pytest.mark.parametrize("name", sorted(_REQUIRED))
@pytest.mark.parametrize("kind", ["absent", "other", "bool"])
async def test_a_required_field_that_is_absent_or_of_another_kind_is_refused(house, name, kind) -> None:
    field, good, other = _REQUIRED[name]
    msg = {k: v for k, v in good.items() if k != field}
    if kind != "absent":
        msg[field] = other if kind == "other" else True
    reply = await commands.run(house, name, msg)
    assert (reply.ok, reply.code, reply.error) == (False, INVALID, f"the command needs the field {field}")


async def test_the_open_edges_action_is_read_after_the_walls_are_written(house) -> None:
    """The legacy handler read `action` for the count, after the save, and the engine's handler reads it at the same
    line. So a message with no action writes its walls and then answers invalid_format. The bridge's schema refuses
    such a message before it reaches the engine."""
    reply = await commands.run(house, OPEN_EDGES, {"set_barriers": [{"name": "Edge", "material": "open",
                                                                     "points_m": [[0, 0], [1, 0]]}],
                                                   "remove_barrier_ids": []})
    assert (reply.ok, reply.code) == (False, INVALID)
    assert [b["name"] for b in fabric(house).rf_barriers_m()] == ["Edge"]


@pytest.mark.parametrize(("name", "msg"), [
    (SCANNER_Z, {"source": 5, "z_m": 2.0}),
    (CORRECT_ROOM, {"floor_id": "main", "room": 5, "geometry": {"type": "poly", "points_m": [[0, 0], [1, 0], [1, 1]]}}),
    (ROOMS_MERGE, {"floor_id": "main", "keep": 5, "rooms": ["Den"]}),
    (BARRIER_REMOVE, {"barrier_id": 5}),
    (TRANSFORM_SET, {"map_id": 5, "transform": {"scale_x_m": 1.0}}),
    (REANCHOR, {"map_id": 5}),
], ids=["scanner_z_source", "correct_room_room", "rooms_merge_keep", "barrier_remove_id", "transform_map_id",
        "reanchor_map_id"])
async def test_a_plain_field_of_another_kind_fails_with_a_reply(house, name, msg) -> None:
    """A field that the legacy schema checks and the engine reads as the legacy body did: a number where the schema
    takes text reaches `.strip()`."""
    reply = await commands.run(house, name, msg)
    assert not reply.ok and reply.code == commands.FAILED and "AttributeError" in reply.error


async def test_an_open_edges_message_without_its_lists_fails_with_a_reply(house) -> None:
    """The legacy schema gives set_barriers and remove_barrier_ids a default, and the body reads them with `[]`. A
    message without them reaches a KeyError, and nothing is written."""
    reply = await commands.run(house, OPEN_EDGES, {"action": "tap"})
    assert not reply.ok and reply.code == commands.FAILED and "KeyError" in reply.error
    assert fabric(house).rf_barriers_m() == []
