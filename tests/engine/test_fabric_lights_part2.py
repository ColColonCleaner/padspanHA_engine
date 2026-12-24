"""Light placements are fabric, in metres — not points on a photo.

A light's position used to live inside a map: {map_id, x, y} in that photo's
fraction space. Re-placing the photo moved the light, and a floor with no
floor plan could not have placed lights at all.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from padspan_engine.fabric_store import FabricStore
from padspan_engine.migrations import _convert_lights
from padspan_engine.model_store import ModelStore


def _fab() -> FabricStore:
    f = FabricStore.__new__(FabricStore)
    f.engine = MagicMock()
    f.store = AsyncMock()
    f.store.async_save = AsyncMock()
    f.data = {"floors": {}, "history": [], "scanner_positions_m": {},
              "beacon_positions_m": {}, "rf_barriers_m": [], "light_positions_m": {}}
    return f


def _mdl(transforms: dict | None = None) -> ModelStore:
    m = ModelStore.__new__(ModelStore)
    m.engine = MagicMock()
    m.store = AsyncMock()
    m.store.async_save = AsyncMock()
    m.data = {"map_transforms": transforms or {}}
    m.fabric = None
    return m


@pytest.mark.asyncio
async def test_migration_converts_per_photo_lights_once() -> None:
    mdl = _mdl({"m1": {"origin_x_m": 0, "origin_y_m": 0, "scale_x_m": 10,
                       "scale_y_m": 10, "rotation_rad": 0, "floor_id": "main"}})
    fab = _fab()
    mdl.fabric = fab
    maps = [{
        "id": "m1", "floor_id": "main",
        "lights": [
            {"entity_id": "light.a", "x": 0.5, "y": 0.5, "color": "#fbbf24", "shape": "bar"},
            {"entity_id": "light.b", "x": 0.25, "y": 0.75},
        ],
    }]
    n = await _convert_lights(mdl, fab, maps)
    assert n == 2
    a = mdl.light_positions_m()["light.a"]
    assert (a["x_m"], a["y_m"]) == (5.0, 5.0)
    assert a["shape"] == "bar" and a["floor_id"] == "main"
    assert mdl.light_positions_m()["light.b"]["x_m"] == pytest.approx(2.5)


@pytest.mark.asyncio
async def test_migration_never_overwrites_a_hand_placed_light() -> None:
    mdl = _mdl({"m1": {"origin_x_m": 0, "origin_y_m": 0, "scale_x_m": 10,
                       "scale_y_m": 10, "rotation_rad": 0, "floor_id": "main"}})
    fab = _fab()
    mdl.fabric = fab
    fab.data["light_positions_m"] = {
        "light.a": {"x_m": 9.87, "y_m": 6.54, "floor_id": "main"}}
    maps = [{"id": "m1", "floor_id": "main",
             "lights": [{"entity_id": "light.a", "x": 0.5, "y": 0.5}]}]
    assert await _convert_lights(mdl, fab, maps) == 0
    assert mdl.light_positions_m()["light.a"]["x_m"] == 9.87


@pytest.mark.asyncio
async def test_an_unmeasured_photo_contributes_no_lights() -> None:
    """No transform means no way to know what its coordinates meant."""
    mdl, fab = _mdl(), _fab()          # no transform for m1
    mdl.fabric = fab
    maps = [{"id": "m1", "floor_id": "main",
             "lights": [{"entity_id": "light.a", "x": 0.5, "y": 0.5}]}]
    assert await _convert_lights(mdl, fab, maps) == 0
    assert mdl.light_positions_m() == {}
