# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A save is only a save when the file holds what was written.

Home Assistant's Store logs a failed write and returns normally. SafeStore
used to read the file back and check only that something came back, so it
found the OLD file and called the save good. Now it watches the Store's own
write: that write must return without an error, and (Home Assistant 2025.12
and later) a digest of the text it wrote is compared with the file's. A save
that did not reach the disk is reported as failed, logged once, counted and
raised as a repair notice, and nothing here ever writes, deletes or restores
a file to "fix" it.

The stand-ins below write real files the way Home Assistant does (the text is
made when the write starts, then written to a temporary file that is moved
into place); tests_ha/test_safe_store_real.py does the same with Home
Assistant's own Store.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest


def _hass():
    h = MagicMock()

    async def _executor(fn, *args):
        return fn(*args)

    h.async_add_executor_job = _executor
    return h


def _run(coro):
    return asyncio.run(coro)


# ═══ what the stores hand over ════════════════════════════════════════════════
# Each store, built the way its own tests build it and changed through its own
# methods: what it hands to a save comes back from a JSON file unchanged (no
# tuple, no key that is not text, nothing JSON cannot hold). The check above
# does not depend on this (it compares the text Home Assistant wrote), but a store that
# starts keeping such a value will read something else back after a restart,
# and this is where that shows.

class _Handed:
    """In a store's `.store`: every save, checked as the store hands it over."""

    def __init__(self) -> None:
        self.saves = 0
        self.changed: list[str] = []

    async def async_load(self):
        return None

    async def async_save(self, data) -> bool:
        self.saves += 1
        try:
            same = json.loads(json.dumps(data)) == data
        except (TypeError, ValueError) as exc:
            self.changed.append(str(exc))
            return True
        if not same:
            self.changed.append(f"save {self.saves} reads back different")
        return True


def _bare(cls, data: dict):
    obj = cls.__new__(cls)
    obj.engine = _hass()
    obj.store = _Handed()
    obj.data = data
    return obj


_READINGS = [{"source": "aa:bb:cc:dd:ee:01", "name": "Kitchen proxy", "rssi_samples": [-61.0, -63.5, -60.0] * 7},
             {"source": "aa:bb:cc:dd:ee:02", "name": "Hall proxy", "rssi_samples": [-72.0, -75.0, -71.5] * 7}]


async def _calibration():
    from padspan_engine.calibration_store import CalibrationStore
    from padspan_engine.random_forest import RandomForestLocator
    cal = _bare(CalibrationStore, {"points": [], "model": {}})
    cal._rf, cal._model = RandomForestLocator(), None
    ids = []
    for i in range(6):
        p = await cal.async_add_point({"x_m": 1.0 + i, "y_m": 2.5, "floor_id": "main", "room": "Kitchen" if i < 3 else "Hall",
                                       "label": f"spot {i}", "device_id": "phone", "scanner_readings": _READINGS})
        ids.append(p["id"])
    cal.compute_model(maps_data=[])
    await cal.async_delete_point(ids[0])
    assert len(cal.data["points"]) == 5 and cal.data["model"]["point_count"] == 6
    return cal


async def _fabric():
    from padspan_engine.fabric_store import FabricStore
    fab = _bare(FabricStore, {"floors": {}, "history": []})
    await fab.async_correct_room("main", "Kitchen", {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]})
    counts = await fab.async_spatial_update(
        set_scanners={"aa:bb:cc:dd:ee:01": {"x_m": 1, "y_m": 2, "z_m": 2.4, "floor_id": "main", "origin": "map"}},
        set_beacons={"ble:1": {"x_m": 3, "y_m": 4, "floor_id": "main", "room": "Kitchen"}},
        set_lights={"light.kitchen": {"x_m": 1.0, "y_m": 1.0, "floor_id": "main", "z_m": 2.2}},
        set_barriers=[{"name": "Wall", "points_m": [[0, 0], [1, 0]], "floor_id": "main"}])
    assert counts["scanners"] == counts["beacons"] == counts["barriers"] == counts["lights"] == 1
    return fab


