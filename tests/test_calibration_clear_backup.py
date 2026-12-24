# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Clearing calibration points takes the automatic safety backup first.

Clear All (Calibration) and a map's Clear (Settings) remove points a person
walked the house to collect. Each now takes the same automatic backup the
other clearing commands take, before anything is removed; if the backup can't
be made, nothing is removed and the reply says so. Nothing to clear: no backup.

The cases of the backup's request, of a backup that fails and of nothing to clear are in
tests/engine/test_ws_calibration.py. The case of the real backup stays here: it runs `ws_backup._auto_backup`,
which the bridge keeps and the engine package does not hold.
"""

from __future__ import annotations

import copy
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha import ws_backup
from custom_components.padspan_ha import ws_calibration as W
from custom_components.padspan_ha.calibration_store import CalibrationStore
from custom_components.padspan_ha.const import CALIBRATION_STORE_KEY, DATA_CALIBRATION, DOMAIN
from custom_components.padspan_ha.random_forest import RandomForestLocator

def _point(pid: str, map_id: str) -> dict:
    return {"id": pid, "map_id": map_id, "room": "Kitchen", "x_frac": 0.2, "y_frac": 0.3, "x_m": 1.0, "y_m": 2.0,
            "scanner_readings": [{"source": "s1", "name": "s1", "rssi_samples": [-60.0], "rssi_mean": -60.0}]}


def _house(points: list[dict], model: dict | None = None):
    cal = CalibrationStore.__new__(CalibrationStore)
    cal.hass = MagicMock()
    cal.store = AsyncMock()
    cal.data = {"points": list(points), "model": dict(model or {})}
    cal._rf = RandomForestLocator()
    cal._model = None
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_CALIBRATION: cal}}
    return hass, cal


_POINTS = [_point("a", "m1"), _point("b", "m1"), _point("c", "m2")]
_CLEARS = [("ws_calibration_clear", {"id": 1}, 3, []),
           ("ws_calibration_clear_map", {"id": 1, "map_id": "m1"}, 2, ["c"])]


@pytest.mark.parametrize("cmd,msg,deleted,left", _CLEARS)
async def test_the_real_backup_holds_the_points_that_were_cleared(monkeypatch, cmd, msg, deleted, left):
    # ws_backup._auto_backup itself, over a backup list kept in memory.
    disk = {"backups": []}

    async def _load(_hass):
        return copy.deepcopy(disk)

    async def _save(_hass, data):
        disk.clear()
        disk.update(copy.deepcopy(data))

    monkeypatch.setattr(ws_backup, "_load_backups", _load)
    monkeypatch.setattr(ws_backup, "_save_backups", _save)
    hass, cal = _house(copy.deepcopy(_POINTS))
    conn = MagicMock()
    await getattr(W, cmd)(hass, conn, msg)
    conn.send_error.assert_not_called()
    assert [p["id"] for p in cal.data["points"]] == left
    assert len(disk["backups"]) == 1 and disk["backups"][0]["auto"] is True
    kept = disk["backups"][0]["stores"][CALIBRATION_STORE_KEY]["points"]
    assert [p["id"] for p in kept] == ["a", "b", "c"]
