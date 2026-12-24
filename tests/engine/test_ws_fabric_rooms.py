# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A room of PadSpan's own, a room out of the fabric, and the sync mode: the commands fabric_room_add,
fabric_room_remove and fabric_sync_mode_set in the engine (ws_fabric.py).

No legacy case ran these three handlers for one of their own rules. The legacy cases that call fabric_room_remove use
it to edit a room that the plan reader made (tests/test_plan_build_rooms.py), and that feature is the bridge's. So each
case here is new: it holds the handler's rules on the engine's database, with the real model store and fabric store
that the engine's start makes (ws_fabric_commands.py). The rules of the model store's removal itself are in
tests/engine/test_fabric_room_remove.py.
"""
from __future__ import annotations

from padspan_engine.const import DOMAIN, MODEL_STORE_KEY
from padspan_engine.storage import stored
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE

from tests.engine.ws_fabric_commands import ROOM_ADD, ROOM_REMOVE, SYNC_MODE, call, fabric, house, model, opened  # noqa: F401

_DEN = {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]}


async def _stored_model(engine) -> dict:
    """The model store's row in the database."""
    return await stored.Store(engine.database, MODEL_STORE_KEY).async_load()


# ═══ fabric_room_add ══════════════════════════════════════════════════════════

async def test_a_room_is_added_on_its_floor_with_an_empty_neighbour_list(house) -> None:
    """New: the room's metadata gets the floor that the message names, its adjacency entry is an empty list, and both
    reach the database."""
    got = await call(house, ROOM_ADD, room=" Den ", floor_id="up")
    assert got == {"ok": True, "room": "Den", "floor_id": "up"}
    mdl = model(house)
    assert mdl.data["room_meta"]["Den"]["floor_id"] == "up"
    assert mdl.data["room_adjacency"]["Den"] == []
    row = await _stored_model(house)
    assert row["room_meta"]["Den"]["floor_id"] == "up" and row["room_adjacency"]["Den"] == []


async def test_a_room_with_no_floor_goes_on_the_default_floor(house) -> None:
    """New: no floor in the message is the default floor."""
    got = await call(house, ROOM_ADD, room="Hall")
    assert got["floor_id"] == "main" and model(house).data["room_meta"]["Hall"]["floor_id"] == "main"


async def test_a_room_add_keeps_the_neighbours_a_room_has(house) -> None:
    """New: an adjacency entry that is there stays as it is."""
    await call(house, ROOM_ADD, room="Den")
    model(house).data["room_adjacency"]["Den"] = ["Hall"]
    await call(house, ROOM_ADD, room="Den", floor_id="up")
    assert model(house).data["room_adjacency"]["Den"] == ["Hall"]
    assert model(house).data["room_meta"]["Den"]["floor_id"] == "up"


async def test_a_room_add_with_no_name_is_refused(house) -> None:
    """New: a name of spaces is no name, and nothing is written."""
    before = dict(model(house).data.get("room_meta") or {})
    got = await call(house, ROOM_ADD, room="  ")
    assert got == {"error": "invalid", "message": "Pick a room first."}
    assert dict(model(house).data.get("room_meta") or {}) == before


# ═══ fabric_room_remove ═══════════════════════════════════════════════════════

async def test_a_removed_room_loses_its_outline_and_its_metadata(house) -> None:
    """New: the reply is the model store's answer with the name of the removed room, and the outline, the metadata
    and the cached snapshot are gone."""
    await fabric(house).async_correct_room("main", "Den", dict(_DEN))
    await call(house, ROOM_ADD, room="Den")
    assert "Den" in model(house).room_geometry_m()
    house.data[DOMAIN][_DATA_SNAPSHOT_CACHE] = {"cached": True}
    got = await call(house, ROOM_REMOVE, room="Den")
    assert got["ok"] is True and got["removed"] == "Den" and got["room"] == "Den" and got["geometry_removed"] is True
    assert "Den" not in model(house).room_geometry_m()
    assert "Den" not in (model(house).data.get("room_meta") or {})
    assert _DATA_SNAPSHOT_CACHE not in house.data[DOMAIN]


async def test_a_room_remove_with_no_name_is_refused(house) -> None:
    """New: the handler's own sentence, before the model store sees the name."""
    await fabric(house).async_correct_room("main", "Den", dict(_DEN))
    got = await call(house, ROOM_REMOVE, room=" ")
    assert got == {"error": "invalid", "message": "Pick a room first."}
    assert "Den" in model(house).room_geometry_m()


async def test_a_removal_that_the_model_store_refuses_is_refused_with_the_stores_words(house, monkeypatch) -> None:
    """New: the model store's answer that is not ok becomes the refusal, with the store's reason, and the cached
    snapshot stays. A store that gives no reason gets the handler's own words."""
    house.data[DOMAIN][_DATA_SNAPSHOT_CACHE] = {"cached": True}

    async def _refuses(room):
        return {"ok": False, "error": f"{room} is held by the house"}

    monkeypatch.setattr(model(house), "async_remove_room", _refuses)
    assert await call(house, ROOM_REMOVE, room="Den") == {"error": "invalid", "message": "Den is held by the house"}
    assert house.data[DOMAIN][_DATA_SNAPSHOT_CACHE] == {"cached": True}

    async def _no_reason(room):
        return {"ok": False}

    monkeypatch.setattr(model(house), "async_remove_room", _no_reason)
    assert await call(house, ROOM_REMOVE, room="Den") == {"error": "invalid", "message": "remove failed"}


# ═══ fabric_sync_mode_set ════════════════════════════════════════════════════

async def test_the_sync_mode_is_written_in_lower_case(house) -> None:
    """New: the mode is written to the model store and its row, in lower case."""
    got = await call(house, SYNC_MODE, mode=" Manual ")
    assert got == {"ok": True, "mode": "manual"}
    assert model(house).data["fabric_sync_mode"] == "manual"
    assert (await _stored_model(house))["fabric_sync_mode"] == "manual"


async def test_auto_answers_ok_whatever_the_sync_from_home_assistant_does(house, monkeypatch) -> None:
    """New: the switch to auto asks for a sync at once. A sync that fails costs the switch nothing."""
    synced: list = []

    async def _sync():
        synced.append(True)
        raise RuntimeError("the registries are not there")
    monkeypatch.setattr(model(house), "async_sync_from_ha", _sync)
    got = await call(house, SYNC_MODE, mode="auto")
    assert got == {"ok": True, "mode": "auto"} and synced == [True]
    assert model(house).data["fabric_sync_mode"] == "auto"


async def test_another_mode_is_refused_and_nothing_is_written(house) -> None:
    """New: the handler refuses a mode that it does not know, so the model store never turns it into auto."""
    await call(house, SYNC_MODE, mode="manual")
    got = await call(house, SYNC_MODE, mode="sideways")
    assert got == {"error": "invalid", "message": "The mode is “auto” or “manual”."}
    assert model(house).data["fabric_sync_mode"] == "manual"
