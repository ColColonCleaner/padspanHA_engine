# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A plan's new picture, and a canvas extension undone: the commands maps_replace_image and maps_revert_extend in the
engine (ws_maps.py).

Each case here is new: no legacy case ran either handler. The legacy cases of the picture's rules test the maps store
(tests/engine/test_image_op_bounds.py and others). A case here makes its plan with the command maps_upload and a
picture that the test makes itself (maps_store.blank_plan_png), so the picture is on disk where the store reads it.
"""
from __future__ import annotations

import base64

import pytest

from padspan_engine import commands
from padspan_engine import maps_store as MS
from padspan_engine.const import DATA_MAPS, DOMAIN, NOT_LOADED_MESSAGE

from tests.engine.ws_maps_commands import (REPLACE, REVERT, UPLOAD, call, house, maps, model, opened,  # noqa: F401
                                           place)


def _picture(across_m: float = 2.0, down_m: float = 2.0) -> tuple[str, int, int]:
    png, w, h = MS.blank_plan_png(across_m, down_m)
    return base64.b64encode(png).decode(), w, h


async def _plan(engine) -> dict:
    b64, w, h = _picture()
    reply = await commands.run(engine, UPLOAD, {"name": "Den", "filename": "den.png", "mime": "image/png",
                                                "width": w, "height": h, "png_base64": b64})
    assert reply.ok, (reply.code, reply.error)
    return reply.result["map"]


# ═══ maps_replace_image ══════════════════════════════════════════════════════

async def test_a_new_picture_is_written_and_the_answer_says_the_scale_holds(house) -> None:
    """New. The record takes the new size, the file the new bytes, and an unplaced plan has no scale to lose."""
    plan = await _plan(house)
    b64, w, h = _picture(3.0, 2.0)
    got = await call(house, REPLACE, map_id=plan["id"], png_base64=b64, width=w, height=h)
    assert got["scale_invalidated"] is False and (got["map"]["image"]["width"], got["map"]["image"]["height"]) == (w, h)
    assert (maps(house).maps_dir / plan["image"]["filename"]).read_bytes() == base64.b64decode(b64)


async def test_a_measured_plan_keeps_its_scale_through_a_trim(house) -> None:
    """New. A measured plan trimmed to its left half: the placement is computed again for the kept half, and the
    answer says the scale still holds."""
    plan = await _plan(house)
    place(house, plan["id"], {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0,
                              "rotation_rad": 0.0, "shear_rad": 0.0, "floor_id": "main",
                              "reference_measurements": [{"p1": [0.1, 0.5], "p2": [0.6, 0.5], "distance_m": 5.0}]})
    b64, w, h = _picture(1.0, 2.0)
    got = await call(house, REPLACE, map_id=plan["id"], png_base64=b64, width=w, height=h,
                     crop={"fx0": 0.0, "fy0": 0.0, "fx1": 0.5, "fy1": 1.0})
    assert got["scale_invalidated"] is False
    t = model(house).map_transform(plan["id"])
    assert t["scale_x_m"] == pytest.approx(5.0) and t["scale_y_m"] == pytest.approx(8.0)


async def test_each_refusal_of_a_replace_is_the_legacy_one(house, monkeypatch) -> None:
    """New. A plan that is not there, a payload that is not a PNG, a payload over the store's limit (the limit made
    small for the case), and a missing store, each with the legacy code. Nothing of the plan changes."""
    plan = await _plan(house)
    b64, w, h = _picture()
    assert await call(house, REPLACE, map_id="gone", png_base64=b64, width=w, height=h) == {
        "error": "not_found", "message": "Map not found"}
    bad = await call(house, REPLACE, map_id=plan["id"], png_base64=base64.b64encode(b"<html>").decode(), width=w, height=h)
    assert (bad["error"], bad["message"]) == ("invalid_image", "Map image is not a PNG")
    monkeypatch.setattr(MS, "MAX_MAP_BYTES", 10)
    big = await call(house, REPLACE, map_id=plan["id"], png_base64=b64, width=w, height=h)
    assert big["error"] == "upload_too_large" and "limit" in big["message"]
    assert maps(house).get_map(plan["id"])["image"]["sha256"] == plan["image"]["sha256"]
    house.data[DOMAIN].pop(DATA_MAPS)
    assert await call(house, REPLACE, map_id=plan["id"], png_base64=b64, width=w, height=h) == {
        "error": "no_maps_store", "message": NOT_LOADED_MESSAGE}


# ═══ maps_revert_extend ══════════════════════════════════════════════════════

async def test_an_extension_is_undone_once(house) -> None:
    """New. The picture goes back to its size before the extension, and a second undo has no snapshot to read."""
    plan = await _plan(house)
    w = plan["image"]["width"]
    await maps(house).async_extend_canvas(plan["id"], 0.1, 0.1, 0.0, 0.0, model_store=model(house))
    assert maps(house).get_map(plan["id"])["image"]["width"] > w
    assert await call(house, REVERT, map_id=plan["id"]) == {"ok": True}
    assert maps(house).get_map(plan["id"])["image"]["width"] == w
    assert await call(house, REVERT, map_id=plan["id"]) == {"ok": False, "reason": "no_extend_snapshot"}


async def test_a_revert_refuses_while_the_maps_store_is_missing(house) -> None:
    """New. The legacy refusal no_maps_store, word for word."""
    house.data[DOMAIN].pop(DATA_MAPS)
    assert await call(house, REVERT, map_id="a") == {"error": "no_maps_store", "message": NOT_LOADED_MESSAGE}
