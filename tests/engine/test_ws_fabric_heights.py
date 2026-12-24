# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A device's height lives in its one placement record: the commands fabric_light_position_set,
fabric_light_height_set, fabric_light_remove, fabric_beacon_position_set and fabric_beacon_height_set in the engine
(ws_fabric.py).

The cases came from the legacy file tests/test_fabric_heights.py, and the last one from tests/test_size_limits.py. A
case here runs on the engine's database, with the real model store and the real fabric store that the engine's start
makes (ws_fabric_commands.py). A legacy case sent each message through the command's own schema first. The bridge
checks the schema, so a case here sends what the schema gives the handler: `_z` turns a height into a number as the
schema's `vol.Coerce(float)` does. A legacy case counted the saves of a fake fabric store, and a case here counts the
writes of the fabric's row. A legacy case that put a height straight into the fabric's data does that with the real
fabric store's data.

Held with the bridge, in the legacy file: the registration and the schemas of the commands, an older PadSpan's schema
over a stored record, the backup and its restore (ws_backup.py), and Reset Spatial Model (fabric_reset_spatial, a
command that a later step moves).
"""
from __future__ import annotations

import copy
import math

import pytest

from padspan_engine import ws_fabric
from padspan_engine.const import FABRIC_STORE_KEY, MAX_HEIGHT_M

from tests.engine.ws_fabric_commands import (BEACON_HEIGHT, BEACON_SET, LIGHT_HEIGHT, LIGHT_REMOVE, LIGHT_SET,  # noqa: F401
                                             call, fabric, house, model, opened, saves, tier)


def _z(value):
    """A height as the schema `vol.Any(None, vol.Coerce(float))` hands it to the handler."""
    return None if value is None else float(value)


async def _place(engine, eid="light.island_pendant", **more) -> dict:
    return await call(engine, LIGHT_SET, **{"entity_id": eid, "x_m": 4.5, "y_m": -2.25, "floor_id": "main",
                                            "color": "#ff0000", **more})


def _rec(engine, eid="light.island_pendant") -> dict:
    return model(engine).light_positions_m()[eid]


def _fabric_writes(keys: list[str]) -> int:
    return keys.count(FABRIC_STORE_KEY)


# ═══ the placement record carries it ═════════════════════════════════════════

async def test_a_placement_can_carry_a_height_and_without_one_has_none(house) -> None:
    assert (await _place(house))["ok"] and "z_m" not in _rec(house), "no value means the default for its kind"
    assert (await _place(house, z_m=1.65))["ok"]
    r = _rec(house)
    assert r["z_m"] == 1.65 and (r["x_m"], r["y_m"], r["floor_id"]) == (4.5, -2.25, "main")


async def test_a_save_without_a_height_keeps_the_stored_one_and_only_null_clears_it(house) -> None:
    """Dragging a device on the Atlas re-saves its whole record without a
    height: it must never wipe the one set for Live Aboard."""
    await _place(house, z_m=2.4)
    await call(house, LIGHT_SET, entity_id="light.island_pendant", x_m=1.0, y_m=2.0, floor_id="main", width_cm=40.0)
    r = _rec(house)
    assert r["z_m"] == 2.4 and (r["x_m"], r["y_m"], r["width_cm"]) == (1.0, 2.0, 40.0), "moved, height kept"
    assert (await _place(house, z_m=None))["ok"] and _rec(house)["z_m"] is None, "an explicit null clears it: the default, chosen"
    await _place(house)
    assert _rec(house)["z_m"] is None, "and a later save without one does not bring it back"


@pytest.mark.parametrize("given,kept", [
    (2.456, 2.46), (0, 0.0), (-1.0, 0.0), (MAX_HEIGHT_M + 50, MAX_HEIGHT_M), ("1.2", 1.2), (3, 3.0),
])
async def test_a_height_is_kept_like_a_scanners(house, given, kept) -> None:
    """0 to MAX_HEIGHT_M, to the centimetre (ModelStore.async_set_scanner_z_m)."""
    assert (await _place(house, z_m=_z(given)))["ok"]
    assert _rec(house)["z_m"] == kept


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), "nan", "-inf"])
async def test_not_a_height_is_refused_and_nothing_changes(house, bad) -> None:
    await _place(house, z_m=1.0)
    before = copy.deepcopy(fabric(house).data)
    got = await _place(house, z_m=_z(bad))
    assert got.get("error") == "invalid" and "z_m" in got["message"]
    assert fabric(house).data == before


async def test_every_device_class_placed_like_a_light_takes_a_height(house) -> None:
    """Lights, fans, motion, temperature/humidity/air, leak sensors and locks
    share the one record and the one command."""
    eids = ["light.pot_1", "fan.lounge", "binary_sensor.hall_motion", "sensor.lounge_temperature",
            "binary_sensor.sink_leak", "lock.front_door"]
    for e in eids:
        assert (await _place(house, e, z_m=1.0))["ok"], e
    assert all(_rec(house, e)["z_m"] == 1.0 for e in eids)


# ═══ the height alone ═════════════════════════════════════════════════════════

async def test_the_height_alone_changes_only_the_height(house) -> None:
    await _place(house, width_cm=60.0, rotation=30.0, label="Island")
    before = copy.deepcopy(_rec(house))
    got = await call(house, LIGHT_HEIGHT, entity_id="light.island_pendant", z_m=1.7)
    assert got == {"ok": True, "heights": {"light.island_pendant": 1.7}}
    after = _rec(house)
    assert after.pop("z_m") == 1.7 and after == before, "x, y, floor and looks exactly as they were"
    got = await call(house, LIGHT_HEIGHT, entity_id="light.island_pendant", z_m=None)
    after = _rec(house)
    assert got["heights"] == {"light.island_pendant": None} and after.pop("z_m") is None and after == before


async def test_the_height_alone_goes_through_the_fabric_write_and_its_history(house, monkeypatch) -> None:
    await _place(house)
    written = saves(monkeypatch)
    await call(house, LIGHT_HEIGHT, entity_id="light.island_pendant", z_m=2.0)
    assert _fabric_writes(written) == 1
    assert fabric(house).data["history"][-1]["op"] == "light_height_set"
    # The same height again: nothing to write.
    await call(house, LIGHT_HEIGHT, entity_id="light.island_pendant", z_m=2.0)
    assert _fabric_writes(written) == 1


async def test_many_heights_in_one_write_all_or_nothing(house, monkeypatch) -> None:
    for e in ("light.pot_1", "light.pot_2", "light.pot_3"):
        await _place(house, e)
    written = saves(monkeypatch)
    got = await call(house, LIGHT_HEIGHT, heights={"light.pot_1": 2.6, "light.pot_2": 2.6, "light.pot_3": None})
    assert got["ok"] and _fabric_writes(written) == 1
    assert _rec(house, "light.pot_1")["z_m"] == 2.6 and _rec(house, "light.pot_3")["z_m"] is None
    before = copy.deepcopy(fabric(house).data)
    got = await call(house, LIGHT_HEIGHT, heights={"light.pot_1": 1.0, "light.not_placed": 1.0})
    assert got["error"] == "not_found" and "light.not_placed" in got["message"]
    assert fabric(house).data == before, "one device with no record: nothing written"


@pytest.mark.parametrize("msg", [
    {},                                                  # neither form
    {"entity_id": "light.pot_1"},                        # no z_m
    {"z_m": 1.0},                                        # no id
    {"entity_id": "light.pot_1", "z_m": 1.0, "heights": {"light.pot_1": 1.0}},
    {"heights": {}},
    {"heights": {"light.pot_1": 1.0}, "z_m": 2.0},
    {"heights": {"light.pot_1": float("nan")}},
    {"entity_id": "  ", "z_m": 1.0},
])
async def test_the_height_command_says_what_it_needs(house, msg) -> None:
    await _place(house, "light.pot_1")
    before = copy.deepcopy(fabric(house).data)
    assert (await call(house, LIGHT_HEIGHT, **msg)).get("error") == "invalid"
    assert fabric(house).data == before


async def test_the_height_alone_has_the_placement_gate(house) -> None:
    await _place(house)
    before = copy.deepcopy(fabric(house).data)
    tier(house, "free")
    got = await call(house, LIGHT_HEIGHT, entity_id="light.island_pendant", z_m=2.0)
    assert got["error"] == "pro_required" and fabric(house).data == before
    got = await call(house, LIGHT_SET, entity_id="light.island_pendant", x_m=0.0, y_m=0.0, z_m=2.0)
    assert got["error"] == "pro_required" and fabric(house).data == before


# ═══ fixed beacons: the same ══════════════════════════════════════════════════

async def test_a_fixed_beacon_takes_a_height_kept_through_a_re_pin(house) -> None:
    mdl = model(house)
    assert (await call(house, BEACON_SET, key="ble:aa", x_m=1.0, y_m=1.0, floor_id="main", room="Hall", z_m=0.9))["ok"]
    assert mdl.beacon_positions_m()["ble:aa"]["z_m"] == 0.9
    await call(house, BEACON_SET, key="ble:aa", x_m=2.0, y_m=1.0, floor_id="main", room="Hall")
    assert mdl.beacon_positions_m()["ble:aa"]["z_m"] == 0.9 and mdl.beacon_positions_m()["ble:aa"]["x_m"] == 2.0
    got = await call(house, BEACON_HEIGHT, key="ble:aa", z_m=2.1)
    assert got == {"ok": True, "heights": {"ble:aa": 2.1}}
    b = mdl.beacon_positions_m()["ble:aa"]
    assert (b["x_m"], b["y_m"], b["room"], b["z_m"]) == (2.0, 1.0, "Hall", 2.1)
    assert fabric(house).data["history"][-1]["op"] == "beacon_height_set"
    await call(house, BEACON_HEIGHT, key="ble:aa", z_m=None)
    assert mdl.beacon_positions_m()["ble:aa"]["z_m"] is None
    assert (await call(house, BEACON_HEIGHT, key="ble:zz", z_m=1.0))["error"] == "not_found"


# ═══ reading a record with a height ══════════════════════════════════════════

async def test_model_get_hands_the_record_over_whole(house) -> None:
    """The panel spreads model_get's whole answer (test_model_get_floor_payload):
    the height reaches it with the record, no new key."""
    await _place(house, z_m=1.65)
    assert model(house).light_positions_m()["light.island_pendant"]["z_m"] == 1.65


# ═══ presence and positioning: exactly as before ═════════════════════════════

async def _house_model(engine):
    """The legacy `_house_model`: its floors, rooms, receivers and wall in the real stores' data, then its devices and
    its beacon placed through the commands."""
    mdl = model(engine)
    mdl.data["floors"] = [{"id": "main", "name": "Main", "level": 0, "floor_to_floor_m": 2.7},
                          {"id": "up", "name": "Up", "level": 1}]
    fab = fabric(engine)
    fab.data["floors"] = {"main": {"committed": False, "rooms": {
        "Kitchen": {"type": "poly", "floor_id": "main", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]},
        "Hall": {"type": "poly", "floor_id": "main", "points_m": [[4, 0], [8, 0], [8, 3], [4, 3]]}}},
        "up": {"committed": False, "rooms": {
            "Bed": {"type": "poly", "floor_id": "up", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]}}}}
    fab.data["scanner_positions_m"] = {
        "aa:01": {"x_m": 1.0, "y_m": 1.0, "z_m": 2.2, "floor_id": "main"},
        "aa:02": {"x_m": 6.0, "y_m": 2.0, "z_m": 0.4, "floor_id": "main"},
        "aa:03": {"x_m": 2.0, "y_m": 2.0, "floor_id": "up"}}
    fab.data["rf_barriers_m"] = [{"id": "bar_1", "name": "Wall", "material": "brick", "floor_id": "main",
                                  "points_m": [[4, 0], [4, 3]]}]
    for i, (e, x) in enumerate((("light.pot_1", 1.0), ("binary_sensor.hall_motion", 6.0), ("lock.front", 7.5))):
        await _place(engine, e, x_m=x, y_m=1.0 + i)
    await call(engine, BEACON_SET, key="ble:tag", x_m=5.0, y_m=1.5, floor_id="main")
    return mdl


def _presence_inputs(mdl) -> dict:
    """Everything presence and positioning read from the model
    (presence_coordinator: scanners, their absolute heights, rooms, their
    centroids and floors, walls, the floor stack, the pinned beacons' x, y,
    room and floor; calibration_store: the absolute heights)."""
    return copy.deepcopy({
        "scanners": mdl.scanner_positions_m(), "abs_z": mdl.scanner_absolute_z_m(),
        "rooms": mdl.room_geometry_m(), "centroids": mdl.room_centroids_m(),
        "barriers": mdl.rf_barriers_m(), "bases": mdl.floor_base_elevations_m(),
        "stack": mdl.floor_stack_index(),
        "pinned": {k: {f: v.get(f) for f in ("room", "floor_id", "x_m", "y_m")}
                   for k, v in mdl.beacon_positions_m().items()},
        "room_at": [mdl.beacon_room_from_geometry(x, y, "main") for x, y in ((1, 1), (6, 2), (9, 9))],
        "placed_xy": {k: (v["x_m"], v["y_m"], v["floor_id"]) for k, v in mdl.light_positions_m().items()},
    })


async def test_a_height_on_a_light_record_changes_nothing_in_presence(house) -> None:
    mdl = await _house_model(house)
    before = _presence_inputs(mdl)
    await call(house, LIGHT_HEIGHT, heights={"light.pot_1": 2.6, "binary_sensor.hall_motion": 2.2, "lock.front": 1.0})
    await call(house, BEACON_HEIGHT, key="ble:tag", z_m=0.9)
    await _place(house, "light.pot_1", x_m=1.0, y_m=1.0)        # a drag keeps the height and changes nothing else
    assert _rec(house, "light.pot_1")["z_m"] == 2.6
    assert _presence_inputs(mdl) == before


# ═══ review 2026-10-05: rolling back, Default, Auto position ═════════════════

async def test_a_stored_record_never_carries_a_height_so_an_older_padspan_can_save_it(house) -> None:
    """The legacy case also sends the stored record through an older PadSpan's schema, which has no z_m. That schema
    is the bridge's, and that part stays in the legacy file."""
    await _place(house, z_m=1.65)
    await call(house, LIGHT_HEIGHT, entity_id="light.island_pendant", z_m=1.7)
    stored = fabric(house).data["light_positions_m"]["light.island_pendant"]
    assert "z_m" not in stored and fabric(house).data["light_heights_m"] == {"light.island_pendant": 1.7}
    assert _rec(house)["z_m"] == 1.7, "the model still hands the record over with its height"
    await call(house, BEACON_SET, key="ble:aa", x_m=1.0, y_m=1.0, z_m=0.9)
    assert "z_m" not in fabric(house).data["beacon_positions_m"]["ble:aa"]
    assert model(house).beacon_positions_m()["ble:aa"]["z_m"] == 0.9


