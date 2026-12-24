# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The conversion handling its own state.

R3's arithmetic was verified elsewhere: `test_derived_world_placement.py`
proves the placement it stores is the placement it chose, and that the four
historical bugs cannot be written. This file is about the other half — the
bookkeeping the one-way conversion does around that arithmetic, where every
defect is silent and none of it shows up as a wrong number in a receipt:

  * the snapshot it refuses to run without, and whether restoring it puts the
    install back;
  * which writer a step uses, and whether that writer deletes the input of the
    step after it;
  * whether a step that derives a placement from a LEGACY stack first asks
    whether the map still has one;
  * whether a per-map marker reaches disk while the run is still going;
  * which half wins when the record and the stack disagree.

Every case here is reachable on an ordinary upgrade and every one of them
moves maps in metres.
"""

from __future__ import annotations

import json
import math
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha import fabric_truth, migrations
from custom_components.padspan_ha.const import (
    DATA_FABRIC, DATA_MAPS, DATA_MODEL, DOMAIN,
    FABRIC_STORE_KEY, MAPS_STORE_KEY, MODEL_STORE_KEY,
)
from custom_components.padspan_ha.fabric_store import FabricStore
from custom_components.padspan_ha.migrations import (
    DERIVED_PLACEMENT, DERIVED_PLACEMENT_MAPS, MARKER, PHOTO_DIVORCE,
    async_run_photo_divorce,
)
from custom_components.padspan_ha.model_store import ModelStore
from tests.engine.store_fakes import maps_store_with, migration_backup

_GAUGE = {"m_per_unit": 20.0, "source_map_id": "master"}
_SQUARE = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
           "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0}
_IDENT = {"is_master": True, "x_offset": 0.0, "y_offset": 0.0, "scale": 1.0,
          "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75}
# What step 13 leaves behind: the residue, and not one placement field.
_CONVERTED_STACK = {"z_level": 0, "ceiling_height_m": 2.4}


def _map(mid: str, stack: dict, *, name: str | None = None) -> dict:
    return {"id": mid, "name": name or mid, "floor_id": "main",
            "created": "2020-01-01T00:00:00+00:00",
            "image": {"width": 1600, "height": 1200},
            "stack": {"z_level": 0, "ceiling_height_m": 2.4, **stack},
            "room_bounds": {}, "receivers": [], "beacons": [],
            "calibration": {"mode": "none"}}


def _mdl(transforms: dict) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.hass = MagicMock()
    s.store = AsyncMock()
    s.store.async_save = AsyncMock()
    s.data = {"map_transforms": transforms, "world_gauge": dict(_GAUGE)}
    s.fabric = None
    return s


def _fab(marker: list[str] | None = None, data: dict | None = None) -> FabricStore:
    f = FabricStore.__new__(FabricStore)
    f.hass = MagicMock()
    f.store = AsyncMock()
    f.store.async_save = AsyncMock()
    f.data = data if data is not None else {
        "floors": {}, "history": [], "scanner_positions_m": {},
        "beacon_positions_m": {}, "rf_barriers_m": []}
    if marker:
        f.data[MARKER] = list(marker)
    return f


def _gap(a: dict | None, b: dict | None) -> float:
    """Corner displacement in metres, or 0.0 when there is nothing to compare."""
    g = fabric_truth.placement_disagreement_m(a, b)
    return 0.0 if g is None else g


# ═══ D1. The snapshot covers the stores the conversion writes ═══════════════
#
# The conversion is the one irreversible thing in this file, so it refuses to
# run without a snapshot. The snapshot therefore has to be worth reaching for.


class _JsonStore:
    """`homeassistant.helpers.storage.Store`, including WHEN it serialises.

    The real Store writes the JSON inside `async_save`, so a snapshot that
    holds a live reference to a store's `data` is nevertheless frozen on disk
    at the moment it is taken. Modelling that matters here: a fake that keeps
    the reference would make a round-trip test pass by aliasing.
    """

    files: dict[str, str] = {}

    def __init__(self, hass, version, key):
        self._key = key

    async def async_load(self):
        raw = _JsonStore.files.get(self._key)
        return json.loads(raw) if raw is not None else None

    async def async_save(self, data):
        _JsonStore.files[self._key] = json.dumps(data)

    async def async_remove(self):
        _JsonStore.files.pop(self._key, None)


def _populated_fabric() -> dict:
    """A house: two storeys, four scanners, beacons, walls and a history."""
    return {
        "floors": {
            "main": {"rooms": {"Kitchen": {"type": "poly",
                                           "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]}},
                     "committed": True},
            "upper": {"rooms": {"Bedroom": {"type": "poly",
                                            "points_m": [[0, 0], [3, 0], [3, 3], [0, 3]]}},
                      "committed": True},
        },
        "scanner_positions_m": {
            f"rx{i}": {"x_m": 1.0 + i, "y_m": 2.0 + i, "z_m": 2.4, "floor_id": "main"}
            for i in range(4)
        },
        "beacon_positions_m": {
            "bk1": {"x_m": 3.5, "y_m": 1.5, "floor_id": "main"}},
        "rf_barriers_m": [
            {"id": "bar_1", "x1_m": 0.0, "y1_m": 0.0, "x2_m": 4.0, "y2_m": 0.0,
             "attenuation_db": 6.0}],
        "light_positions_m": {
            "light.kitchen": {"x_m": 2.0, "y_m": 1.5, "floor_id": "main"}},
        "history": [{"op": f"op{i}", "at": "2026-01-01T00:00:00+00:00"}
                    for i in range(40)],
    }


@pytest.mark.asyncio
async def test_the_conversions_own_snapshot_restores_the_house(monkeypatch) -> None:
    """Take the snapshot the conversion takes, restore it, get the house back.

    THE COST OF GETTING THIS WRONG is not "the fabric is missing from the
    file". `ws_store_backup_restore` reads a snapshot with no fabric entry as
    one taken BEFORE the fabric store existed and CLEARS the fabric, so that
    the next boot can rebuild it from legacy geometry. There is no legacy
    geometry to rebuild it from after R3. So the one artefact an owner reaches
    for when the irreversible conversion has gone wrong was the thing that
    emptied their house — silently, under a log line announcing a pre-fabric
    restore.

    Round-tripped through a store that serialises when the real one does, so
    nothing here passes by holding a reference to the dict it is checking.
    """
    import homeassistant.helpers.storage as _hs
    from custom_components.padspan_ha.ws_backup import (
        _auto_backup, ws_store_backup_restore,
    )

    _JsonStore.files = {}
    monkeypatch.setattr(_hs, "Store", _JsonStore)

    maps = [_map("master", _IDENT), _map("annex", {"x_offset": 0.4, "y_offset": -0.2,
                                                   "scale": 0.8, "scale_x_adj": 1.0,
                                                   "rotation": 15.0, "ref_ar": 0.75})]
    mdl = _mdl({"master": {**_SQUARE, "reference_measurements": [{"m": 1}]}})
    ms = maps_store_with(maps)
    fab = _fab(data=_populated_fabric())
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_MODEL: mdl, DATA_MAPS: ms, DATA_FABRIC: fab}}

    # The fabric exactly as it stood when the snapshot was taken — captured in
    # the same call, so this is what "put it back" has to mean.
    at_snapshot: dict = {}

    async def _backup(_hass, note, keys):
        at_snapshot["keys"] = list(keys)
        at_snapshot["fabric"] = json.loads(json.dumps(fab.data))
        return await _auto_backup(_hass, note, keys)

    stats = await async_run_photo_divorce(hass, mdl, ms, fab, None, _backup)
    backup_id = stats["conversion_backup_id"]
    assert backup_id, "the conversion did not take its snapshot"
    assert FABRIC_STORE_KEY in at_snapshot["keys"], (
        "the conversion writes the fabric store — its own per-map markers live "
        "there — so its snapshot has to hold it")
    assert set(at_snapshot["keys"]) == {MAPS_STORE_KEY, MODEL_STORE_KEY,
                                        FABRIC_STORE_KEY}

    # The conversion has now run and the world copy is gone.
    assert not (set(ms.data["maps"][1]["stack"]) & {"x_offset", "scale", "rotation"})

    # The owner restores it, the way the Backup/Restore dialog does.
    conn = MagicMock()
    await ws_store_backup_restore(hass, conn, {"id": 1, "backup_id": backup_id})
    conn.send_error.assert_not_called()

    got = fab.data
    assert len(got.get("scanner_positions_m") or {}) == 4, (
        f"the restore lost scanners: {sorted((got.get('scanner_positions_m') or {}))}")
    assert sorted(got.get("floors") or {}) == ["main", "upper"]
    assert len(got.get("history") or []) == 40
    assert got.get("rf_barriers_m"), "the walls are gone"
    assert got.get("beacon_positions_m") and got.get("light_positions_m")
    assert got == at_snapshot["fabric"], "the fabric came back different"

    # And on disk, not only in memory.
    on_disk = json.loads(_JsonStore.files[FABRIC_STORE_KEY])
    assert on_disk == at_snapshot["fabric"]


# ═══ D3. No step may derive a placement from a stack that is not there ══════


def _converted_floor(n: int = 6):
    """A store the conversion has already finished with.

    Every stack is the residue and every placement is in the record — which is
    the steady state after R3, and the state any step that still reads a
    legacy stack has to survive meeting.
    """
    maps, transforms = [], {}
    for i in range(n):
        mid = f"m{i}"
        maps.append(_map(mid, dict(_CONVERTED_STACK)))
        transforms[mid] = {
            "origin_x_m": 4.0 * i - 10.0, "origin_y_m": 3.0 * i - 6.0,
            "scale_x_m": 18.0 + i, "scale_y_m": 13.5 + i,
            "rotation_rad": 0.3 + 0.1 * i, "shear_rad": 0.0,
            "floor_id": "main", "reference_measurements": [{"m": 1}],
        }
    return maps, transforms


# ═══ The class, swept ═══════════════════════════════════════════════════════


def _callers_of(attr: str) -> list[str]:
    """Top-level functions in `migrations` that CALL `.attr(...)`.

    Parsed, not grepped: a comment naming the method it deliberately does not
    call would otherwise read as a call.
    """
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(migrations))
    out = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                    and sub.func.attr == attr):
                out.append(node.name)
                break
    return sorted(out)


def _calls_in(func_name: str) -> set[str]:
    """Every attribute a top-level function actually calls."""
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(migrations))
    for node in tree.body:
        if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == func_name):
            return {sub.func.attr for sub in ast.walk(node)
                    if isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)}
    raise AssertionError(f"{func_name} is gone")
