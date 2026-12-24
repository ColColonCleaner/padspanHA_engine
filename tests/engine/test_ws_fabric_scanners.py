# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A receiver's place in metres, and a receiver out of the fabric: the commands fabric_scanner_position_set and
fabric_scanner_remove in the engine (ws_fabric.py).

The case of the plan's pins came from the legacy file tests/test_redraw_plan_pins.py, whose case
`test_both_writers_of_receiver_metres_redraw_the_plans` read the call of `_redraw_plan_pins` in the text of the
handler. Here the command runs, and the pin on a placed plan follows the receiver. The port of the legacy case, for
both writers of a receiver's metres, is in tests/engine/test_ws_fabric_receivers_to_rooms.py. The other cases are new.
Each runs on the engine's database, with the real model store, fabric store and maps store that the engine's start makes
(ws_fabric_commands.py). The plan goes into the maps store and its placement into the model store with each store's
own writer, as tests/engine/test_plan_carry_engine.py does.
"""
from __future__ import annotations

import copy

from padspan_engine.const import MAPS_STORE_KEY
from padspan_engine.storage import stored

from tests.engine.ws_fabric_commands import SCANNER_REMOVE, SCANNER_SET, call, house, maps, model, opened  # noqa: F401

_PLAN = {"id": "n1", "name": "Ground", "floor_id": "main", "image": {"filename": "plan.png", "width": 1000, "height": 800, "sha256": "nn"},
         "updated": "2026-11-09", "room_bounds": {}, "receivers": [{"id": "r1", "source": "AA:BB", "x": 0.2, "y": 0.25}],
         "beacons": [], "lights": [], "stack": {"z_level": 0, "ceiling_height_m": 2.4}}
_PLACED = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0, "rotation_rad": 0.0, "floor_id": "main"}


async def _with_plan(engine) -> None:
    ms = maps(engine)
    ms.data["maps"] = [copy.deepcopy(_PLAN)]
    await ms.store.async_save(ms.data)
    await model(engine).async_set_map_transform("n1", dict(_PLACED), reanchor=True)


# ═══ fabric_scanner_position_set ══════════════════════════════════════════════

async def test_a_receivers_place_is_written_in_metres(house) -> None:
    """New: x, y, the height and the floor, as sent."""
    got = await call(house, SCANNER_SET, source=" AA:BB ", x_m=2.0, y_m=3.0, z_m=1.8, floor_id="up")
    assert got == {"ok": True, "source": "AA:BB"}
    pos = model(house).scanner_positions_m()["AA:BB"]
    assert (pos["x_m"], pos["y_m"], pos["z_m"], pos["floor_id"]) == (2.0, 3.0, 1.8, "up")


async def test_a_receiver_with_no_height_or_floor_gets_the_defaults(house) -> None:
    """New: 2.4 m and the default floor."""
    await call(house, SCANNER_SET, source="AA:BB", x_m=2.0, y_m=3.0)
    pos = model(house).scanner_positions_m()["AA:BB"]
    assert (pos["z_m"], pos["floor_id"]) == (2.4, "main")


async def test_a_receiver_with_no_source_is_refused(house) -> None:
    """New: nothing is written."""
    got = await call(house, SCANNER_SET, source="", x_m=2.0, y_m=3.0)
    assert got == {"error": "invalid", "message": "Pick a receiver first."}
    assert model(house).scanner_positions_m() == {}


async def test_a_move_redraws_the_receivers_pin_on_each_placed_plan(house) -> None:
    """From the legacy case `test_both_writers_of_receiver_metres_redraw_the_plans`: the pin of the receiver on the
    placed plan follows its metres, and the maps store's row holds the new place."""
    await _with_plan(house)
    await call(house, SCANNER_SET, source="AA:BB", x_m=5.0, y_m=6.0)
    pin = maps(house).data["maps"][0]["receivers"][0]
    assert (pin["x"], pin["y"]) == (0.5, 0.75)
    row = await stored.Store(house.database, MAPS_STORE_KEY).async_load()
    assert (row["maps"][0]["receivers"][0]["x"], row["maps"][0]["receivers"][0]["y"]) == (0.5, 0.75)


# ═══ fabric_scanner_remove ════════════════════════════════════════════════════

async def test_a_removed_receiver_loses_its_place(house) -> None:
    """New: its placed position goes with it (model_store.async_remove_scanner)."""
    await call(house, SCANNER_SET, source="AA:BB", x_m=2.0, y_m=3.0)
    await call(house, SCANNER_SET, source="CC:DD", x_m=4.0, y_m=3.0)
    got = await call(house, SCANNER_REMOVE, source="AA:BB")
    assert got == {"ok": True}
    assert set(model(house).scanner_positions_m()) == {"CC:DD"}


async def test_a_remove_with_no_source_is_refused(house) -> None:
    """New: nothing is removed."""
    await call(house, SCANNER_SET, source="AA:BB", x_m=2.0, y_m=3.0)
    got = await call(house, SCANNER_REMOVE, source="  ")
    assert got == {"error": "invalid", "message": "Pick a receiver first."}
    assert set(model(house).scanner_positions_m()) == {"AA:BB"}
