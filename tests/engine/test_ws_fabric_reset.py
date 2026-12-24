# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Reset Spatial Model and the resync of the receivers: the commands fabric_reset_spatial and fabric_resync in the
engine (ws_fabric.py).

The first four cases are the legacy cases of tests/test_fabric_reset_spatial.py that ran the handler for its own
rules, and the fifth is the reset case of tests/test_fabric_heights.py. A legacy case put the positions, the walls and
the light straight into a fake fabric store. Its port writes them through the real fabric store's spatial writer and
its room correction, on the engine's database. The legacy case replaced the module's `_auto_backup`, and its port gives
the bridge's answer to the engine's request `auto_backup`. The fabric at the moment of the backup is read inside that
answer. A legacy case watched the fake stores' saves, and its port records the key of each store that is saved.

The cases of fabric_resync are new. No legacy case ran that handler.
"""
from __future__ import annotations

from padspan_engine import snapshot_builder
from padspan_engine.const import (CALIBRATION_STORE_KEY, DATA_FABRIC, DATA_MODEL, DOMAIN, FABRIC_STORE_KEY,
                                  MODEL_STORE_KEY, NOT_LOADED_MESSAGE)
from padspan_engine.contract import messages

from tests.engine.ws_fabric_commands import (BEACON_SET, LIGHT_SET, RESET_SPATIAL, RESYNC, backups, calibration,  # noqa: F401
                                             call, fabric, house, model, no_backup, opened, saves)

_KITCHEN = {"type": "poly", "floor_id": "main", "points_m": [[0, 0], [4, 0], [4, 4], [0, 4]]}


def _bar(id: str, name: str, floor_id: str) -> dict:
    return {"id": id, "name": name, "floor_id": floor_id, "material": "drywall", "points_m": [[0, 0], [3, 0]]}


async def _setup(engine) -> None:
    """The legacy fabric: a room, a receiver, a beacon, three walls (two with one name), a light, two map placements
    and a calibration point with its metres."""
    fab = fabric(engine)
    await fab.async_correct_room("main", "Kitchen", dict(_KITCHEN))
    await fab.async_spatial_update(
        set_scanners={"AA:01": {"x_m": 1, "y_m": 1, "z_m": 1, "floor_id": "main"}},
        set_beacons={"ibeacon:x": {"x_m": 2, "y_m": 2, "floor_id": "main"}},
        set_barriers=[_bar("bar_a", "Barrier 1", "main"), _bar("bar_b", "Barrier 1", "upper"),
                      _bar("bar_c", "Barrier 2", "main")],
        set_lights={"light.hall": {"x_m": 1, "y_m": 2, "floor_id": "main"}},
        op="test")
    model(engine).data["map_transforms"] = {"m1": {"scale": 1}, "m2": {"scale": 2}}
    calibration(engine).data["points"] = [{"room": "Kitchen", "map_id": "m1", "x_frac": 0.2, "y_frac": 0.3,
                                           "x_m": 1.25, "y_m": 2.5}]


def _backup_ok(engine) -> dict:
    """The bridge makes the backup, and the answer records what the fabric held when the backup was asked for."""
    seen: dict = {}
    fab = fabric(engine)

    def _answer(kind, data):
        seen["keys"] = list(data["store_keys"])
        seen["scanners"] = len(fab.data["scanner_positions_m"])
        seen["barriers"] = len(fab.data["rf_barriers_m"])
        return messages.Result(ok=True, result="bk_test")

    engine.bridge.handler = _answer
    return seen


# ═══ fabric_reset_spatial ═════════════════════════════════════════════════════

async def test_the_reset_clears_what_it_says(house, monkeypatch) -> None:
    """Port of tests/test_fabric_reset_spatial.py::test_the_reset_clears_what_it_says."""
    await _setup(house)
    seen = _backup_ok(house)
    saved = saves(monkeypatch)
    result = await call(house, RESET_SPATIAL)
    assert "error" not in result, result
    fab = fabric(house)
    assert fab.data["scanner_positions_m"] == {}
    assert fab.data["beacon_positions_m"] == {}
    assert fab.data["rf_barriers_m"] == [], "a barrier survived the reset"
    assert FABRIC_STORE_KEY in saved
    # What the Health toast reads.
    assert result["removed"] == 5
    assert result["backup_id"] == "bk_test"
    # The backup was taken of the fabric, BEFORE anything was cleared.
    assert seen == {"keys": [FABRIC_STORE_KEY], "scanners": 1, "barriers": 3}


async def test_rooms_lights_placements_and_calibration_points_are_not_touched(house, monkeypatch) -> None:
    """Port of tests/test_fabric_reset_spatial.py::test_rooms_lights_placements_and_calibration_points_are_not_touched.
    The confirmation: "Room shapes, lights, map placements and calibration points are NOT touched." Map placements and
    calibration metres have nothing left to rebuild them."""
    await _setup(house)
    kitchen = dict(fabric(house).rooms_flat()["Kitchen"])
    _backup_ok(house)
    saved = saves(monkeypatch)
    await call(house, RESET_SPATIAL)
    assert fabric(house).rooms_flat()["Kitchen"] == kitchen
    assert "light.hall" in fabric(house).data["light_positions_m"]
    assert model(house).data["map_transforms"] == {"m1": {"scale": 1}, "m2": {"scale": 2}}, "map placements were wiped"
    assert MODEL_STORE_KEY not in saved
    point = calibration(house).data["points"][0]
    assert (point["x_m"], point["y_m"]) == (1.25, 2.5), "calibration metres were wiped"
    assert CALIBRATION_STORE_KEY not in saved


async def test_no_backup_no_reset(house, monkeypatch) -> None:
    """Port of tests/test_fabric_reset_spatial.py::test_no_backup_no_reset."""
    await _setup(house)
    no_backup(house)
    saved = saves(monkeypatch)
    result = await call(house, RESET_SPATIAL)
    assert result == {"error": "backup_failed", "message": "Could not take a backup first, so nothing was reset."}
    fab = fabric(house)
    assert len(fab.data["scanner_positions_m"]) == 1
    assert len(fab.data["beacon_positions_m"]) == 1
    assert len(fab.data["rf_barriers_m"]) == 3
    assert FABRIC_STORE_KEY not in saved


async def test_nothing_to_clear_takes_no_backup(house) -> None:
    """Port of tests/test_fabric_reset_spatial.py::test_nothing_to_clear_takes_no_backup. Pressing Reset again after a
    reset found nothing and still took a backup, and each one pushed an older backup out of the list."""
    result = await call(house, RESET_SPATIAL)
    assert result == {"ok": True, "cleared": True, "removed": 0, "backup_id": None}
    assert backups(house) == [], "a backup was taken of a fabric with nothing to clear"


async def test_a_beacon_removed_takes_its_height_and_reset_spatial_keeps_the_lights(house) -> None:
    """Port of tests/test_fabric_heights.py::test_a_beacon_removed_takes_its_height_and_reset_spatial_keeps_the_lights.
    Reset Spatial Model clears the beacons and their heights with them. It keeps the placed lights and devices, and so
    their heights, as its own warning says. The light and the beacon are placed through the engine's commands."""
    eid = "light.island_pendant"
    placed = await call(house, LIGHT_SET, entity_id=eid, x_m=4.5, y_m=-2.25, floor_id="main", color="#ff0000",
                        z_m=2.1)
    assert placed.get("ok") is True, placed
    pinned = await call(house, BEACON_SET, key="ble:aa", x_m=1.0, y_m=1.0, floor_id="main", z_m=0.9)
    assert pinned.get("ok") is True, pinned
    assert fabric(house).data["beacon_heights_m"] == {"ble:aa": 0.9}
    _backup_ok(house)
    result = await call(house, RESET_SPATIAL)
    assert "error" not in result, result
    assert fabric(house).data["beacon_positions_m"] == {} and fabric(house).data["beacon_heights_m"] == {}
    assert model(house).light_positions_m()[eid]["z_m"] == 2.1


