# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine serves twelve commands of the floor plans (ws_maps.py), and each one refuses a required field that it does
not get. Each case here is new.

The bridge checks each command's schema before it forwards the command, so these cases hold what the engine adds. A
field that the legacy schema marks `vol.Required` (map_id of maps_scale_measure and maps_scale_nudge_end, across and
down of maps_blank_create, map_id and ref_map_id of maps_fit_suggest, file_base64 of maps_scan_create) is read with
`field_of`, and its absence or a wrong kind answers `invalid_format`. A field that the legacy schema names with no
marker, or with `vol.Optional`, is read as the legacy handler read it.

Two handlers stay in the legacy file with their own body, because each signs the picture links with the bridge's
map_image_view. The engine serves no maps_list: the topic `maps` replaces that read. The engine serves maps_image_urls
with its own part, the unsigned path of each picture (tests/engine/test_ws_maps_image_urls.py).
"""
from __future__ import annotations

import pytest

from padspan_engine import commands
from padspan_engine.command_registry import INVALID

from tests.engine.ws_maps_commands import (BLANK_CREATE, FIT, IN_PART, NUDGE_END, P, SCALE_MEASURE, SCAN_CREATE,  # noqa: F401
                                           SERVED, STAYING, house, opened, put_map)

# The commands whose legacy schema marks a field vol.Required, with that field and a message that the command takes.
_REQUIRED = {
    (SCALE_MEASURE, "map_id"): {"map_id": "n1", "measures": []},
    (BLANK_CREATE, "across"): {"name": "Den", "across": "5 m", "down": "4 m"},
    (BLANK_CREATE, "down"): {"name": "Den", "across": "5 m", "down": "4 m"},
    (NUDGE_END, "map_id"): {"map_id": "n1"},
    (FIT, "map_id"): {"map_id": "n1", "ref_map_id": "ref"},
    (FIT, "ref_map_id"): {"map_id": "n1", "ref_map_id": "ref"},
    (SCAN_CREATE, "file_base64"): {"floor_id": "main", "file_base64": "bm90IGEgc2Nhbg==", "name": ""},
}


def test_each_of_the_twelve_commands_is_served_with_its_commands_name() -> None:
    for name in SERVED:
        assert name in commands.COMMANDS, name
        assert commands.COMMANDS[name].__module__ == "padspan_engine.ws_maps", name
        assert commands.COMMANDS[name].__name__ == name[len(P):], name
    assert len(set(SERVED)) == 12


def test_the_read_that_the_topic_replaces_is_not_served() -> None:
    assert STAYING == (P + "maps_list",)
    for name in STAYING:
        assert name not in commands.COMMANDS, name


def test_the_command_of_the_picture_links_is_served_with_the_engines_part() -> None:
    assert IN_PART == (P + "maps_image_urls",)
    for name in IN_PART:
        assert commands.COMMANDS[name].__module__ == "padspan_engine.ws_maps", name
        assert commands.COMMANDS[name].__name__ == name[len(P):], name
        assert name in commands.READS, name


def test_the_fit_is_the_one_read_among_them() -> None:
    assert FIT in commands.READS and not (set(SERVED) - {FIT}) & commands.READS


@pytest.mark.parametrize(("name", "field"), sorted(_REQUIRED), ids=[f"{n[len(P):]}-{f}" for n, f in sorted(_REQUIRED)])
@pytest.mark.parametrize("kind", ["absent", "other", "bool"])
async def test_a_required_field_that_is_absent_or_of_another_kind_is_refused(house, name, field, kind) -> None:
    put_map(house, {"id": "n1", "scale_nudge": True})
    msg = {k: v for k, v in _REQUIRED[(name, field)].items() if k != field}
    if kind != "absent":
        msg[field] = 5 if kind == "other" else True
    reply = await commands.run(house, name, msg)
    assert (reply.ok, reply.code, reply.error) == (False, INVALID, f"the command needs the field {field}")


# ═══ the limits of maps_scan_create ══════════════════════════════════════════

def test_the_moved_limits_and_sentences_are_the_engines_own_objects() -> None:
    """New. The scan limit and the sentence of a layered file too big stay one object each, shared with
    plan_file_import, and the other limits keep their values."""
    from padspan_engine import plan_file_import as PF
    from padspan_engine import ws_maps as WM
    assert WM.SCAN_MAX_WALLS is PF.MAX_WALLS and WM.SCAN_WORDS["too_big"] is PF.TOO_BIG
    assert (WM.SCAN_MAX_B64, WM.SCAN_MAX_M, WM.SCAN_MAX_OBJECTS, WM.SCAN_CORNER_M) == (3_800_000, 200.0, 2000, 0.35)
    assert issubclass(WM._TooBig, Exception)
