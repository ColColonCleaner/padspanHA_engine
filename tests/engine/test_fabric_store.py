"""Unit tests for FabricStore — the independent room-geometry ground truth.

Covers the two (and only two) geometry writers, the committed-floor guards,
the one-time legacy import, and ModelStore's read-through. The invariant
under test throughout: after a floor is built, no map/transform state can
reach room geometry — only commit_floor (bootstrap/overwrite) and
correct_room may write.
"""

from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine.fabric_store import FabricStore, _norm_geometry


def _make_fabric(data: dict | None = None) -> FabricStore:
    fab = FabricStore.__new__(FabricStore)
    fab.engine = MagicMock()
    fab.store = AsyncMock()
    fab.store.async_save = AsyncMock()
    fab.data = data if data is not None else {"floors": {}, "history": []}
    return fab


_SQUARE = {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]}


# ---------------------------------------------------------------------------
# Geometry validation
# ---------------------------------------------------------------------------


def test_norm_geometry_poly_valid() -> None:
    out = _norm_geometry({"type": "poly", "points_m": [[0, 0], [1.23456, 0], [1, 2]]})
    assert out == {"type": "poly", "points_m": [[0.0, 0.0], [1.235, 0.0], [1.0, 2.0]]}


def test_norm_geometry_rejects_bad_shapes() -> None:
    assert _norm_geometry(None) is None
    assert _norm_geometry({"type": "poly", "points_m": [[0, 0], [1, 1]]}) is None
    assert _norm_geometry({"type": "poly", "points_m": [[0, 0], [1, 1], [float("nan"), 2]]}) is None
    assert _norm_geometry({"type": "circle", "cx_m": 1, "cy_m": 2, "r_m": 0}) is None
    assert _norm_geometry({"type": "circle", "cx_m": 1, "cy_m": 2}) is None
    assert _norm_geometry({"type": "blob"}) is None


def test_norm_geometry_circle_valid() -> None:
    out = _norm_geometry({"type": "circle", "cx_m": 1.0, "cy_m": 2.0, "r_m": 0.5})
    assert out == {"type": "circle", "cx_m": 1.0, "cy_m": 2.0, "r_m": 0.5}


# ---------------------------------------------------------------------------
# Legacy import (one-time, only when the storage file doesn't exist)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_setup_imports_legacy_verbatim_on_first_load() -> None:
    fab = _make_fabric()
    fab.store.async_load = AsyncMock(return_value=None)
    legacy = {
        "Kitchen": {"type": "poly", "floor_id": "main", "origin": "map",
                    "points_m": [[0, 0], [4, 0], [4, 3]]},
        "Office": {"type": "circle", "floor_id": "upper", "cx_m": 1, "cy_m": 2, "r_m": 1.5},
        "Broken": {"type": "poly", "floor_id": "main", "points_m": [[0, 0]]},
    }
    await fab.async_setup(legacy_geometry=legacy)

    rooms = fab.rooms_flat()
    assert set(rooms) == {"Kitchen", "Office"}          # invalid entry skipped
    assert rooms["Kitchen"]["committed_by"] == "legacy_import"
    assert rooms["Kitchen"]["source_map_id"] is None    # unrecoverable — never guessed
    assert rooms["Kitchen"]["points_m"] == [[0.0, 0.0], [4.0, 0.0], [4.0, 3.0]]
    assert rooms["Office"]["floor_id"] == "upper"
    # A new floor holds no Finalize floor flag (T0389).
    assert "committed" not in fab.data["floors"]["main"]
    fab.store.async_save.assert_awaited()


@pytest.mark.asyncio
async def test_setup_never_imports_over_existing_store() -> None:
    existing = {"floors": {"main": {"committed": True, "committed_at": "t",
                                    "rooms": {"Kitchen": {**_SQUARE, "floor_id": "main"}},
                                    "frame_offset_m": {}}},
                "history": []}
    fab = _make_fabric()
    fab.store.async_load = AsyncMock(return_value=existing)
    await fab.async_setup(legacy_geometry={"Intruder": {**_SQUARE, "floor_id": "main"}})
    assert set(fab.rooms_flat()) == {"Kitchen"}         # legacy ignored once store exists


@pytest.mark.asyncio
async def test_setup_drops_the_old_finalize_floor_flag_and_keeps_each_room() -> None:
    """T0389: the floor's committed and committed_at go at load, and the load saves; a room's committed_at stays."""
    room = {**_SQUARE, "floor_id": "main", "committed_by": "correction", "revision": 3, "committed_at": "r"}
    existing = {"floors": {"main": {"committed": True, "committed_at": "t", "rooms": {"Kitchen": dict(room)},
                                    "frame_offset_m": {}},
                           "upper": {"rooms": {}, "frame_offset_m": {}}},
                "history": []}
    fab = _make_fabric()
    fab.store.async_load = AsyncMock(return_value=existing)
    await fab.async_setup()
    assert "committed" not in fab.data["floors"]["main"] and "committed_at" not in fab.data["floors"]["main"]
    assert fab.rooms_flat()["Kitchen"]["committed_at"] == "r"
    assert fab.floors_status() == {"main": {"rooms": 1}, "upper": {"rooms": 0}}
    fab.store.async_save.assert_awaited()


