# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A rough house from the areas of Home Assistant: the command maps_starter_house in the engine (ws_maps.py), and
facts and async_make of starter_house.py.

The cases came from the legacy file tests/test_starter_house.py. The legacy house was a stand-in for Home Assistant
with real stores on a fake disk, and it patched house_floors, ha_areas and _devices_per_area with the lists FLOORS,
AREAS and DEVICES. The port gives the engine the same floors and areas in the input `areas`, and the devices of
DEVICES as entries of the input `devices`, so the engine's own reads of its views run. One disabled device in the
kitchen proves that a disabled device is not counted. The legacy counts of the usage report were the counters of the
stand-in, and the port reads them from `counting`. A legacy case read the bytes of the calibration file, and the port
reads the keys of the saved stores (`saves`).
"""
from __future__ import annotations

import inspect
import json
from pathlib import Path

from padspan_engine import commands
from padspan_engine import starter_house as S
from padspan_engine.const import CALIBRATION_STORE_KEY, DATA_FABRIC, DOMAIN, NOT_LOADED_MESSAGE
from padspan_engine.ha_views import apply_input

from tests.engine.ws_maps_commands import (STARTER_HOUSE, call, calibration, counting, fabric, house, make_house,  # noqa: F401
                                           maps, model, opened, put_map, saves)

_ROOT = Path(__file__).resolve().parents[2]
_LEGACY = _ROOT / "custom_components" / "padspan_ha"
FLOORS = [{"id": "ground", "name": "Ground floor", "level": 0}, {"id": "upper", "name": "Upstairs", "level": 1},
          {"id": "__outside__", "name": "Outside", "level": None}]
AREAS = [{"id": "a_k", "name": "Kitchen", "floor_id": "ground"}, {"id": "a_l", "name": "Living room", "floor_id": "ground"},
         {"id": "a_h", "name": "Hall", "floor_id": "ground"}, {"id": "a_b", "name": "Bedroom", "floor_id": "upper"},
         {"id": "a_t", "name": "Bathroom", "floor_id": "upper"}, {"id": "a_g", "name": "Garage", "floor_id": None},
         {"id": "a_y", "name": "Yard", "floor_id": "__outside__"}]
DEVICES = {"a_k": 9, "a_l": 30, "a_h": 1}


def _registries(engine) -> None:
    """FLOORS, AREAS and DEVICES as the bridge sends them, with one disabled device in the kitchen."""
    floors = [{"floor_id": f["id"], "name": f["name"], "level": f["level"]} for f in FLOORS]
    apply_input(engine, "areas", {"areas": [dict(a) for a in AREAS], "floors": floors})
    devices = [{"id": f"d_{area}_{n}", "area_id": area} for area, count in DEVICES.items() for n in range(count)]
    devices.append({"id": "d_off", "area_id": "a_k", "disabled_by": "user"})
    apply_input(engine, "devices", {"devices": devices})


def _house(engine, *, plans=()) -> None:
    """The legacy house: the registries, the Kitchen's own colour, a calibration point on another plan, and the plans
    that are there already."""
    _registries(engine)
    model(engine).data.setdefault("room_meta", {})["Kitchen"] = {"floor_id": "ground", "color": "#123456"}
    calibration(engine).data["points"] = [{"id": "p1", "map_id": "old", "x": 0.5, "y": 0.5, "room": "Kitchen",
                                           "samples": [{"02:00:00:5A:5A:01": -60}]}]
    for plan in plans:
        put_map(engine, plan)


async def _rooms(engine, rooms: dict[str, list[str]]) -> None:
    """The rooms that are there already, as a correction draws them."""
    for fid, names in rooms.items():
        for name in names:
            res = await fabric(engine).async_correct_room(fid, name, {"type": "poly", "points_m": [[0, 0], [2, 0], [2, 2], [0, 2]]})
            assert res.get("ok"), res


async def test_the_preview_writes_nothing(house, monkeypatch) -> None:
    """Port of tests/test_starter_house.py::test_the_preview_writes_nothing."""
    _house(house)
    written = saves(monkeypatch)
    out = await call(house, STARTER_HOUSE, dry_run=True)
    assert out["ok"] is True and out["dry_run"] is True and [f["floor_id"] for f in out["floors"]] == ["ground", "upper"]
    assert written == [] and maps(house).data.get("maps", []) == [] and fabric(house).rooms_flat() == {}


async def test_a_press_makes_a_plan_per_floor_and_a_box_per_area_and_never_touches_calibration(house, monkeypatch) -> None:
    """Port of tests/test_starter_house.py::test_a_press_makes_a_plan_per_floor_and_a_box_per_area_and_never_touches_calibration."""
    _house(house)
    fab, mdl, ms, cal = fabric(house), model(house), maps(house), calibration(house)
    cal_data = json.dumps(cal.data, sort_keys=True)
    counts, written = counting(house), saves(monkeypatch)
    out = await call(house, STARTER_HOUSE, label="rough start", no_floor_to="upper")
    assert out["ok"] is True and sorted(out["rooms"]) == ["Bathroom", "Bedroom", "Garage", "Hall", "Kitchen", "Living room"]
    assert out["no_floor"] == {"to": "upper", "rooms": ["Garage"]}
    plans = {m["floor_id"]: m for m in ms.data["maps"]}
    assert set(plans) == {"ground", "upper"} and [m["name"] for m in out["maps"]] == ["Ground floor (rough start)", "Upstairs (rough start)"]
    rooms = fab.rooms_flat()
    for fid, m in plans.items():
        assert m["kind"] == "blank" and set(m["starter"]["rooms"]) == {r for r, g in rooms.items() if g["floor_id"] == fid}
        assert (ms.maps_dir / m["image"]["filename"]).read_bytes()[:4] == b"\x89PNG"
        t = mdl.map_transform(m["id"])
        f = next(x for x in out["floors"] if x["floor_id"] == fid)
        assert (t["scale_x_m"], t["scale_y_m"]) == (f["across_m"], f["down_m"]) and t["reference_measurements"][0]["source"] == "blank"
        # The boxes on the house are the ones the plan's record keeps: in metres, inside the plan, on its floor.
        for room, pts in m["starter"]["rooms"].items():
            g = rooms[room]
            assert g["points_m"] == pts and g["committed_by"] == "external_import" and g["source_map_id"] is None
            assert all(0 < x < t["scale_x_m"] and 0 < y < t["scale_y_m"] for x, y in pts)
    # Linked by name to its area. Settings as fabric_room_add makes them, an area's own colour kept.
    assert mdl.data["room_meta"]["Kitchen"] == {"floor_id": "ground", "color": "#123456"}
    assert mdl.data["room_meta"]["Garage"]["floor_id"] == "upper" and mdl.data["room_adjacency"]["Garage"] == []
    # Calibration: not a byte.
    assert CALIBRATION_STORE_KEY not in written and json.dumps(cal.data, sort_keys=True) == cal_data
    assert counts.get("starter_house:made") == 1 and counts.get("starter_house:rooms_4_6") == 1
    assert counts.get("starter_house:no_floor") == 1


async def test_a_box_is_sized_from_the_enabled_devices_of_its_area(house) -> None:
    """New. The engine reads the devices of each area from its view of the device registry, and the disabled device
    in the kitchen is not counted."""
    _house(house)
    f = S.facts(house)
    assert f["devices"] == DEVICES
    assert [a["name"] for a in f["areas"]] == [a["name"] for a in AREAS]
    assert [x["id"] for x in f["floors"] if x["id"] != "__outside__"] == ["ground", "upper"]


async def test_the_boxes_of_a_floor_keep_half_a_metre_apart(house) -> None:
    """New. Two boxes on one floor keep the gap of 0.5m between them, across or down."""
    _house(house)
    out = await call(house, STARTER_HOUSE, no_floor_to="upper")
    for f in out["floors"]:
        boxes = [r["points_m"] for r in f["rooms"]]
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                across = max(b[0][0] - a[2][0], a[0][0] - b[2][0])
                down = max(b[0][1] - a[2][1], a[0][1] - b[2][1])
                assert max(across, down) >= 0.5 - 1e-9, (a, b)


async def test_a_second_press_makes_nothing(house) -> None:
    """Port of tests/test_starter_house.py::test_a_second_press_makes_nothing."""
    _house(house)
    ms, fab = maps(house), fabric(house)
    assert (await call(house, STARTER_HOUSE))["ok"] is True
    plans, rooms = json.dumps(ms.data, sort_keys=True), json.dumps(fab.rooms_flat(), sort_keys=True)
    again = await call(house, STARTER_HOUSE)
    assert again["ok"] is False and again["code"] == "nothing" and again["floors"] == []
    assert {s["why"] for s in again["skipped"]} <= {"drawn", "outdoor"} and len(again["skipped"]) == len(AREAS)
    assert json.dumps(ms.data, sort_keys=True) == plans and json.dumps(fab.rooms_flat(), sort_keys=True) == rooms


async def test_existing_rooms_and_plans_are_never_overwritten(house, opened, tmp_path) -> None:
    """Port of tests/test_starter_house.py::test_existing_rooms_and_plans_are_never_overwritten."""
    plan = {"id": "p_up", "name": "Upstairs plan", "floor_id": "upper", "image": {"filename": "u.png", "width": 10, "height": 10},
            "room_bounds": {"Bedroom": {"type": "poly", "points": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5]]}}}
    _house(house, plans=[plan])
    await _rooms(house, {"ground": ["Hall"]})
    fab, ms = fabric(house), maps(house)
    hall = json.dumps(fab.rooms_flat()["Hall"], sort_keys=True)
    out = await call(house, STARTER_HOUSE)
    why = {s["room"]: s["why"] for s in out["skipped"]}
    # Ground has a room already and Upstairs a plan: both floors taken, nothing made, each area said why.
    assert out["ok"] is False and out["code"] == "nothing" and len(ms.data["maps"]) == 1
    assert why["Hall"] == "drawn" and why["Bedroom"] == "drawn" and why["Kitchen"] == "floor_has_plan" and why["Bathroom"] == "floor_has_plan"
    assert json.dumps(fab.rooms_flat()["Hall"], sort_keys=True) == hall and set(fab.rooms_flat()) == {"Hall"}
    # The writer itself refuses a room that appeared meanwhile: it is listed, and kept out of the plan's record.
    (tmp_path / "b").mkdir()
    h2 = await make_house(opened, tmp_path / "b")
    _house(h2)
    got = S.plan(FLOORS, AREAS, {}, set(), set())
    await fabric(h2).async_correct_room("loft", "Bedroom", {"type": "poly", "points_m": [[0, 0], [1, 0], [1, 1]]})
    made = await S.async_make(h2, got, "rough start")
    up = next(m for m in maps(h2).data["maps"] if m["floor_id"] == "upper")
    assert "Bedroom" not in made["rooms"] and "Bedroom" not in up["starter"]["rooms"]
    assert {"room": "Bedroom", "why": "drawn", "floor_id": "upper"} in made["skipped"]
    assert fabric(h2).rooms_flat()["Bedroom"]["points_m"] == [[0, 0], [1, 0], [1, 1]] and "Bathroom" in up["starter"]["rooms"]
    # A floor that got a room meanwhile (another tab) is left out whole: no plan, no boxes, its areas listed.
    (tmp_path / "c").mkdir()
    h3 = await make_house(opened, tmp_path / "c")
    _house(h3)
    await fabric(h3).async_correct_room("upper", "Study", {"type": "poly", "points_m": [[0, 0], [1, 0], [1, 1]]})
    made = await S.async_make(h3, got, "rough start")
    assert [m["floor_id"] for m in maps(h3).data["maps"]] == ["ground"] and "Bedroom" not in fabric(h3).rooms_flat()
    assert {"room": "Bedroom", "why": "floor_has_plan", "floor_id": "upper"} in made["skipped"]


async def test_a_house_with_no_area_makes_nothing_and_writes_nothing(house, monkeypatch) -> None:
    """New. With no area in the view of the area registry, the command answers the code nothing and saves no store.
    A preview of that house answers the same, and never ok true."""
    written = saves(monkeypatch)
    out = await call(house, STARTER_HOUSE)
    assert out["ok"] is False and out["code"] == "nothing" and written == []
    out = await call(house, STARTER_HOUSE, dry_run=True)
    assert out["ok"] is False and out["code"] == "nothing" and "dry_run" not in out and written == []


async def test_a_house_with_no_fabric_store_is_refused_as_not_ready(house) -> None:
    """New. With no fabric store, the command answers not_ready and makes nothing."""
    house.data[DOMAIN].pop(DATA_FABRIC)
    _house(house)
    out = await call(house, STARTER_HOUSE)
    assert out == {"error": "not_ready", "message": NOT_LOADED_MESSAGE} and maps(house).data.get("maps", []) == []


def test_the_command_is_an_administrators_and_free() -> None:
    """Port of tests/test_starter_house.py::test_the_command_is_an_administrators_and_free. The access rule and the
    registration stay in the legacy files, and the body that makes the plans is the engine's."""
    src = (_LEGACY / "ws_maps.py").read_text(encoding="utf-8")
    part = src[src.index('"type": "padspan_ha/maps_starter_house"'):src.index("async def ws_maps_starter_house")]
    assert "@websocket_api.require_admin" in part
    body = inspect.getsource(commands.COMMANDS[STARTER_HOUSE])
    assert "tier" not in body and "licen" not in body, "plan creation is free"
    assert "async_register_command(hass, ws_maps_starter_house)" in (_LEGACY / "websocket.py").read_text(encoding="utf-8")
