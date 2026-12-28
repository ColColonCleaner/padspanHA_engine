# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The floor plans that the stair finder can read: padspan_ha/house3d_stairs_plans on the engine (ws_house3d_stairs.py
in the engine package).

The legacy handler answers the placed plans and the state of the AI Task, after four gates. The engine makes no AI
call, so its command answers the placed plans alone, after the same gates, and the bridge adds the AI Task's state.
A legacy case that held the plans or a gate has its engine form here. Each legacy case stays in its file, because
the legacy handler keeps its body until the bridge takes its part.
"""
from __future__ import annotations

import pytest

from padspan_engine import commands, licence
from padspan_engine import ws_house3d as W
from padspan_engine import ws_house3d_stairs as S
from padspan_engine.const import DATA_SETTINGS, DOMAIN

from tests.engine.ws_maps_commands import P, call, house, opened, place, put_map, saves  # noqa: F401

PLANS = P + "house3d_stairs_plans"
PLACED = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 16.0, "scale_y_m": 12.8, "rotation_rad": 0.0}
# The bridge's answer for each kind of key of the legacy case of the licence gate. "free" is an install with no key.
ANSWERS = {"pro": {"tier": "pro", "addons": list(licence.ADDONS)}, "maps": {"tier": "free", "addons": ["maps"]},
           "audio": {"tier": "free", "addons": ["audio"]}, "free": None}


def _switches(engine, **over) -> dict:
    """The three switches of the stair finder, each on, with `over` on top. A value of None takes the key out."""
    data = engine.data[DOMAIN][DATA_SETTINGS].data
    for key, value in {"atlas_3d_enabled": True, "ai_plans_enabled": True, "ai_stairs_enabled": True, **over}.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    return data


def _two_plans(engine) -> None:
    """The two plans of the legacy case: `m1` is placed, and `m2` is not."""
    put_map(engine, {"id": "m1", "name": "Main", "floor_id": "main", "image": {"filename": "plan.png"}})
    put_map(engine, {"id": "m2", "name": "Not placed", "floor_id": "main", "image": {"filename": "plan.png"}})
    place(engine, "m1", PLACED)


async def test_the_plans_to_read_are_the_placed_ones(house) -> None:
    """Ported in part. tests/test_house3d_stairs.py, test_the_plans_to_read_are_the_placed_ones. The fields ai_ready,
    message and local are the bridge's, and the engine's result holds no such field."""
    _switches(house)
    _two_plans(house)
    out = await call(house, PLANS)
    assert out == {"plans": [{"map_id": "m1", "name": "Main", "floor_id": "main"}]}


async def test_a_plan_with_no_picture_or_no_id_is_left_out_and_a_name_is_cut(house) -> None:
    """New. A plan needs an id and a picture file, and its name goes out with 80 characters at most."""
    _switches(house)
    put_map(house, {"id": "long", "name": "N" * 100, "floor_id": "upper", "image": {"filename": "long.png"}})
    put_map(house, {"id": "bare", "name": "No picture", "image": {}})
    put_map(house, {"id": "", "name": "No id", "image": {"filename": "x.png"}})
    for map_id in ("long", "bare", ""):
        place(house, map_id, PLACED)
    out = await call(house, PLANS)
    assert out == {"plans": [{"map_id": "long", "name": "N" * 80, "floor_id": "upper"}]}


async def test_a_house_with_no_plan_answers_an_empty_list(house) -> None:
    """New. The gates pass, and no map is in the store."""
    _switches(house)
    assert await call(house, PLANS) == {"plans": []}


async def test_the_gates(house) -> None:
    """Ported in part. tests/test_house3d_stairs.py, test_the_gates: the two switches of Settings → AI, each off and
    each absent. The legacy case asks house3d_stairs_read, which has the same gates. Its cases of a plan that is not
    placed and of no AI Task are the bridge's."""
    _two_plans(house)
    _switches(house, ai_stairs_enabled=False)
    assert await call(house, PLANS) == {"error": S.STAIRS_OFF_CODE, "message": S.STAIRS_OFF_MESSAGE}
    _switches(house, ai_stairs_enabled=None)
    assert (await call(house, PLANS))["error"] == S.STAIRS_OFF_CODE           # off until chosen
    # The master switch (2026-11) over every AI map-building feature hides the stair finder too.
    _switches(house, ai_plans_enabled=False)
    assert await call(house, PLANS) == {"error": S.PLANS_OFF_CODE, "message": S.PLANS_OFF_MESSAGE}
    _switches(house, ai_plans_enabled=None)
    assert (await call(house, PLANS))["error"] == S.PLANS_OFF_CODE
    _switches(house)
    assert "error" not in await call(house, PLANS)


async def test_a_value_that_is_not_true_keeps_a_switch_off(house) -> None:
    """New. The legacy gate reads each switch with `is not True`, so a word or a number does not open it."""
    for key, code in (("ai_plans_enabled", S.PLANS_OFF_CODE), ("ai_stairs_enabled", S.STAIRS_OFF_CODE)):
        for value in (1, "true", "on"):
            _switches(house, **{key: value})
            assert (await call(house, PLANS))["error"] == code, (key, value)


async def test_the_first_shut_gate_answers_in_the_legacy_order(house) -> None:
    """New. The legacy order: Live Aboard's switch, the licence, the master switch, the stair finder's switch."""
    licence.take_input(house, ANSWERS["audio"])
    _switches(house, atlas_3d_enabled=False, ai_plans_enabled=False, ai_stairs_enabled=False)
    assert await call(house, PLANS) == {"error": W.OFF_CODE, "message": W.OFF_MESSAGE}
    _switches(house, ai_plans_enabled=False, ai_stairs_enabled=False)
    assert await call(house, PLANS) == {"error": W.OFF_CODE, "message": W.PRO_MESSAGE}
    licence.take_input(house, ANSWERS["maps"])
    assert (await call(house, PLANS))["error"] == S.PLANS_OFF_CODE
    _switches(house, ai_stairs_enabled=False)
    assert (await call(house, PLANS))["error"] == S.STAIRS_OFF_CODE


@pytest.mark.parametrize("who, allowed", [("pro", True), ("maps", True), ("audio", False), ("free", False)])
async def test_reading_a_plans_stairs_is_ai_plan_reading(house, who, allowed) -> None:
    """Ported in part. tests/test_addon_gates.py, test_reading_a_plans_stairs_is_ai_plan_reading. The legacy case
    calls the helper of the gates with a licence key. The engine holds no key, so the case gives the engine the
    bridge's answer for that key in the input `features`."""
    _switches(house)
    if ANSWERS[who] is None:
        house.data[DOMAIN].pop(licence.FEATURES, None)
    else:
        licence.take_input(house, ANSWERS[who])
    out = await call(house, PLANS)
    refused_for_tier = out.get("error") == W.OFF_CODE
    assert refused_for_tier is not allowed
    if not allowed:
        assert out["message"] == W.PRO_MESSAGE


async def test_the_command_is_a_read_and_writes_no_store(house, monkeypatch) -> None:
    """New. The command's class is `read`, so the process makes no topic again after it, and it saves no store."""
    _switches(house)
    _two_plans(house)
    written = saves(monkeypatch)
    assert PLANS in commands.READS
    assert "error" not in await call(house, PLANS)
    assert written == []