@pytest.mark.asyncio
async def test_setup_with_no_old_flag_writes_nothing_for_it() -> None:
    existing = {"floors": {"main": {"rooms": {}, "frame_offset_m": {}}}, "history": []}
    fab = _make_fabric()
    fab.store.async_load = AsyncMock(return_value=existing)
    assert fab._drop_floor_lock() is False
    fab.data = existing
    assert fab._drop_floor_lock() is False


# ---------------------------------------------------------------------------
# Writer 2: async_correct_room
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_correct_room_creates_and_bumps_revision() -> None:
    fab = _make_fabric()
    r1 = await fab.async_correct_room("main", "Kitchen", _SQUARE)
    assert r1 == {"ok": True, "floor_id": "main", "room": "Kitchen", "revision": 1}
    r2 = await fab.async_correct_room("main", "Kitchen", _SQUARE)
    assert r2["revision"] == 2
    entry = fab.rooms_flat()["Kitchen"]
    assert entry["committed_by"] == "correction"
    assert entry["floor_id"] == "main"


@pytest.mark.asyncio
async def test_correct_room_rejects_invalid() -> None:
    fab = _make_fabric()
    assert (await fab.async_correct_room("main", "", _SQUARE))["error"] == "invalid_room"
    bad = await fab.async_correct_room("main", "Kitchen", {"type": "poly", "points_m": []})
    assert bad["error"] == "invalid_geometry"
    fab.store.async_save.assert_not_awaited()


@pytest.mark.asyncio
async def test_correct_room_refuses_cross_floor() -> None:
    fab = _make_fabric()
    await fab.async_correct_room("main", "Kitchen", _SQUARE)
    res = await fab.async_correct_room("upper", "Kitchen", _SQUARE)
    assert res == {"ok": False, "error": "room_on_other_floor", "floor_id": "main"}


@pytest.mark.asyncio
async def test_external_import_is_merge_only() -> None:
    fab = _make_fabric()
    await fab.async_correct_room("main", "Kitchen", _SQUARE)
    res = await fab.async_correct_room(
        "main", "Kitchen", _SQUARE, committed_by="external_import")
    assert res["ok"] is False and res["error"] == "exists"
    new = await fab.async_correct_room(
        "main", "Pantry", _SQUARE, committed_by="external_import")
    assert new["ok"] is True
    assert fab.rooms_flat()["Pantry"]["committed_by"] == "external_import"


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_history_appends_and_caps() -> None:
    from padspan_engine import fabric_store as fs
    fab = _make_fabric()
    await fab.async_correct_room("main", "Kitchen", _SQUARE)
    assert fab.data["history"][-1]["op"] == "correction"
    for i in range(fs._HISTORY_CAP + 20):
        fab._log_history("main", f"r{i}", "correction", 1)
    assert len(fab.data["history"]) == fs._HISTORY_CAP


# ---------------------------------------------------------------------------
# Pass 2: spatial ground truth (scanners / beacons / barriers)
# ---------------------------------------------------------------------------


def _spatial_fabric() -> FabricStore:
    return _make_fabric({
        "floors": {}, "scanner_positions_m": {}, "beacon_positions_m": {},
        "rf_barriers_m": [], "light_positions_m": {}, "history": [],
    })


@pytest.mark.asyncio
async def test_spatial_import_once_per_key() -> None:
    """A pass-1 fabric file (no spatial keys) imports each key exactly once."""
    fab = _make_fabric()
    fab.store.async_load = AsyncMock(return_value={"floors": {}, "history": []})
    legacy = {
        "scanner_positions_m": {"kitchen": {"x_m": 1.0, "y_m": 2.0, "z_m": 2.4, "floor_id": "main"}},
        "beacon_positions_m": {"b1": {"x_m": 3.0, "y_m": 4.0, "floor_id": "main", "room": "K"}},
        "rf_barriers_m": [{"name": "Wall", "points_m": [[0, 0], [1, 0]], "floor_id": "main"}],
    }
    await fab.async_setup(legacy_spatial=legacy)
    assert fab.scanner_positions_m()["kitchen"]["x_m"] == 1.0
    assert fab.beacon_positions_m()["b1"]["room"] == "K"
    assert fab.rf_barriers_m()[0]["name"] == "Wall"
    fab.store.async_save.assert_awaited()

    # Second boot: keys exist (even if emptied) — legacy must NOT re-import.
    fab2 = _make_fabric()
    fab2.store.async_load = AsyncMock(return_value={
        "floors": {}, "history": [], "scanner_positions_m": {},
        "beacon_positions_m": {}, "rf_barriers_m": [],
    })
    await fab2.async_setup(legacy_spatial=legacy)
    assert fab2.scanner_positions_m() == {}
    assert fab2.beacon_positions_m() == {}
    assert fab2.rf_barriers_m() == []


