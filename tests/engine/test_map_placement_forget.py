# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A deleted map's placement goes with it (Projects T0389 A226).

A map's delete scrubbed the calibration points, the traceback and the hidden list, and left the map's record in the
model store's `map_transforms`. Every reader that walks all the records still counted it: the setup status's "the
plan has a scale" and Health's Map Transforms and Scale Calibration. The delete and the delete with a migration now
take it, and migration step 14 takes the ones left before, only while the maps store lists a map."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from padspan_engine.model_store import ModelStore

_GAUGE = {"m_per_unit": 20.0, "source_map_id": "gone"}
_PLACED = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0, "scale_y_m": 15.0,
           "rotation_rad": 0.0, "shear_rad": 0.0, "reference_measurements": [{"m": 1}]}


def _mdl(transforms: dict, moved: dict | None = None) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.engine = MagicMock()
    s.store = AsyncMock()
    s.store.async_save = AsyncMock()
    s.data = {"map_transforms": transforms, "world_gauge": dict(_GAUGE), "plans_moved_from": dict(moved or {})}
    s.fabric = None
    return s


@pytest.mark.asyncio
async def test_forgetting_a_map_takes_its_placement_and_note_and_keeps_the_gauge():
    mdl = _mdl({"gone": dict(_PLACED), "kept": dict(_PLACED)}, {"gone": {"x": 1}})
    assert await mdl.async_forget_map("gone") is True
    assert list(mdl.data["map_transforms"]) == ["kept"]
    assert mdl.data["plans_moved_from"] == {}
    assert mdl.data["world_gauge"] == _GAUGE, "the house's metre scale is set once and stays"
    assert mdl.store.async_save.await_count == 1
    assert await mdl.async_forget_map("never") is False
    assert mdl.store.async_save.await_count == 1, "nothing went, so nothing is saved"