async def _model():
    from padspan_engine.model_store import ModelStore
    mdl = _bare(ModelStore, {"map_transforms": {}})
    mdl.fabric = None
    await mdl.async_update(floors=[{"id": "main", "name": "Main"}, {"id": "up", "name": "Upstairs"}],
                           room_meta={"Kitchen": {"floor_id": "main", "color": "#123456"}})
    await mdl.async_set_scanner("aa:bb:cc:dd:ee:01", "Kitchen", "main")
    await mdl.async_set_adjacency("Kitchen", ["Hall"])
    await mdl.async_set_map_transform("m1", {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 90.0,
                                             "scale_y_m": 70.0, "rotation_rad": 0.0, "floor_id": "main"})
    assert mdl.data["map_transforms"]["m1"]["scale_x_m"] == 90.0 and len(mdl.data["floors"]) == 2
    return mdl


async def _maps(tmp_path):
    from padspan_engine.maps_store import MapsStore
    ms = _bare(MapsStore, {"maps": []})
    ms.maps_dir = tmp_path / "maps"
    ms.maps_dir.mkdir()
    info = await ms.async_add_map("Ground", "g.png", "image/png", 1600, 1200, "", allow_no_image=True)
    await ms.async_update_map(
        info["id"], notes="front door is north",
        receivers=[{"id": "r1", "source": "aa:bb:cc:dd:ee:01", "name": "Kitchen proxy", "x_frac": 0.25, "y_frac": 0.5}],
        calibration={"mode": "two_point", "px_per_meter": 42.5,
                     "reference_points": [{"x": 0.1, "y": 0.2}, {"x": 0.8, "y": 0.2}]},
        room_bounds={"Kitchen": {"type": "poly", "points": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5]]}})
    assert ms.data["maps"][0]["calibration"]["px_per_meter"] == 42.5
    return ms


async def _settings(tmp_path):
    from padspan_engine.settings_store import SettingsStore
    h = _hass()
    h.config.path = lambda *parts: str(tmp_path.joinpath(*parts))
    h.data = {}
    st = SettingsStore(h)
    st.store = _Handed()
    await st.async_load()
    await st.async_set(followed_addrs=["AA:BB:CC:DD:EE:FF"], atlas_3d_enabled=True)
    assert len(st.data) > 20 and st.data["followed_addrs"] == ["AA:BB:CC:DD:EE:FF"]
    return st


async def _house3d(tmp_path):
    from padspan_engine import house3d_store as H
    out = H.apply_edit(H.empty(), {
        "openings": {"win_5e6f7a8b": {"kind": "window", "floor_id": "main", "a_m": [2.1, -9.23], "b_m": [3.3, -9.23],
                                      "sill_m": 0.9, "head_m": 2.1},
                     "door_0a1b2c3d": {"kind": "door", "floor_id": "main", "a_m": [5.0, 0.0], "b_m": [5.0, 0.9],
                                       "head_m": 2.03, "hinge": "left", "swing": "in"}},
        "lights": {"light.kitchen": {"z_m": 1.55}},
        "devices": {"sensor.kitchen_temperature": {"z_m": 1.5}}})
    st = SimpleNamespace(store=_Handed(), data=out)
    await st.store.async_save(out)
    assert len(out["openings"]) == 2
    return st


@pytest.mark.parametrize("build", [_calibration, _fabric, _model, _maps, _settings, _house3d])
def test_what_each_store_saves_comes_back_from_json_unchanged(build, tmp_path, monkeypatch):
    from padspan_engine import settings_store
    monkeypatch.setattr(settings_store, "Store", lambda *a, **k: _Handed())   # for SettingsStore(hass)
    store = _run(build(tmp_path) if build in (_maps, _settings, _house3d) else build())
    assert store.store.saves >= 1, "the store saved nothing: the test did not exercise it"
    assert store.store.changed == []
    assert json.loads(json.dumps(store.data)) == store.data
