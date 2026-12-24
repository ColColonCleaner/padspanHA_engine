# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The provenance-gated reconcile, the one sanctioned map to fabric write: the commands fabric_correct_room,
fabric_rooms_reconcile and fabric_truth_candidates in the engine (ws_fabric.py).

The first eight cases are the legacy cases of tests/test_room_reconcile.py, each of which ran one of these handlers.
A legacy case built a model store, a maps store and a fabric store by hand. Its port puts the same map into the real
maps store, the same placement into the real model store with its metre scale seeded (store_fakes.seed_world_gauge),
and the same rooms into the real fabric store, on the engine's database. The cases of the rules of fabric_truth alone
are in tests/engine/test_room_reconcile.py and tests/engine/test_room_reconcile_part2.py.

The invariants these cases hold:

1. A hand-corrected room is out of the reconcile's reach. A write stamps provenance only when it asserts that its
   geometry is what the map's placement implies, and each other write clears it.
2. The stamp is the server's. fabric_correct_room takes a map id and reads that map's placement itself.
3. room_bounds, the hand trace on the photo, is read and never written.
4. The reconcile decides each room's eligibility when it runs. It takes a floor, not a list of rooms.
5. Nothing is silent. Each fixed, skipped and failed room is in the reply by name.
"""
from __future__ import annotations

import copy

from padspan_engine import fabric_truth
from padspan_engine.const import DATA_FABRIC, DOMAIN, NOT_LOADED_MESSAGE

from tests.engine.store_fakes import seed_world_gauge
from tests.engine.ws_fabric_commands import (CORRECT_ROOM, ROOMS_RECONCILE, TRUTH_CANDIDATES, call, fabric,  # noqa: F401
                                             house, maps, model, opened)

# One floor, one map, rotation-free numbers that a reader can check by hand.
_OLD_T = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0,
          "scale_y_m": 8.0, "rotation_rad": 0.0, "shear_rad": 0.0,
          "reference_measurements": [{"distance_m": 10.0}]}
_NEW_T = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 18.35,
          "scale_y_m": 9.78, "rotation_rad": 0.0, "shear_rad": 0.0,
          "reference_measurements": [{"distance_m": 18.35}]}
_KITCHEN_FRACS = [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5], [0.1, 0.5]]


def _map(mid: str = "main_floor", name: str = "Main Floor") -> dict:
    return {"id": mid, "floor_id": "main", "name": name,
            "image": {"width": 1600, "height": 853},
            "room_bounds": {"kitchen": {"type": "poly", "points": copy.deepcopy(_KITCHEN_FRACS)}}}


def _map_with_image(mid: str = "main_floor", sha: str = "aaa111") -> dict:
    m = _map(mid)
    m["image"].update({"filename": f"{mid}.png", "sha256": sha})
    return m


def _given(engine, transforms: dict, plans: list) -> None:
    """The legacy stores of a case: the maps in the maps store, the placements in the model store, and the house's
    metre scale seeded from them."""
    maps(engine).data["maps"] = plans
    mdl = model(engine)
    mdl.data["map_transforms"] = transforms
    seed_world_gauge(mdl, plans)


def _rooms(engine) -> dict:
    return fabric(engine).data["floors"]["main"]["rooms"]


def _derived_geo(mdl, mid: str) -> dict:
    """Kitchen's metres exactly as the map's CURRENT placement implies them, through the product's own arithmetic."""
    t = mdl.map_transform(mid)
    pts = [fabric_truth.placement_metres(t, fx, fy) for fx, fy in _KITCHEN_FRACS]
    return {"type": "poly", "points_m": [[round(x, 3), round(y, 3)] for x, y in pts]}


