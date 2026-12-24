# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Rooms merged into one: the command fabric_rooms_merge in the engine (ws_fabric.py).

The first two cases are the legacy cases of tests/test_plan_build_rooms.py that ran this handler for its own rules.
The legacy house was the plan reader's synthetic floor, whose rooms the plan reader had saved. The port's house holds
three rooms of its own, written through the real fabric store's room correction on the engine's database: Den and
Shop with a 0.2m wall between them, and Garage 15m away. The legacy case counted the backups on disk, and its port
counts the engine's backup requests to the bridge. The legacy case gave its fake Home Assistant a spy executor, and
its port gives the engine one.

The other cases are new.
"""
from __future__ import annotations

import pytest

from padspan_engine import commands, plan_geom
from padspan_engine.const import DATA_FABRIC, DOMAIN, NOT_LOADED_MESSAGE

from tests.engine.ws_fabric_commands import (BACKUP_ID, ROOMS_MERGE, backups, call, fabric, house, model,  # noqa: F401
                                             no_backup, opened)


def _box(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


async def _rooms(engine) -> None:
    """Den and Shop side by side across a 0.2m wall, Garage 15m away, and a receiver in Shop."""
    fab = fabric(engine)
    for room, pts in (("Den", _box(1, 1, 4.9, 4)), ("Shop", _box(5.1, 1, 9, 4)), ("Garage", _box(24, 1, 28, 4))):
        await fab.async_correct_room("main", room, {"type": "poly", "points_m": pts})
    model(engine).data.setdefault("scanners", {})["AA:BB"] = {"room": "Shop"}


def _fab_rooms(engine) -> dict:
    return fabric(engine).rooms_flat()


async def test_the_old_rooms_tab_merges_rooms_with_the_same_function(house, monkeypatch) -> None:
    """Port of tests/test_plan_build_rooms.py::test_the_old_rooms_tab_merges_rooms_with_the_same_function."""
    await _rooms(house)
    calls = []
    real = plan_geom.merge_outline
    monkeypatch.setattr(plan_geom, "merge_outline", lambda polys, *a, **k: (calls.append(len(polys)), real(polys, *a, **k))[1])
    out = await call(house, ROOMS_MERGE, floor_id="main", keep="Den", rooms=["Shop"])
    assert out["ok"] is True and out["removed"] == ["Shop"] and calls == [2] and out["backup_id"]
    rooms = _fab_rooms(house)
    assert "Shop" not in rooms and len(rooms["Den"]["points_m"]) == 4
    xs = sorted({p[0] for p in rooms["Den"]["points_m"]})
    assert xs[0] == pytest.approx(1, abs=0.05) and xs[-1] == pytest.approx(9, abs=0.05)   # across the 0.2m wall: one outline
    assert "AA:BB" not in model(house).data["scanners"] and len(backups(house)) == 1     # as Delete does, a backup first
    assert (await call(house, ROOMS_MERGE, floor_id="main", keep="Den", rooms=["Garage"]))["error"] == "apart"
    assert "Garage" in _fab_rooms(house)
    assert (await call(house, ROOMS_MERGE, floor_id="main", keep="Den", rooms=[]))["error"] == "invalid"


async def test_the_rooms_tab_merge_works_off_the_event_loop_and_says_a_delete_that_failed(house, monkeypatch) -> None:
    """Port of tests/test_plan_build_rooms.py::test_the_rooms_tab_merge_works_off_the_event_loop_and_says_a_delete_that_failed.
    Review B4 and B10: the merge rasterises in the executor, and a delete that fails is said."""
    await _rooms(house)
    ran = []
    real = house.async_add_executor_job

    async def ex(fn, *args):
        ran.append(getattr(fn, "__name__", ""))
        return await real(fn, *args)
    monkeypatch.setattr(house, "async_add_executor_job", ex)

    async def no_remove(room):
        return {"ok": False, "error": "store_failed"}
    monkeypatch.setattr(model(house), "async_remove_room", no_remove)
    out = await call(house, ROOMS_MERGE, floor_id="main", keep="Den", rooms=["Shop"])
    assert "merge_outline" in ran
    assert out["ok"] is False and out["removed"] == [] and out["failed"] == ["Shop"] and "Shop couldn't be deleted" in out["message"]


# ═══ new: what the engine's handler adds ══════════════════════════════════════

async def test_the_merge_takes_both_stores_in_its_backup(house) -> None:
    """New: the backup is of the fabric and the model, in its own slot of three, and the reply names it."""
    await _rooms(house)
    out = await call(house, ROOMS_MERGE, floor_id="main", keep="Den", rooms=["Shop", "Shop", " Den "])
    assert out["backup_id"] == BACKUP_ID and out["removed"] == ["Shop"]
    (asked,) = backups(house)
    assert asked["store_keys"] == ["padspan_ha.fabric", "padspan_ha.model"]
    assert (asked["slot"], asked["slot_keep"], asked["note"]) == ("room_merge", 3, "Before merging rooms: Den, Shop")


async def test_a_room_with_no_outline_on_this_floor_is_refused_by_name(house) -> None:
    """New: the refusal names each room that cannot merge, with its template and its value for a translation, and
    nothing is written."""
    await _rooms(house)
    await fabric(house).async_correct_room("upper", "Loft", {"type": "poly", "points_m": _box(0, 0, 3, 3)})
    before = _fab_rooms(house)
    reply = await commands.run(house, ROOMS_MERGE, {"floor_id": "main", "keep": "Den", "rooms": ["Loft", "Hall"]})
    assert (reply.ok, reply.code, reply.error) == (False, "invalid", "Only outlined rooms on this floor merge: Loft, Hall")
    assert reply.translation_key == "Only outlined rooms on this floor merge: {rooms}"
    assert reply.translation_placeholders == {"rooms": "Loft, Hall"}
    assert _fab_rooms(house) == before and backups(house) == []


async def test_no_backup_no_merge(house) -> None:
    """New: the bridge makes no backup, so nothing is merged or removed."""
    await _rooms(house)
    no_backup(house)
    before = _fab_rooms(house)
    assert await call(house, ROOMS_MERGE, floor_id="main", keep="Den", rooms=["Shop"]) == {
        "error": "backup_failed", "message": "The safety backup couldn't be made, so nothing was merged."}
    assert _fab_rooms(house) == before and "AA:BB" in model(house).data["scanners"]


async def test_a_merged_outline_that_the_fabric_store_refuses_removes_nothing(house, monkeypatch) -> None:
    """New: the fabric store's answer that is not ok becomes the refusal, with its code and the answer, and no room is
    removed."""
    await _rooms(house)

    async def _refuses(*_a, **_k):
        return {"ok": False, "error": "floor_locked"}
    monkeypatch.setattr(fabric(house), "async_correct_room", _refuses)
    out = await call(house, ROOMS_MERGE, floor_id="main", keep="Den", rooms=["Shop"])
    assert out == {"error": "floor_locked", "message": str({"ok": False, "error": "floor_locked"})}
    assert "Shop" in _fab_rooms(house)


async def test_the_merge_refuses_while_a_store_is_missing(house) -> None:
    """New: the legacy refusal no_fabric."""
    house.data[DOMAIN].pop(DATA_FABRIC)
    assert await call(house, ROOMS_MERGE, floor_id="main", keep="Den", rooms=["Shop"]) == {
        "error": "no_fabric", "message": NOT_LOADED_MESSAGE}