async def test_default_is_a_decided_height_that_beats_any_other_copy(house) -> None:
    """null is "the default for its kind, chosen": the record says so (z_m
    None), so nothing else (a height still in Live Aboard's file) stands in."""
    await _place(house)
    assert "z_m" not in _rec(house), "never set: undecided"
    await call(house, LIGHT_HEIGHT, entity_id="light.island_pendant", z_m=None)
    assert "z_m" in _rec(house) and _rec(house)["z_m"] is None
    assert fabric(house).data["light_heights_m"] == {"light.island_pendant": None}


async def test_auto_position_takes_the_height_with_the_record(house) -> None:
    """Re-review finding 2: a height lives only beside its record. One left
    behind came back hidden when the device was placed again, over a newer
    height Live Aboard had put in its file meanwhile."""
    await _place(house, z_m=2.1)
    await call(house, LIGHT_REMOVE, entity_id="light.island_pendant")
    assert "light.island_pendant" not in model(house).light_positions_m()
    assert fabric(house).data["light_heights_m"] == {}, "no height left without its record"
    await _place(house)                                          # dropped on the map again, no height sent
    assert "z_m" not in _rec(house), "a new record starts with only the height its save gives"
    await call(house, LIGHT_REMOVE, entity_id="light.island_pendant")
    await _place(house, z_m=0.9)
    assert _rec(house)["z_m"] == 0.9


