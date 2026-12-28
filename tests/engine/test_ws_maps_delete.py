# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A plan's delete, and each other store's reference to it: the command maps_delete and the helpers
_forget_placement and _note_map_deleted in the engine (ws_maps.py).

The first two cases came from the legacy file tests/test_map_placement_forget.py. The legacy case gave a stand-in maps
store with a dict of maps and a model store built by hand with the placements in its data. Its port puts the same
maps into the engine's real maps store and the same placements into the real model store. The legacy case read the
setup status's rule `ai_wizard.has_scale`, which stays with the bridge in the legacy ai_wizard.py: its port reads
the same condition on the model store's records, a placement with both scales positive.

The other cases are new, and each docstring says so.
"""
from __future__ import annotations

import asyncio

import pytest

from padspan_engine import ws_maps as WM
from padspan_engine.const import DATA_SETTINGS, DATA_TRACEBACK, DOMAIN, NOT_LOADED_MESSAGE, DATA_MAPS

from tests.engine.ws_maps_commands import (DELETE, calibration, call, counting, house, maps, map_ids, model,  # noqa: F401
                                           opened, place, put_map)

_PLACED = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0, "scale_y_m": 15.0,
           "rotation_rad": 0.0, "shear_rad": 0.0, "reference_measurements": [{"m": 1}]}


def _plan(mid: str) -> dict:
    return {"id": mid, "room_bounds": {}, "receivers": [], "beacons": []}


def _has_scale(engine) -> bool:
    """The condition of the bridge's ai_wizard.has_scale on the model store's records: a placement with both
    scales positive."""
    return any(isinstance(t, dict) and (t.get("scale_x_m") or 0) > 0 and (t.get("scale_y_m") or 0) > 0
               for t in (model(engine).data.get("map_transforms") or {}).values())


# ═══ tests/test_map_placement_forget.py ══════════════════════════════════════

async def test_a_deleted_map_takes_its_placement_with_it(house) -> None:
    """Port of tests/test_map_placement_forget.py::test_a_deleted_map_takes_its_placement_with_it."""
    put_map(house, _plan("a"))
    put_map(house, _plan("b"))
    place(house, "a", _PLACED)
    place(house, "b", _PLACED)
    assert await call(house, DELETE, map_id="a") == {"ok": True}
    assert "a" not in map_ids(house)
    assert list(model(house).data["map_transforms"]) == ["b"]
    # The setup status no longer reads a scale from a map that is gone.
    await call(house, DELETE, map_id="b")
    assert _has_scale(house) is False


async def test_a_failed_forget_never_fails_the_delete(house, monkeypatch) -> None:
    """Port of tests/test_map_placement_forget.py::test_a_failed_forget_never_fails_the_delete."""
    put_map(house, _plan("a"))
    place(house, "a", _PLACED)

    async def _boom(map_id):
        raise RuntimeError("store write failed")

    monkeypatch.setattr(model(house), "async_forget_map", _boom)
    assert await call(house, DELETE, map_id="a") == {"ok": True}
    assert "a" not in map_ids(house)


# ═══ new cases ═══════════════════════════════════════════════════════════════

async def test_the_delete_refuses_while_the_maps_store_is_missing(house) -> None:
    """New. The legacy refusal no_maps_store, word for word."""
    house.data[DOMAIN].pop(DATA_MAPS)
    assert await call(house, DELETE, map_id="a") == {"error": "no_maps_store", "message": NOT_LOADED_MESSAGE}


async def test_the_delete_scrubs_the_points_the_frames_and_the_hidden_list(house) -> None:
    """New. A point of the plan with metres stays detached from it, a point with no metres goes, a frame's object on
    the plan loses its plan, and the hidden list loses the plan. The settings store has no `async_save`, so the
    hidden list changes in memory only, as in the legacy handler."""
    put_map(house, _plan("a"))
    put_map(house, _plan("b"))
    calibration(house).data["points"] = [
        {"id": "p1", "map_id": "a", "x_m": 1.0, "y_m": 2.0, "x_frac": 0.1, "y_frac": 0.2},
        {"id": "p2", "map_id": "a", "x_frac": 0.3, "y_frac": 0.4},
        {"id": "p3", "map_id": "b", "x_m": 3.0, "y_m": 4.0}]
    frames = house.data[DOMAIN][DATA_TRACEBACK].frames
    frames.append({"ts": 1.0, "objects": [{"k": "tag", "m": "a"}, {"k": "tag2", "m": "b"}]})
    settings = house.data[DOMAIN][DATA_SETTINGS]
    settings.data["hidden_map_ids"] = ["a", "b"]
    assert await call(house, DELETE, map_id="a") == {"ok": True}
    points = {p["id"]: p for p in calibration(house).data["points"]}
    assert set(points) == {"p1", "p3"} and points["p1"].get("map_id") != "a"
    assert [o["m"] for o in frames[-1]["objects"]] == ["", "b"]
    assert settings.data["hidden_map_ids"] == ["b"]
    assert map_ids(house) == ["b"]


async def test_a_delete_is_counted_and_the_report_marker_follows(house) -> None:
    """New: _note_map_deleted. The usage report counts the delete, and the settings' maps_seen is the plans left, at
    once and in the stored settings after the task that saves it."""
    counts = counting(house)
    put_map(house, _plan("a"))
    put_map(house, _plan("b"))
    await call(house, DELETE, map_id="a")
    settings = house.data[DOMAIN][DATA_SETTINGS]
    assert counts.get("map_deleted") == 1 and "map_deleted_migrated" not in counts
    assert settings.data["maps_seen"] == 1
    await asyncio.sleep(0)
    assert (await settings.store.async_load())["maps_seen"] == 1


async def test_the_two_helpers_are_the_engines() -> None:
    """New. The two steps after each delete are the engine's, and the forget is a coroutine. The legacy file imports
    each one (test_ws_maps_served.py)."""
    assert asyncio.iscoroutinefunction(WM._forget_placement) and not asyncio.iscoroutinefunction(WM._note_map_deleted)
    assert WM._forget_placement.__module__ == WM._note_map_deleted.__module__ == "padspan_engine.ws_maps"


@pytest.mark.parametrize(("map_id", "asked"), [("", []), ("gone", ["gone"])], ids=["no plan id", "no record"])
async def test_forget_placement_with_no_plan_id_or_no_record_changes_nothing(house, monkeypatch, map_id, asked) -> None:
    """New: _forget_placement. An empty plan id never reaches the model store, and a plan with no record leaves the
    other records alone."""
    place(house, "b", _PLACED)
    mdl = model(house)
    forget, calls = mdl.async_forget_map, []

    async def _forget(plan_id):
        calls.append(plan_id)
        return await forget(plan_id)

    monkeypatch.setattr(mdl, "async_forget_map", _forget)
    await WM._forget_placement(house, map_id)
    assert calls == asked
    assert list(mdl.data["map_transforms"]) == ["b"]
