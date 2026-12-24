# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A receiver's height alone, and each floor's elevation: the commands fabric_scanner_z_set and
fabric_floor_elevations_set in the engine (ws_fabric.py).

Each case here is new. No legacy case ran these two handlers: tests/test_maps_radio_height.py,
tests/test_receivers_page.py and tests/test_stack_row_save.py read the panel's calls of them. Each case runs on the
real model store and fabric store of the engine's database (ws_fabric_commands.py).
"""
from __future__ import annotations

from padspan_engine.const import DATA_MODEL, DOMAIN, NOT_LOADED_MESSAGE

from tests.engine.ws_fabric_commands import (FLOOR_ELEVATIONS, SCANNER_Z, call, fabric, house, model,  # noqa: F401
                                             opened)


async def _receiver(engine) -> None:
    await fabric(engine).async_spatial_update(
        set_scanners={"AA:01": {"x_m": 1.5, "y_m": 2.5, "z_m": 1.0, "floor_id": "main"}}, op="test")


# ═══ fabric_scanner_z_set ═════════════════════════════════════════════════════

async def test_a_placed_receiver_gets_its_height_and_keeps_its_place(house) -> None:
    """New: the height is the message's, and x, y and the floor stay."""
    await _receiver(house)
    assert await call(house, SCANNER_Z, source=" AA:01 ", z_m=2.75) == {"ok": True}
    pos = model(house).scanner_positions_m()["AA:01"]
    assert (pos["x_m"], pos["y_m"], pos["z_m"], pos["floor_id"]) == (1.5, 2.5, 2.75, "main")


async def test_a_receiver_with_no_place_is_refused(house) -> None:
    """New: the handler's own sentence, and nothing is placed."""
    assert await call(house, SCANNER_Z, source="AA:02", z_m=2.0) == {
        "error": "not_found",
        "message": "This receiver isn't placed on a floor plan yet, so it has no height to set."}
    assert "AA:02" not in model(house).scanner_positions_m()


async def test_the_height_command_refuses_while_the_model_store_is_missing(house) -> None:
    """New: the legacy refusal no_model."""
    house.data[DOMAIN].pop(DATA_MODEL)
    assert await call(house, SCANNER_Z, source="AA:01", z_m=2.0) == {"error": "no_model",
                                                                      "message": NOT_LOADED_MESSAGE}


# ═══ fabric_floor_elevations_set ══════════════════════════════════════════════

async def test_a_floor_elevation_is_merged_and_the_reply_holds_each_floor_and_its_base(house) -> None:
    """New: a floor that the model store does not know is made, and the reply holds the stored floors and each
    floor's base."""
    result = await call(house, FLOOR_ELEVATIONS, floors=[{"id": "upper", "level": 1, "floor_to_floor_m": 3.0,
                                                          "base_elevation_m": 3.2}])
    mdl = model(house)
    assert any(f.get("id") == "upper" for f in result["floors"])
    assert result == {"floors": mdl.data["floors"], "floor_elevations": mdl.floor_base_elevations_m()}
    assert result["floor_elevations"]["upper"] == 3.2


async def test_no_floors_change_nothing(house) -> None:
    """New: an absent or empty list writes nothing, and the reply still holds the floors."""
    before = list(model(house).data.get("floors") or [])
    for msg in ({}, {"floors": None}, {"floors": []}):
        result = await call(house, FLOOR_ELEVATIONS, **msg)
        assert result["floors"] == before and list(model(house).data.get("floors") or []) == before


async def test_the_elevation_command_refuses_while_the_model_store_is_missing(house) -> None:
    """New: the legacy refusal no_model."""
    house.data[DOMAIN].pop(DATA_MODEL)
    assert await call(house, FLOOR_ELEVATIONS, floors=[]) == {"error": "no_model", "message": NOT_LOADED_MESSAGE}
