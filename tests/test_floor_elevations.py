"""Unit tests for ModelStore floor elevations (issue #54 groundwork)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha.const import MAX_HEIGHT_M
from custom_components.padspan_ha.fabric_store import FabricStore
from custom_components.padspan_ha.model_store import (
    DEFAULT_FLOOR_TO_FLOOR_M,
    ModelStore,
)


def _make_store(floors: list[dict]) -> ModelStore:
    store = ModelStore.__new__(ModelStore)
    store.hass = MagicMock()
    store.store = AsyncMock()
    store.store.async_save = AsyncMock()
    store.data = {"floors": list(floors)}
    fab = FabricStore.__new__(FabricStore)
    fab.hass = store.hass
    fab.store = AsyncMock()
    fab.store.async_save = AsyncMock()
    fab.data = {"floors": {}, "scanner_positions_m": {},
                "beacon_positions_m": {}, "rf_barriers_m": [], "history": []}
    store.fabric = fab
    return store


# ---------------------------------------------------------------------------
# Slant→horizontal projection (presence coordinator)
# ---------------------------------------------------------------------------


def test_slant_projection() -> None:
    from custom_components.padspan_ha.presence_coordinator import _slant_to_horizontal

    assert _slant_to_horizontal(5.0, 0.0) == pytest.approx(5.0)      # 2D legacy
    assert _slant_to_horizontal(5.0, 1.4) == pytest.approx(4.8, abs=0.01)
    # Ceiling scanner directly overhead: slant 2.4, dz 2.4 → horizontally ~0
    assert _slant_to_horizontal(2.4, 2.4) == pytest.approx(0.3)
    # Noise: slant reading SHORTER than the vertical offset → floor, not NaN
    assert _slant_to_horizontal(1.0, 2.4) == pytest.approx(0.3)
    # Sign of dz is irrelevant (scanner below the device plane)
    assert _slant_to_horizontal(5.0, -1.4) == pytest.approx(4.8, abs=0.01)


# ---------------------------------------------------------------------------
# Scanner z ownership (z_origin manual survives syncs)
# ---------------------------------------------------------------------------


def _store_with_scanner() -> ModelStore:
    store = _make_store([{"id": "main", "name": "Main"}])
    store.fabric.data["scanner_positions_m"] = {
        "kitchen": {"x_m": 1.0, "y_m": 2.0, "z_m": 2.4, "floor_id": "main",
                    "origin": "map", "map_id": "m1"},
    }
    store.data["map_transforms"] = {
        "m1": {"origin_x_m": 0, "origin_y_m": 0, "scale_x_m": 10.0,
               "scale_y_m": 8.0, "rotation_rad": 0, "floor_id": "main"},
    }
    return store