async def test_a_height_an_older_padspan_left_behind_never_joins_a_new_record(house) -> None:
    """An older PadSpan keeps the fabric whole but knows nothing of heights:
    removing a record there leaves its height, and an entity id used again
    must not inherit it."""
    fabric(house).data["light_heights_m"] = {"light.island_pendant": 2.4, "light.other": 1.0}
    await _place(house)
    assert "z_m" not in _rec(house)
    assert fabric(house).data["light_heights_m"] == {"light.other": 1.0}, "only the one placed again is touched"


# ═══ gaps review 2026-10-06, finding 1: Live Aboard's file's copy goes stale ═

async def test_auto_position_lists_the_files_copy_of_a_cleared_height_as_out_of_date(house) -> None:
    mdl = model(house)
    await _place(house, z_m=2.1)
    await _place(house, eid="light.hall_sconce")                               # no height decided
    await _place(house, eid="sensor.lounge_temperature")
    await call(house, LIGHT_HEIGHT, entity_id="sensor.lounge_temperature", z_m=None)   # Default chosen
    for eid in ("light.island_pendant", "light.hall_sconce", "sensor.lounge_temperature"):
        await call(house, LIGHT_REMOVE, entity_id=eid)
    assert mdl.light_heights_gone() == ["light.island_pendant", "sensor.lounge_temperature"], \
        "a height, or Default, cleared with its record; the sconce had none, so the file's stays its height"
    await _place(house)                                                        # dropped again, no height sent
    assert mdl.light_heights_gone() == ["light.island_pendant", "sensor.lounge_temperature"], "still out of date"
    assert "z_m" not in _rec(house)
    await fabric(house).async_spatial_update(file_heights_set=["light.island_pendant", "light.never"], op="house3d_heights")
    assert mdl.light_heights_gone() == ["sensor.lounge_temperature"], "a height written to the file since is the newest"


