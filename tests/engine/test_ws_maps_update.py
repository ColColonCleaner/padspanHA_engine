# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A plan's save: the command maps_update in the engine (ws_maps.py).

The cases of the orphan delete came from the legacy file tests/test_orphan_delete_payload.py. They lift the two
payloads of the orphan delete out of the shipped views/manage.js with node, as the legacy cases did, and post each one
through the command onto the engine's real maps store. The legacy store was a maps store with a mocked store, and
its port is the engine's store with the same map in its data. The case of the lights came from the legacy file
tests/test_websocket_lights_pro_gate.py: its map is made by the real store's own writer, and the engine holds the
bridge's answer for a Pro key (ws_fabric_commands.py) where the legacy case gave the settings a key.

The other cases are new, and each docstring says so.
"""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from padspan_engine import commands
from padspan_engine.const import DATA_CALIBRATION, DOMAIN

from tests.engine.ws_maps_commands import PNG_1PX, UPDATE, call, house, maps, opened, put_map  # noqa: F401

_ROOT = Path(__file__).resolve().parents[2]
_VIEWS = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha" / "views"
_SCRIPT = _ROOT / "tests" / "js" / "orphan_delete_payload.mjs"
_NODE = shutil.which("node")

# What the OTHER tab realigned the map to while this one sat on the Manage page: turned 30°, shifted, and rescaled.
_REALIGNED = {"z_level": 1, "ceiling_height_m": 2.9, "ref_map_id": "m0",
              "tie_ins": [{"ref_map_id": "m0", "origin_x_m": 4.0, "origin_y_m": 5.0,
                           "scale_x_m": 20.0, "scale_y_m": 15.0,
                           "rotation_rad": 0.5, "shear_rad": 0.0}]}
# What the stale tab still has in its copy of the map: the pristine placement.
_STALE = {"z_level": 0, "ceiling_height_m": 2.4, "ref_map_id": None, "tie_ins": []}
_PLACEMENT_KEYS = ("z_level", "ceiling_height_m", "ref_map_id", "tie_ins")
_M1 = {"id": "m1", "name": "Ground", "floor_id": "main",
       "image": {"width": 1600, "height": 1200},
       "receivers": [], "notes": "", "calibration": {"mode": "none"},
       "room_bounds": {"Kitchen": {"type": "poly", "points": [[0, 0], [1, 0], [1, 1]]},
                       "Ghost": {"type": "poly", "points": [[0, 0], [0.2, 0], [0.2, 0.2]]}},
       "stack": _REALIGNED}


@pytest.fixture(scope="module")
def payloads() -> list[dict]:
    if _NODE is None:
        pytest.skip("node is not installed")
    res = subprocess.run([_NODE, str(_SCRIPT), str(_VIEWS)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)["payloads"]


# ═══ tests/test_orphan_delete_payload.py ═════════════════════════════════════

@pytest.mark.parametrize("which", [0, 1], ids=["single delete", "bulk delete"])
async def test_a_stale_tabs_delete_leaves_the_realigned_placement_alone(payloads, house, which) -> None:
    """Port of tests/test_orphan_delete_payload.py::test_a_stale_tabs_delete_leaves_the_realigned_placement_alone.
    End to end, through the command and the real store."""
    put_map(house, _M1)
    reply = await commands.run(house, UPDATE, dict(payloads[which]))
    assert reply.ok, (reply.code, reply.error)
    stored = maps(house).data["maps"][0]
    assert "Ghost" not in stored["room_bounds"], "the delete did not happen"
    for k in _PLACEMENT_KEYS:
        assert stored["stack"].get(k) == _REALIGNED[k], (
            f"deleting a room polygon moved the map: {k} is "
            f"{stored['stack'].get(k)}, the other tab left it at {_REALIGNED[k]}"
        )


@pytest.mark.parametrize("which", [0, 1], ids=["single delete", "bulk delete"])
async def test_the_control_the_round_trip_is_worth_a_whole_realign(payloads, house, which) -> None:
    """Port of tests/test_orphan_delete_payload.py::test_the_control_the_round_trip_is_worth_a_whole_realign. The
    stale stack put back, nothing else changed, and the map goes back to the placement the stale tab remembered."""
    put_map(house, _M1)
    await commands.run(house, UPDATE, {**payloads[which], "stack": dict(_STALE)})
    stored = maps(house).data["maps"][0]
    moved = [k for k in _PLACEMENT_KEYS if stored["stack"].get(k) != _REALIGNED[k]]
    assert moved == list(_PLACEMENT_KEYS), (
        "the store no longer takes a whole placement from this payload, so the "
        "test above is not proving anything"
    )


# ═══ tests/test_websocket_lights_pro_gate.py ═════════════════════════════════

async def test_maps_update_no_longer_writes_lights_at_all(house) -> None:
    """Port of tests/test_websocket_lights_pro_gate.py::test_maps_update_no_longer_writes_lights_at_all. A light is
    placed in metres (fabric_light_position_set). maps_update ignores the key `lights`, and a map is created without
    one, with the Pro licence too."""
    info = await maps(house).async_add_map(name="Kitchen", filename="k.png", mime="image/png",
                                           width=100, height=100, png_base64=PNG_1PX)
    assert "lights" not in maps(house).get_map(info["id"])
    reply = await commands.run(house, UPDATE, {
        "map_id": info["id"],
        "lights": [{"entity_id": "light.kitchen", "x": 0.25, "y": 0.75}],
        "notes": "just a note",
    })
    assert reply.ok, (reply.code, reply.error)
    payload = reply.result
    assert "lights_blocked" not in payload
    assert "lights" not in maps(house).get_map(info["id"])
    assert payload["map"]["notes"] == "just a note"


# ═══ new cases ═══════════════════════════════════════════════════════════════

async def test_a_second_outside_plan_is_refused_and_nothing_is_written(house) -> None:
    """New. A plan moved to the Outside floor while another plan is there gets the legacy refusal word for word. The
    Outside plan itself may be saved on that floor again."""
    put_map(house, {"id": "out", "name": "Yard", "floor_id": "__outside__", "image": {"width": 10, "height": 10}})
    put_map(house, {"id": "m2", "name": "Upper", "floor_id": "upper", "image": {"width": 10, "height": 10}})
    reply = await commands.run(house, UPDATE, {"map_id": "m2", "floor_id": "__outside__", "notes": "moved"})
    assert (reply.ok, reply.code, reply.error) == (False, "duplicate_outside", "Only one Outside map is allowed.")
    assert maps(house).get_map("m2")["floor_id"] == "upper" and maps(house).get_map("m2")["notes"] == ""
    same = await commands.run(house, UPDATE, {"map_id": "out", "floor_id": "__outside__", "notes": "kept"})
    assert same.ok and maps(house).get_map("out")["notes"] == "kept"


async def test_a_plan_that_is_not_there_is_refused(house) -> None:
    """New. The store's KeyError is the legacy refusal not_found."""
    reply = await commands.run(house, UPDATE, {"map_id": "gone", "notes": "x"})
    assert (reply.ok, reply.code, reply.error) == (False, "not_found", "Map not found")


