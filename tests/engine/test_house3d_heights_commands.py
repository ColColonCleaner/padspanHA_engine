# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard's heights of the devices with no placement record: house3d_edit's heights_set, on the engine.

The case came from the legacy file tests/test_house3d_heights.py, which ran the move of the heights onto the placement
records (house3d_heights.py, a module that has not moved into the engine) with a real fabric store on disk, then
called the websocket handler. The case here keeps its legacy name, its docstring and each assertion of the command:
the fabric store is a stand-in with the two names that the command reads (light_heights_gone and
async_spatial_update), as in tests/engine/test_ws_house3d.py. The legacy write failed as one that Home Assistant's
store swallows; the engine's store raises when its transaction fails, and the case makes it raise.

What stays in the legacy file: the move itself and each of its cases.
"""
from __future__ import annotations

from types import SimpleNamespace

from padspan_engine import house3d_store as H
from padspan_engine.const import DATA_FABRIC, DOMAIN
from padspan_engine.storage import stored
from tests.engine.house3d_commands import _edit, _engine, _seed, _stored, database  # noqa: F401


async def test_a_file_write_that_failed_leaves_the_files_height_out_of_date(database, tmp_path, monkeypatch):
    """Taken off the list only once the file holds the new height: a Save
    that could not be written changes neither."""
    engine = _engine(database, tmp_path)
    await _seed(engine, {**H.empty(), "lights": {"light.island_pendant": {"z_m": 1.6, "kind": "pendant"}}})
    gone, writes = ["light.island_pendant"], []

    async def _update(**kw):
        writes.append(kw)
        for eid in kw["file_heights_set"]:
            gone.remove(eid)

    engine.data[DOMAIN][DATA_FABRIC] = SimpleNamespace(light_heights_gone=lambda: list(gone), async_spatial_update=_update)

    async def _fails(self, data):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(stored.Store, "async_save", _fails)
    out = await _edit(engine, lights={"light.island_pendant": {"z_m": 1.3}}, heights_set=["light.island_pendant"])
    assert out["error"] == "save_failed"
    assert gone == ["light.island_pendant"] and writes == []
    assert (await _stored(engine))["lights"]["light.island_pendant"]["z_m"] == 1.6