async def test_the_reset_refuses_while_the_fabric_store_is_missing(house) -> None:
    """New: no fabric store, the legacy refusal no_fabric, and no backup."""
    house.data[DOMAIN].pop(DATA_FABRIC)
    result = await call(house, RESET_SPATIAL)
    assert result == {"error": "no_fabric", "message": NOT_LOADED_MESSAGE}
    assert backups(house) == []


# ═══ fabric_resync ════════════════════════════════════════════════════════════

def _clean(engine, monkeypatch, counts: dict) -> None:
    """The model store's clean rebuild, stood in for: it gives these counts and changes nothing."""
    async def _resync_clean():
        return dict(counts)
    monkeypatch.setattr(model(engine), "async_resync_clean", _resync_clean)


def _snapshot(monkeypatch, radios: list[dict]) -> list:
    """The live snapshot, with these radios. Each call is recorded."""
    calls: list = []

    async def _live(engine):
        calls.append(engine)
        return {"ble": {"radios": radios}}
    monkeypatch.setattr(snapshot_builder, "_live_snapshot", _live)
    return calls


async def test_the_resync_prunes_what_is_no_radio_and_files_each_radio(house, monkeypatch) -> None:
    """New: with the solver running, a receiver from Home Assistant that is no radio of the snapshot goes, a manual
    one stays, and each radio of the snapshot is filed in its area. The reply holds the rebuild's counts."""
    _clean(house, monkeypatch, {"removed": 2, "added": 1})
    house.data[DOMAIN]["presence_coordinator"] = object()
    model(house).data["scanners"] = {"r2": {"room": "Hall", "floor_id": "main", "source_type": "ha_sync"},
                                     "r3": {"room": "Den", "floor_id": "main", "source_type": "manual"}}
    calls = _snapshot(monkeypatch, [{"source": "r1", "area_name": "Den"}])
    result = await call(house, RESYNC)
    assert result == {"ok": True, "removed": 2, "added": 1, "pruned": 1, "final_count": 2}
    scanners = model(house).data["scanners"]
    assert set(scanners) == {"r1", "r3"} and scanners["r1"]["room"] == "Den"
    assert scanners["r1"]["source_type"] == "ha_sync" and len(calls) == 2


async def test_without_the_solver_the_resync_prunes_nothing_and_its_snapshot_step_fails_quietly(
        house, monkeypatch) -> None:
    """New: the legacy handler imported `_live_snapshot` inside the function, so the name is local to the whole
    body. With no solver the import never runs, the later snapshot step raises, and the handler swallows it, as the
    legacy handler did. Nothing is pruned or filed, and the reply is still ok."""
    _clean(house, monkeypatch, {"removed": 0, "added": 0})
    house.data[DOMAIN].pop("presence_coordinator", None)
    model(house).data["scanners"] = {"r2": {"room": "Hall", "floor_id": "main", "source_type": "ha_sync"}}
    calls = _snapshot(monkeypatch, [{"source": "r1", "area_name": "Den"}])
    result = await call(house, RESYNC)
    assert result == {"ok": True, "removed": 0, "added": 0, "pruned": 0, "final_count": 1}
    assert set(model(house).data["scanners"]) == {"r2"} and calls == []


async def test_the_resync_refuses_while_the_model_store_is_missing(house) -> None:
    """New: the legacy refusal no_model."""
    house.data[DOMAIN].pop(DATA_MODEL)
    assert await call(house, RESYNC) == {"error": "no_model", "message": NOT_LOADED_MESSAGE}
