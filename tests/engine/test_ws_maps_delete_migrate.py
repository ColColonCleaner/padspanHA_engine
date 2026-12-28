# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A plan deleted after its data moved to another plan: the command maps_delete_migrate in the engine (ws_maps.py).

The first three cases came from the legacy files tests/test_map_migrate_revert.py, tests/test_map_placement_forget.py
and tests/test_image_op_bounds.py. Each legacy case gave a stand-in maps store with a dict of maps, or a maps store
with a mocked store, and a model store built by hand. Its port puts the same maps into the engine's real maps store
and the same placements into the real model store, and it reads the target plan from the store after the save. The
legacy case of the circle replaced the store's delete with a mock, because its plans had no picture: the engine's
store deletes a plan whose picture is not on disk, so its port keeps the real delete.

The other cases are new, and each docstring says so.
"""
from __future__ import annotations

import pytest

from padspan_engine.const import DATA_MAPS, DOMAIN, NOT_LOADED_MESSAGE

from tests.engine.ws_maps_commands import (MIGRATE, calibration, call, counting, house, maps, map_ids, model,  # noqa: F401
                                           opened, place, put_map)

_PLACED = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0, "scale_y_m": 15.0,
           "rotation_rad": 0.0, "shear_rad": 0.0, "reference_measurements": [{"m": 1}]}


# ═══ tests/test_map_migrate_revert.py ════════════════════════════════════════

async def test_the_migration_reports_what_it_moved_by_key(house) -> None:
    """Port of tests/test_map_migrate_revert.py::test_the_migration_reports_what_it_moved_by_key."""
    put_map(house, {"id": "src", "room_bounds": {},
                    "receivers": [{"source": "esp_b", "label": "Kitchen", "x": 0.2, "y": 0.2},
                                  {"label": "Hall", "x": 0.5, "y": 0.5}],
                    "beacons": [{"key": "bk1", "label": "Tag", "x": 0.3, "y": 0.3}]})
    put_map(house, {"id": "tgt", "room_bounds": {}, "beacons": [],
                    "receivers": [{"source": "esp_a", "label": "Kitchen", "x": 0.7, "y": 0.7}]})
    mig = (await call(house, MIGRATE, map_id="src", target_map_id="tgt"))["migrated"]
    assert mig["receivers"] == ["Kitchen", "Hall"]
    assert mig["receiver_keys"] == ["esp_b", ""]
    assert mig["beacon_keys"] == ["bk1"]


# ═══ tests/test_map_placement_forget.py ══════════════════════════════════════

async def test_a_map_deleted_into_another_takes_its_placement_with_it(house) -> None:
    """Port of tests/test_map_placement_forget.py::test_a_map_deleted_into_another_takes_its_placement_with_it."""
    put_map(house, {"id": "src", "room_bounds": {}, "receivers": [], "beacons": []})
    put_map(house, {"id": "tgt", "room_bounds": {}, "receivers": [], "beacons": []})
    place(house, "src", _PLACED)
    place(house, "tgt", _PLACED)
    await call(house, MIGRATE, map_id="src", target_map_id="tgt")
    assert map_ids(house) == ["tgt"]
    assert list(model(house).data["map_transforms"]) == ["tgt"]


# ═══ tests/test_image_op_bounds.py ═══════════════════════════════════════════

async def test_migrating_a_circle_scales_its_radius_from_source_values(house) -> None:
    """Port of tests/test_image_op_bounds.py::test_migrating_a_circle_scales_its_radius_from_source_values. The
    radius probe reads the SOURCE record. Source 10 m wide, target 20 m wide: a 0.12 circle must land at 0.06, not
    0.141."""
    put_map(house, {"id": "s1", "floor_id": "main", "name": "Src",
                    "image": {"filename": "s1.png", "width": 500, "height": 400},
                    "receivers": [], "beacons": [],
                    "room_bounds": {"den": {"type": "circle", "cx": 0.5, "cy": 0.5, "r": 0.12}},
                    "stack": {"z_level": 0}})
    put_map(house, {"id": "t1", "floor_id": "main", "name": "Tgt",
                    "image": {"filename": "t1.png", "width": 1000, "height": 800},
                    "receivers": [], "beacons": [], "room_bounds": {},
                    "stack": {"z_level": 0}})
    place(house, "s1", {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0,
                        "scale_y_m": 8.0, "rotation_rad": 0.0, "shear_rad": 0.0})
    place(house, "t1", {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
                        "scale_y_m": 16.0, "rotation_rad": 0.0, "shear_rad": 0.0})
    got = await call(house, MIGRATE, map_id="s1", target_map_id="t1")
    assert got.get("ok") is True, got
    moved = maps(house).get_map("t1")["room_bounds"]["den"]
    assert moved["cx"] == pytest.approx(0.25, abs=1e-6)
    assert moved["cy"] == pytest.approx(0.25, abs=1e-6)
    assert moved["r"] == pytest.approx(0.06, abs=1e-6), "radius must scale from SOURCE values"


# ═══ new cases ═══════════════════════════════════════════════════════════════

async def test_each_missing_plan_and_a_missing_store_get_the_legacy_refusal(house) -> None:
    """New. The source first, then the target, each word for word, and nothing is deleted."""
    put_map(house, {"id": "tgt"})
    assert await call(house, MIGRATE, map_id="gone", target_map_id="tgt") == {
        "error": "not_found", "message": "Source map not found"}
    put_map(house, {"id": "src"})
    assert await call(house, MIGRATE, map_id="src", target_map_id="gone") == {
        "error": "not_found", "message": "Target map not found"}
    assert map_ids(house) == ["tgt", "src"]
    house.data[DOMAIN].pop(DATA_MAPS)
    assert await call(house, MIGRATE, map_id="src", target_map_id="tgt") == {
        "error": "no_maps_store", "message": NOT_LOADED_MESSAGE}


async def test_the_calibration_points_move_through_metres_and_the_delete_is_counted(house) -> None:
    """New. A point of the source plan is owned by the target plan at the same place in the house, a pin already on
    the target is skipped by its key, and the delete is counted as a migrated one."""
    counts = counting(house)
    put_map(house, {"id": "s1", "beacons": [{"key": "bk1", "label": "Tag", "x": 0.5, "y": 0.5}],
                    "receivers": [{"source": "esp_a", "label": "Hall", "x": 0.5, "y": 0.5}]})
    put_map(house, {"id": "t1", "receivers": [{"source": "esp_a", "label": "Hall", "x": 0.1, "y": 0.1}]})
    place(house, "s1", {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0,
                        "rotation_rad": 0.0, "shear_rad": 0.0})
    place(house, "t1", {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0, "scale_y_m": 16.0,
                        "rotation_rad": 0.0, "shear_rad": 0.0})
    calibration(house).data["points"] = [{"id": "p1", "map_id": "s1", "x_frac": 0.5, "y_frac": 0.5},
                                         {"id": "p2", "map_id": "other", "x_frac": 0.5, "y_frac": 0.5}]
    got = await call(house, MIGRATE, map_id="s1", target_map_id="t1")
    assert got["migrated"]["calibration_points"] == 1 and got["skipped"]["receivers"] == ["Hall (already on target)"]
    p1, p2 = calibration(house).data["points"]
    assert (p1["map_id"], p1["x_frac"], p1["y_frac"]) == ("t1", 0.25, 0.25)
    assert (p2["map_id"], p2["x_frac"]) == ("other", 0.5)
    assert maps(house).get_map("t1")["beacons"][0]["key"] == "bk1"
    assert counts.get("map_deleted_migrated") == 1 and "map_deleted" not in counts


async def test_data_off_the_target_says_the_canvas_needs_extending_when_not_asked(house) -> None:
    """New. Without extend_canvas, a pin that lands off the target's picture is reported, nothing is extended, and
    the store's save keeps the pin on the edge of the picture."""
    put_map(house, {"id": "s1", "receivers": [{"source": "esp_b", "label": "Far", "x": 0.9, "y": 0.5}]})
    put_map(house, {"id": "t1"})
    place(house, "s1", {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0, "scale_y_m": 8.0,
                        "rotation_rad": 0.0, "shear_rad": 0.0})
    place(house, "t1", {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0,
                        "rotation_rad": 0.0, "shear_rad": 0.0})
    got = await call(house, MIGRATE, map_id="s1", target_map_id="t1")
    assert (got["ok"], got["canvas_extended"], got["needs_extend"]) == (True, False, True)
    assert maps(house).get_map("t1")["receivers"][0]["x"] == 1.0