async def test_ws_correct_room_resolves_the_stamp_server_side(house) -> None:
    """Port of tests/test_room_reconcile.py::test_ws_correct_room_resolves_the_stamp_server_side. The client asserts
    WHICH map, and the server records WHAT that map's placement is."""
    _given(house, {"main_floor": dict(_NEW_T)}, [_map()])
    result = await call(house, CORRECT_ROOM, floor_id="main", room="kitchen",
                        geometry={"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3]]}, source_map_id="main_floor")
    assert result.get("ok") is True, result
    rec = _rooms(house)["kitchen"]
    assert rec["source_map_id"] == "main_floor"
    assert rec["source_transform"] == fabric_truth.placement_snapshot(_NEW_T)


async def test_ws_correct_room_will_not_stamp_from_an_unreadable_placement(house) -> None:
    """Port of tests/test_room_reconcile.py::test_ws_correct_room_will_not_stamp_from_an_unreadable_placement. An
    unreadable placement implies nothing, so no claim is recorded, and the write itself still lands."""
    _given(house, {"main_floor": {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": None, "scale_y_m": 8.0}}, [_map()])
    result = await call(house, CORRECT_ROOM, floor_id="main", room="kitchen",
                        geometry={"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3]]}, source_map_id="main_floor")
    assert result.get("ok") is True, result
    rec = _rooms(house)["kitchen"]
    assert rec["source_map_id"] is None and rec["source_transform"] is None


async def test_reconcile_rewrites_the_stale_room_and_only_it(house) -> None:
    """Port of tests/test_room_reconcile.py::test_reconcile_rewrites_the_stale_room_and_only_it."""
    plans = [_map()]
    _given(house, {"main_floor": dict(_NEW_T)}, plans)
    fab = fabric(house)
    old_snap = fabric_truth.placement_snapshot(_OLD_T)
    stale_geo = {"type": "poly", "points_m": [[1, 0.8], [5, 0.8], [5, 4], [1, 4]]}
    hand_geo = {"type": "poly", "points_m": [[7, 7], [9, 7], [9, 9], [7, 9]]}
    await fab.async_correct_room("main", "kitchen", stale_geo, source_map_id="main_floor", source_transform=old_snap)
    await fab.async_correct_room("main", "den", hand_geo)
    den_before = copy.deepcopy(_rooms(house)["den"])
    bounds_before = copy.deepcopy(plans[0]["room_bounds"])

    res = await call(house, ROOMS_RECONCILE, floor_id="main")
    assert res["fixed"] == ["kitchen"] and res["failed"] == [] and res["eligible"] == ["kitchen"]

    kitchen = _rooms(house)["kitchen"]
    expected = _derived_geo(model(house), "main_floor")
    assert kitchen["points_m"] == expected["points_m"], "must equal what Map placements previews"
    assert kitchen["committed_by"] == "reconcile"
    assert kitchen["source_map_id"] == "main_floor"
    assert kitchen["source_transform"] == fabric_truth.placement_snapshot(_NEW_T)
    # The hand-authored room is byte-identical, not merely similar.
    assert _rooms(house)["den"] == den_before
    # The photo trace was read, never written.
    assert plans[0]["room_bounds"] == bounds_before


async def test_reconcile_is_idempotent(house) -> None:
    """Port of tests/test_room_reconcile.py::test_reconcile_is_idempotent. After one pass the stamp agrees with the
    placement, so a second pass finds nothing."""
    _given(house, {"main_floor": dict(_NEW_T)}, [_map()])
    await fabric(house).async_correct_room("main", "kitchen",
                                           {"type": "poly", "points_m": [[1, 0.8], [5, 0.8], [5, 4], [1, 4]]},
                                           source_map_id="main_floor",
                                           source_transform=fabric_truth.placement_snapshot(_OLD_T))
    await call(house, ROOMS_RECONCILE, floor_id="main")
    rev_after_first = _rooms(house)["kitchen"]["revision"]

    res2 = await call(house, ROOMS_RECONCILE, floor_id="main")
    assert res2["eligible"] == [] and res2["fixed"] == []
    assert _rooms(house)["kitchen"]["revision"] == rev_after_first


async def test_truth_candidates_reports_the_reconcilable_room(house) -> None:
    """Port of tests/test_room_reconcile.py::test_truth_candidates_reports_the_reconcilable_room. The Rooms tab learns
    about the stale room from the fetch that it already makes."""
    _given(house, {"main_floor": dict(_NEW_T)}, [_map()])
    await fabric(house).async_correct_room("main", "kitchen",
                                           {"type": "poly", "points_m": [[1, 0.8], [5, 0.8], [5, 4], [1, 4]]},
                                           source_map_id="main_floor",
                                           source_transform=fabric_truth.placement_snapshot(_OLD_T))
    res = await call(house, TRUTH_CANDIDATES, floor_id="main")
    assert [r["room"] for r in res["reconcilable"]] == ["kitchen"]


async def test_the_rjbutler_arc(house) -> None:
    """Port of tests/test_room_reconcile.py::test_the_rjbutler_arc. Commit under a wrong placement, fix the
    placement, reconcile, healthy."""
    plans = [_map()]
    _given(house, {"main_floor": dict(_OLD_T)}, plans)
    mdl, fab = model(house), fabric(house)
    # Rooms committed from the map while its placement was WRONG: the candidate path stamps provenance from the
    # then-current placement.
    geo = fabric_truth.recompute_room_from_map(plans[0], "kitchen", mdl)
    await fab.async_correct_room("main", "kitchen", geo, source_map_id="main_floor",
                                 source_transform=fabric_truth.placement_snapshot(mdl.map_transform("main_floor")))
    # The map's placement is later corrected.
    mdl.data["map_transforms"]["main_floor"] = dict(_NEW_T)
    assert [r["room"] for r in fabric_truth.reconcilable_rooms(fab.rooms_flat(), plans, mdl)] == ["kitchen"]

    res = await call(house, ROOMS_RECONCILE, floor_id="main")
    assert res["fixed"] == ["kitchen"]
    assert _rooms(house)["kitchen"]["points_m"] == _derived_geo(mdl, "main_floor")["points_m"]
    assert fabric_truth.reconcilable_rooms(fab.rooms_flat(), plans, mdl) == []


async def test_ws_correct_room_stamps_the_picture_identity(house) -> None:
    """Port of tests/test_room_reconcile.py::test_ws_correct_room_stamps_the_picture_identity."""
    _given(house, {"main_floor": dict(_NEW_T)}, [_map_with_image()])
    await call(house, CORRECT_ROOM, floor_id="main", room="kitchen",
               geometry={"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3]]}, source_map_id="main_floor")
    rec = _rooms(house)["kitchen"]
    assert rec["source_image"] == {"sha256": "aaa111", "w": 1600, "h": 853}


async def test_a_completed_image_op_reconciles_as_a_harmless_restamp(house) -> None:
    """Port of tests/test_room_reconcile.py::test_a_completed_image_op_reconciles_as_a_harmless_restamp. Different
    sha, same geometry: eligible, and the reconcile refreshes the stamp without moving anything."""
    plans = [_map_with_image(sha="bbb222")]
    _given(house, {"main_floor": dict(_NEW_T)}, plans)
    mdl, fab = model(house), fabric(house)
    geo = fabric_truth.recompute_room_from_map(plans[0], "kitchen", mdl)
    await fab.async_correct_room("main", "kitchen", geo, source_map_id="main_floor",
                                 source_transform=fabric_truth.placement_snapshot(_OLD_T),
                                 source_image={"sha256": "aaa111", "w": 1600, "h": 853})
    assert [r["room"] for r in fabric_truth.reconcilable_rooms(fab.rooms_flat(), plans, mdl)] == ["kitchen"]

    await call(house, ROOMS_RECONCILE, floor_id="main")
    rec = _rooms(house)["kitchen"]
    assert rec["points_m"] == geo["points_m"], "nothing moved"
    assert rec["source_transform"] == fabric_truth.placement_snapshot(_NEW_T)
    assert rec["source_image"]["sha256"] == "bbb222", "the stamp now names the current picture"


# ═══ new: what the engine's handlers add ══════════════════════════════════════

async def test_a_correction_with_no_room_or_no_shape_is_refused(house) -> None:
    """New: the handler's own sentence, and nothing is written."""
    for msg in ({"room": " ", "geometry": {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3]]}},
                {"room": "kitchen", "geometry": [[0, 0], [4, 0], [4, 3]]}):
        assert await call(house, CORRECT_ROOM, floor_id="main", **msg) == {
            "error": "invalid", "message": "Pick a room and give its shape."}
    assert fabric(house).rooms_flat() == {}


async def test_a_correction_with_no_map_carries_no_claim(house) -> None:
    """New: no source_map_id, no stamp, and the reply is the fabric store's answer."""
    result = await call(house, CORRECT_ROOM, floor_id="main", room="kitchen",
                        geometry={"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3]]})
    assert result.get("ok") is True
    rec = _rooms(house)["kitchen"]
    assert rec.get("source_map_id") is None and rec.get("source_transform") is None


async def test_a_correction_that_the_fabric_store_refuses_is_refused_with_its_code(house, monkeypatch) -> None:
    """New: the fabric store's answer that is not ok becomes the refusal, with the store's code and the answer."""
    async def _refuses(*_a, **_k):
        return {"ok": False, "error": "floor_locked"}
    monkeypatch.setattr(fabric(house), "async_correct_room", _refuses)
    result = await call(house, CORRECT_ROOM, floor_id="main", room="kitchen",
                        geometry={"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3]]})
    assert result == {"error": "floor_locked", "message": str({"ok": False, "error": "floor_locked"})}


async def test_each_command_refuses_while_a_store_is_missing(house) -> None:
    """New: the legacy refusals no_fabric and no_stores."""
    house.data[DOMAIN].pop(DATA_FABRIC)
    geo = {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3]]}
    assert await call(house, CORRECT_ROOM, floor_id="main", room="kitchen", geometry=geo) == {
        "error": "no_fabric", "message": NOT_LOADED_MESSAGE}
    for name in (ROOMS_RECONCILE, TRUTH_CANDIDATES):
        assert await call(house, name, floor_id="main") == {"error": "no_stores", "message": NOT_LOADED_MESSAGE}


async def test_a_room_that_its_plan_cannot_recompute_is_reported_by_name(house, monkeypatch) -> None:
    """New: an eligible room whose plan is gone when the reconcile runs is in `failed` with its reason, and no room
    is written. The list of eligible rooms is the one from before the plan went."""
    plans = [_map()]
    _given(house, {"main_floor": dict(_NEW_T)}, plans)
    await fabric(house).async_correct_room("main", "kitchen",
                                           {"type": "poly", "points_m": [[1, 0.8], [5, 0.8], [5, 4], [1, 4]]},
                                           source_map_id="main_floor",
                                           source_transform=fabric_truth.placement_snapshot(_OLD_T))
    before = copy.deepcopy(_rooms(house)["kitchen"])
    eligible = fabric_truth.reconcilable_rooms(fabric(house).rooms_flat(), plans, model(house))
    assert [r["room"] for r in eligible] == ["kitchen"]
    maps(house).data["maps"] = []
    monkeypatch.setattr(fabric_truth, "reconcilable_rooms", lambda *_a: eligible)
    res = await call(house, ROOMS_RECONCILE, floor_id="main")
    assert res == {"floor_id": "main", "fixed": [], "failed": [{"room": "kitchen", "error": "recompute_failed"}],
                   "eligible": ["kitchen"]}
    assert _rooms(house)["kitchen"] == before
