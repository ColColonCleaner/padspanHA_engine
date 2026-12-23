# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Beacon Tune's hard relocation deletes only that beacon's Beacon Tune points.

It used to delete every calibration point whose device or label matched the
beacon, so the points collected by carrying the same device (Pin & Listen,
Roam, Walk a room) went with them. Beacon Tune now marks its points
(source "beacon_tune", kept by the store) and the purge picks only those, plus
the beacon's automatic "[auto]" points taken at its old pin.
"""

from __future__ import annotations

from padspan_engine.calibration_store import BEACON_TUNE_SOURCE, CalibrationStore


def test_the_store_keeps_the_beacon_tune_mark_and_nothing_else() -> None:
    store = CalibrationStore.__new__(CalibrationStore)
    store.data = {"points": [], "excluded_sources": []}
    store._model = None
    reads = [{"source": "s1", "rssi_samples": [-60, -61, -62]}]
    base = {"x_m": 1.0, "y_m": 2.0, "scanner_readings": reads, "floor_id": "f"}
    tuned = store._clean_point({**base, "source": BEACON_TUNE_SOURCE})
    other = store._clean_point({**base, "source": "room_walk"})
    plain = store._clean_point(base)
    assert tuned["source"] == "beacon_tune"
    assert "source" not in other and "source" not in plain