async def test_nothing_is_listed_for_a_house_that_never_clears_a_height(house, monkeypatch) -> None:
    """No new key in the fabric file until a decided height is removed."""
    written = saves(monkeypatch)
    await _place(house)
    await call(house, LIGHT_REMOVE, entity_id="light.island_pendant")
    await fabric(house).async_spatial_update(file_heights_set=["light.island_pendant"])
    assert "light_heights_gone" not in fabric(house).data and model(house).light_heights_gone() == []
    assert _fabric_writes(written) == 2, "the place and the removal; taking nothing off writes nothing"


# ═══ tests/test_size_limits.py ═══════════════════════════════════════════════

async def test_a_height_above_its_floor_is_within_10_km_for_lights_and_beacons(house) -> None:
    """The legacy case read the text `_height_ok(msg.get("z_m"))` in each handler. Here each command runs with a
    height past 10 km and refuses it, and the check itself answers as before."""
    for name, idk, ident in ((LIGHT_SET, "entity_id", "light.pot_1"), (BEACON_SET, "key", "ble:aa")):
        got = await call(house, name, **{idk: ident, "x_m": 1.0, "y_m": 1.0, "z_m": 1e308})
        assert got["error"] == "invalid" and "z_m" in got["message"], name
    assert ws_fabric._height_ok(2.4) and ws_fabric._height_ok(None)
    assert not ws_fabric._height_ok(1e308) and not ws_fabric._height_ok(-1e308)
    assert math.isfinite(ws_fabric.POSITION_MAX_M)
