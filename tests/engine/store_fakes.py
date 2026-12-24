# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Stand-ins that the tests of the upgrade repairs, of the placements and of the world gauge share.

The legacy tests took these three from `tests/conftest.py`, which also held the stand-ins for Home Assistant. They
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
