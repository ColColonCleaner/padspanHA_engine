
from __future__ import annotations

import asyncio
import math
from unittest.mock import AsyncMock, MagicMock
from padspan_engine.fabric_store import FabricStore
from padspan_engine.model_store import ROOM_HEIGHT_MAX_M, ModelStore, room_height


def _fab() -> FabricStore:
    f = FabricStore.__new__(FabricStore)
    f.engine = MagicMock()
    f.store = AsyncMock()
    f.store.async_save = AsyncMock()
    f.data = {"floors": {"g": {"committed": False, "rooms": {
        "Living": {"type": "poly", "floor_id": "g", "points_m": [[0, 0], [6, 0], [6, 8], [0, 8]]},
        "Kitchen": {"type": "poly", "floor_id": "g", "points_m": [[6, 0], [12, 0], [12, 8], [6, 8]]}}},
        "u": {"committed": False, "rooms": {
            "Gallery": {"type": "poly", "floor_id": "u", "points_m": [[6, 0], [12, 0], [12, 8], [6, 8]]}}}},
        "history": [], "scanner_positions_m": {}, "beacon_positions_m": {}, "rf_barriers_m": [], "light_positions_m": {}}
    return f


def _mdl() -> ModelStore:
    m = ModelStore.__new__(ModelStore)
    m.engine = MagicMock()
    m.store = AsyncMock()
    m.store.async_save = AsyncMock()
    m.data = {"floors": [{"id": "g", "name": "Ground", "level": 0, "floor_to_floor_m": 2.8},
                         {"id": "u", "name": "Upstairs", "level": 1}],
              "room_meta": {"Kitchen": {"floor_id": "g", "color": "#112233"}},
              "map_transforms": {}}
    m.fabric = _fab()
    return m


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


# ═══ the value ═══════════════════════════════════════════════════════════════

def test_a_height_is_a_finite_number_kept_in_range() -> None:
    assert room_height(5.6) == 5.6 and room_height(5) == 5.0 and room_height(5.60049) == 5.6
    assert room_height(0.4) == 1.5 and room_height(1e6) == ROOM_HEIGHT_MAX_M == 30.0 and room_height(30) == 30.0
    assert room_height(29.9) == 29.9 and room_height(100) == 30.0
    for bad in (None, True, False, "5.6", math.nan, math.inf, -math.inf, [5.6], {}):
        assert room_height(bad) is None, bad


# ═══ the other room_meta paths keep it ═══════════════════════════════════════

def test_model_update_keeps_a_height_it_was_not_sent() -> None:
    mdl = _mdl()
    mdl.data["room_meta"]["Kitchen"]["height_m"] = 5.6
    # The settings page's colour editor posts floor and colour only.
    _run(mdl.async_update(room_meta={"Kitchen": {"floor_id": "g", "color": "#445566"}}))
    assert mdl.room_meta()["Kitchen"] == {"floor_id": "g", "color": "#445566", "height_m": 5.6}
    _run(mdl.async_update(room_meta={"Kitchen": {"floor_id": "g", "color": "#445566", "height_m": 4.2}}))
    assert mdl.room_meta()["Kitchen"]["height_m"] == 4.2
    _run(mdl.async_update(room_meta={"Kitchen": {"floor_id": "g", "color": "#445566", "height_m": None}}))
    assert "height_m" not in mdl.room_meta()["Kitchen"]
    _run(mdl.async_update(room_meta={"Kitchen": {"floor_id": "g", "color": "#445566", "height_m": "x"}}))
    assert "height_m" not in mdl.room_meta()["Kitchen"], "a stray value is never kept"


def test_a_load_keeps_it_and_drops_a_stray_one() -> None:
    mdl = ModelStore.__new__(ModelStore)
    mdl.engine = MagicMock()
    mdl.store = AsyncMock()
    mdl.store.async_load = AsyncMock(return_value={
        "floors": [{"id": "main", "name": "Main"}],
        "room_meta": {"Living": {"floor_id": "main", "color": "#aabbcc", "height_m": 5.6},
                      "Den": {"floor_id": "main", "color": "#ccbbaa", "height_m": "tall"},
                      "Hall": {"floor_id": "main", "color": "#bbccaa"}}})
    mdl.store.async_save = AsyncMock()
    mdl.data = {}
    _run(mdl.async_setup())
    rm = mdl.room_meta()      # what model_get hands the panel, as it is
    assert rm["Living"] == {"floor_id": "main", "color": "#aabbcc", "height_m": 5.6}
    assert rm["Den"] == {"floor_id": "main", "color": "#ccbbaa"}
    assert rm["Hall"] == {"floor_id": "main", "color": "#bbccaa"}


# ═══ positioning: exactly as before ══════════════════════════════════════════

def test_floor_elevations_never_read_a_rooms_height() -> None:
    mdl = _mdl()
    before = mdl.floor_base_elevations_m()
    _run(mdl.async_set_room_height("Kitchen", 7.5))
    _run(mdl.async_set_room_height("Gallery", 2.0))
    assert mdl.floor_base_elevations_m() == before == {"g": 0.0, "u": 2.8}


def test_a_raise_survives_a_room_meta_save_that_leaves_it_out() -> None:
    from padspan_engine import model_store as MS
    assert MS.room_raise(0.75) == 0.75 and MS.room_raise(True) is None and MS.room_raise(float("nan")) is None
    e = MS._room_meta_entry("u", "#abcdef", None, 0.75)
    assert e == {"floor_id": "u", "color": "#abcdef", "floor_raise_m": 0.75}


# ═══ the house model's read hands it over (ws_model.model_get) ══════════════

def test_model_get_sends_room_meta_whole() -> None:
    import inspect

    from padspan_engine import ws_model
    src = inspect.getsource(ws_model.model_get)
    assert "room_meta = mdl.room_meta() if mdl else {}" in src and '"room_meta": room_meta' in src
