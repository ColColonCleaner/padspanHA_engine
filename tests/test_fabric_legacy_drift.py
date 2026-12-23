"""The fabric must notice when the legacy data it came from has changed.

Rolling back to a pre-fabric release, editing rooms, and rolling forward again
used to discard those edits silently — the fabric file's mere existence was the
"already imported" marker, and geometry is read from the fabric only. Worse than
losing them: the map keeps serving the stale shape the user believes they
corrected. These tests pin the detection, and pin that detection never
overwrites the user's fabric on its own.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from custom_components.padspan_ha.fabric_store import FabricStore


def _store(loaded=None) -> FabricStore:
    fs = FabricStore.__new__(FabricStore)
    fs.hass = MagicMock()
    fs.store = AsyncMock()
    fs.store.async_load = AsyncMock(return_value=loaded)
    fs.store.async_save = AsyncMock()
    fs.data = {}
    return fs


_GEO_V1 = {"Kitchen": {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]], "floor_id": "main"}}
_GEO_V2 = {"Kitchen": {"type": "poly", "points_m": [[0, 0], [9, 0], [9, 9], [0, 9]], "floor_id": "main"},
           "Garage": {"type": "poly", "points_m": [[9, 0], [15, 0], [15, 6], [9, 6]], "floor_id": "main"}}


async def _setup(fs, geometry, spatial=None):
    await fs.async_setup(legacy_geometry=geometry, legacy_spatial=spatial or {})


def test_first_import_records_what_it_came_from(anyio_backend=None):
    import asyncio
    fs = _store(loaded=None)
    asyncio.run(_setup(fs, _GEO_V1))
    assert fs.data["legacy_fingerprint"]
    assert fs.data["legacy_drift"] is False
    assert "Kitchen" in fs.data["floors"]["main"]["rooms"]