class _Solver:
    """The solver's two calls that a save of beacons makes, recorded."""

    def __init__(self) -> None:
        self.cleared: list[str] = []
        self.injected: list[tuple] = []

    def clear_object_state(self, key: str) -> None:
        self.cleared.append(key)

    async def inject_immediate_calibration(self, beacons, map_id, floor_id, room_bounds) -> int:
        self.injected.append((copy.deepcopy(beacons), map_id, floor_id))
        return len(beacons)


async def test_a_removed_beacon_leaves_the_solver_and_a_saved_one_goes_into_its_calibration(house) -> None:
    """New. A beacon that leaves the plan, and is on no other plan, has its state cleared in the solver. A beacon that
    is on another plan keeps its state. The beacons that the save keeps go into the solver's calibration at once."""
    solver = _Solver()
    house.data[DOMAIN]["presence_coordinator"] = solver
    put_map(house, {"id": "m1", "name": "Ground", "image": {"width": 10, "height": 10},
                    "beacons": [{"key": "tag_a", "x": 0.1, "y": 0.1}, {"key": "tag_b", "x": 0.2, "y": 0.2},
                                {"key": "tag_c", "x": 0.3, "y": 0.3}]})
    put_map(house, {"id": "m2", "name": "Upper", "floor_id": "upper", "image": {"width": 10, "height": 10},
                    "beacons": [{"key": "tag_b", "x": 0.5, "y": 0.5}]})
    kept = [{"key": "tag_c", "x": 0.3, "y": 0.3}]
    reply = await commands.run(house, UPDATE, {"map_id": "m1", "beacons": kept})
    assert reply.ok, (reply.code, reply.error)
    assert solver.cleared == ["tag_a"]
    assert solver.injected == [(kept, "m1", "main")]


async def test_a_save_of_the_stack_alone_does_not_remap_the_calibration(house, monkeypatch) -> None:
    """New. A save that touches only the stack cannot move the plan, so the calibration points are not remapped. Any
    other save remaps them."""
    remapped: list[str] = []
    cal = house.data[DOMAIN][DATA_CALIBRATION]

    async def _remap(map_id):
        remapped.append(map_id)

    monkeypatch.setattr(cal, "async_remap_from_metres", _remap)
    put_map(house, {"id": "m1", "name": "Ground", "image": {"width": 10, "height": 10}})
    assert (await call(house, UPDATE, map_id="m1", stack={"z_level": 1}))["map"]["stack"]["z_level"] == 1
    assert remapped == []
    await call(house, UPDATE, map_id="m1", notes="a note", stack={"z_level": 2})
    assert remapped == []
    await call(house, UPDATE, map_id="m1", room_bounds={})
    assert remapped == ["m1"]
