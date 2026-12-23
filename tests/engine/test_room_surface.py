
from __future__ import annotations

import asyncio

from padspan_engine.model_store import ROOM_SURFACES, ModelStore, room_surface


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def test_a_surface_is_one_of_the_known_ones() -> None:
    assert ROOM_SURFACES == ("pavers_2ft",)
    assert room_surface("pavers_2ft") == "pavers_2ft"
    for bad in (None, "", "gravel", "PAVERS_2FT", True, 2, ["pavers_2ft"], {}):
        assert room_surface(bad) is None, bad


def test_a_load_keeps_it_and_drops_a_stray_one() -> None:
    from unittest.mock import AsyncMock, MagicMock
    mdl = ModelStore.__new__(ModelStore)
    mdl.engine = MagicMock()
    mdl.store = AsyncMock()
    mdl.store.async_load = AsyncMock(return_value={
        "floors": [{"id": "main", "name": "Main"}],
        "room_meta": {"Patio": {"floor_id": "main", "color": "#aabbcc", "surface": "pavers_2ft", "floor_raise_m": -0.3},
                      "Deck": {"floor_id": "main", "color": "#ccbbaa", "surface": "marble"}}})
    mdl.store.async_save = AsyncMock()
    mdl.data = {}
    _run(mdl.async_setup())
    rm = mdl.room_meta()
    assert rm["Patio"] == {"floor_id": "main", "color": "#aabbcc", "floor_raise_m": -0.3, "surface": "pavers_2ft"}
    assert rm["Deck"] == {"floor_id": "main", "color": "#ccbbaa"}