@pytest.mark.asyncio
async def test_spatial_import_on_fresh_store() -> None:
    fab = _make_fabric()
    fab.store.async_load = AsyncMock(return_value=None)
    await fab.async_setup(legacy_spatial={
        "scanner_positions_m": {"s1": {"x_m": 5, "y_m": 6, "z_m": 2, "floor_id": "main"}},
    })
    assert fab.scanner_positions_m()["s1"]["y_m"] == 6
    assert fab.beacon_positions_m() == {}
    assert fab.rf_barriers_m() == []


@pytest.mark.asyncio
async def test_spatial_update_set_and_remove() -> None:
    fab = _spatial_fabric()
    counts = await fab.async_spatial_update(
        set_scanners={
            "good": {"x_m": 1, "y_m": 2, "z_m": 2.4, "floor_id": "main", "origin": "map"},
            "bad": {"x_m": float("nan"), "y_m": 2, "z_m": 2.4},
        },
        set_beacons={"bk": {"x_m": 3, "y_m": 4, "floor_id": "main", "room": "K"}},
        op="test",
    )
    assert counts["scanners"] == 1 and counts["beacons"] == 1
    assert "bad" not in fab.scanner_positions_m()

    counts = await fab.async_spatial_update(
        remove_scanners=["good", "never-there"], remove_beacons=["bk"], op="test")
    assert counts["removed"] == 2
    assert fab.scanner_positions_m() == {} and fab.beacon_positions_m() == {}
    # History carries one entry per call, with the keys it set or removed, so a pin that went can be traced to its
    # device (T0389). A key asked for but not there is still named: the call asked for it.
    assert [h["op"] for h in fab.data["history"]] == ["test", "test"]
    assert [h.get("keys") for h in fab.data["history"]] == [["bad", "bk", "good"], ["bk", "good", "never-there"]]


@pytest.mark.asyncio
async def test_barriers_are_addressed_by_id_and_a_new_one_gets_one() -> None:
    """A wall has an identity of its own. Matching by name let two floors'
    'Barrier 1' replace each other, and list-position names renamed walls
    when the list reordered — which is why the photo had to stay their
    editor. Ids now; the name is a label; map_id is not stored."""
    fab = _spatial_fabric()
    await fab.async_spatial_update(set_barriers=[
        {"name": "Wall", "points_m": [[0, 0], [1, 0]], "floor_id": "main", "map_id": "m1"},
        {"name": "Wall", "points_m": [[2, 0], [3, 0]], "floor_id": "upper"},
    ], op="seed")
    walls = fab.rf_barriers_m()
    assert len(walls) == 2 and len({b["id"] for b in walls}) == 2   # same name, two walls
    assert all("map_id" not in b for b in walls)
    main = next(b for b in walls if b["floor_id"] == "main")
    # Re-set by id moves THAT wall and no other.
    await fab.async_spatial_update(set_barriers=[
        {**main, "points_m": [[0, 0], [0, 5]]},
    ], op="move")
    walls = fab.rf_barriers_m()
    assert len(walls) == 2
    assert next(b for b in walls if b["id"] == main["id"])["points_m"][1] == [0, 5]
    # Remove by id.
    await fab.async_spatial_update(remove_barrier_ids=[main["id"]], op="rm")
    assert [b["floor_id"] for b in fab.rf_barriers_m()] == ["upper"]


@pytest.mark.asyncio
async def test_barrier_invert_state_defaults_false_and_round_trips() -> None:
    """A linked sensor's open/closed reading normally means state=="on" is
    open — invert_state flips that for the one real sensor (Upper Garage
    Car Door Contact) that reports backwards. Absent entirely, it must
    normalize to a real False (never missing/None), and an explicit True
    must survive untouched."""
    fab = _spatial_fabric()
    await fab.async_spatial_update(set_barriers=[
        {"name": "Normal Door", "points_m": [[0, 0], [1, 0]], "floor_id": "main",
         "linked_entity_id": "binary_sensor.normal"},
        {"name": "Backwards Door", "points_m": [[2, 0], [3, 0]], "floor_id": "main",
         "linked_entity_id": "binary_sensor.backwards", "invert_state": True},
    ], op="seed")
    walls = fab.rf_barriers_m()
    normal = next(b for b in walls if b["name"] == "Normal Door")
    backwards = next(b for b in walls if b["name"] == "Backwards Door")
    assert normal["invert_state"] is False
    assert backwards["invert_state"] is True


def test_the_fabric_holds_every_kind_of_thing_with_a_position() -> None:
    """Rooms, scanners, beacons, barriers and lights all live in one store,
    in metres. If a new kind of thing appears, it belongs here too."""
    fab = _spatial_fabric()
    for key in ("scanner_positions_m", "beacon_positions_m",
                "rf_barriers_m", "light_positions_m"):
        assert key in fab.data, key
