# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Stand-ins that the tests of the upgrade repairs, of the placements, of the world gauge and of the forest's
training share.

The legacy tests took the first three from `tests/conftest.py`, which also held the stand-ins for Home Assistant. They
are here with the engine's modules, and a test names them as `tests.engine.store_fakes`.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock


def seed_world_gauge(mdl: Any, maps: list) -> dict | None:
    """Seed a test model store's world gauge from these maps.

    The house's metre scale is stored, and no read measures it. So a fixture that wants a world frame must have one,
    as a real install gets one from `ModelStore.async_ensure_world_gauge` at its start or at its first measurement.
    This does the same with no store write, for a fixture that builds `mdl.data` by hand.

    Returns the seed dict, or None, so a test can assert on what was chosen.
    """
    from padspan_engine import fabric_truth

    g = fabric_truth.measure_world_gauge(maps, mdl)
    mdl.data["world_gauge"] = (
        {"m_per_unit": g["m_per_unit"], "source_map_id": g["source_map_id"]}
        if g else {"m_per_unit": None, "source_map_id": None}
    )
    return g


async def migration_backup(engine: Any, note: str, store_keys: list) -> str:
    """The snapshot callback that the upgrade repairs get, for a fixture.

    The one-way placement conversion deletes what it reads, so it refuses to run with no snapshot. A fixture that
    wants the conversion gives this callback, and a fixture that leaves it out tests the refusal.
    """
    return "bk_test"


async def train_at_once(engine: Any, points: list, excluded: Any) -> Any:
    """A forest trainer for the calibration store's `_rf_trainer`, for the tests of the training's schedule.

    The store trains in a child process. This one trains through the engine's `async_add_executor_job`, so a test's
    stand-in for that method can count each training and hold it.
    """
    from padspan_engine.random_forest import RandomForestLocator

    rf = RandomForestLocator()
    await engine.async_add_executor_job(rf.train, points, excluded)
    return rf


def maps_store_with(maps: list) -> Any:
    """A real MapsStore over a list of maps in memory.

    The placement conversion writes back through `async_update_map`, which removes a stack's placement fields. A
    mock of that method would leave out the code that makes one stored placement true.
    """
    from padspan_engine.maps_store import MapsStore

    ms = MapsStore.__new__(MapsStore)
    ms.engine = MagicMock()
    ms.store = AsyncMock()
    ms.store.async_save = AsyncMock()
    ms.maps_dir = Path(".")
    ms.data = {"maps": maps}
    return ms
