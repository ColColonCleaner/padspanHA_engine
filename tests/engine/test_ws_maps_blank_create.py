# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A blank floor of a typed width and depth: the command maps_blank_create in the engine (ws_maps.py), and
async_add_blank_floor, which holds its write.

The case came from the legacy file tests/test_scale_nudge.py. The legacy house was the synthetic house of
tests/test_plan_build_scale.py, with its maps folder in `tmp_path`. The port runs on the engine's house, whose maps
store keeps its pictures in the engine's own data folder. The field `name` of the command is the name of call's own
argument, so each call goes through commands.run.
"""
from __future__ import annotations

from padspan_engine import commands
from padspan_engine import maps_store as MS
from padspan_engine import setup_checks
from padspan_engine.const import DATA_SETTINGS, DOMAIN

from tests.engine.ws_maps_commands import BLANK_CREATE, house, maps, model, opened, saves  # noqa: F401


async def _blank(engine, **msg) -> dict:
    reply = await commands.run(engine, BLANK_CREATE, {"name": "", **msg})
    assert reply.ok, reply.error
    return reply.result


async def test_a_blank_floor_is_to_scale_by_construction(house) -> None:
    """Port of tests/test_scale_nudge.py::test_a_blank_floor_is_to_scale_by_construction."""
    png, w, hh = MS.blank_plan_png(12.0, 9.0)
    assert png[:4] == bytes([0x89, 0x50, 0x4E, 0x47]) and (w, hh) == (1200, 900)
    assert MS.blank_plan_png(40.0, 10.0)[1:] == (1600, 400), "the longer side is capped, the shape kept"
    assert MS._decode_png_to_rgba(png, w, hh) is not None  # noqa: SLF001
    ms, mdl = maps(house), model(house)
    for bad in ({"across": "12 m", "down": "nine"}, {"across": "1 m", "down": "9 m"}, {"across": "300 m", "down": "9 m"}):
        out = await _blank(house, floor_id="main", **bad)
        assert out["ok"] is False and out["code"] == "size"
    assert (await _blank(house, floor_id="__outside__", across="12 m", down="9 m"))["code"] == "outdoor"
    n = len(ms.list_maps())
    out = await _blank(house, floor_id="main", across="12 m", down="9 m", name="")
    m = out["map"]
    assert out["ok"] is True and m["kind"] == "blank" and m["name"] == "Blank floor" and len(ms.list_maps()) == n + 1
    t = mdl.map_transform(m["id"])
    assert (t["scale_x_m"], t["scale_y_m"]) == (12.0, 9.0) and t["reference_measurements"][0]["source"] == "blank"
    assert setup_checks.plans_out_of_shape([dict(m, receivers=[{"id": "r"}])], {m["id"]: t}) == []
    assert await ms.async_set_kind(m["id"], "sketch") is False, "a blank floor is never a sketch"


async def test_a_refused_size_or_floor_writes_nothing(house, monkeypatch) -> None:
    """New. A length that does not read, a size out of range and the outdoors each answer ok false, and no store is
    saved."""
    written = saves(monkeypatch)
    for msg in ({"floor_id": "main", "across": "12 m", "down": "nine"}, {"floor_id": "__outside__", "across": "12 m", "down": "9 m"}):
        assert (await _blank(house, **msg))["ok"] is False
    assert written == [] and maps(house).list_maps() == []


async def test_a_bare_number_is_feet_with_the_setting_on(house) -> None:
    """New. With the setting units_feet on, a length typed with no unit is read in feet (plan_ai_write.feet_on)."""
    house.data[DOMAIN][DATA_SETTINGS].data["units_feet"] = True
    out = await _blank(house, across="40", down="30")
    t = model(house).map_transform(out["map"]["id"])
    assert out["ok"] is True and (t["scale_x_m"], t["scale_y_m"]) == (round(40 * 0.3048, 4), round(30 * 0.3048, 4))


async def test_a_name_is_kept_and_the_floor_defaults_to_the_main_floor(house) -> None:
    """New. A typed name is the plan's name, and a message with no floor puts the blank floor on the main floor."""
    out = await _blank(house, across="5 m", down="4 m", name="  Den  ")
    assert out["ok"] is True and out["map"]["name"] == "Den" and out["map"]["floor_id"] == "main"
    t = model(house).map_transform(out["map"]["id"])
    assert (t["scale_x_m"], t["scale_y_m"]) == (5.0, 4.0)
