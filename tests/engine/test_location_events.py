# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The opt-in report says what the location work does in real houses (telemetry.LOCATION_EVENTS, 2026-12-15).

The owner: "Remember to think about what needs to be added to review all these changes in opt in". Each word is counted
somewhere by its own literal, is named on the report's page, and lets nothing of a house through.

The case of the legacy file tests/test_location_events.py that uses the floor simulator, on its engine form
tests/engine/floor_sim.py. The engine's solver hands each count to padspan_engine.report.bump, where the legacy solver
called telemetry.bump."""

from __future__ import annotations

from types import SimpleNamespace

from padspan_engine import report as T
from tests.engine import floor_sim as fs


def test_moves_learned_and_flickers_are_handed_over_after_each_poll(monkeypatch):
    got = []
    monkeypatch.setattr(T, "bump", lambda _h, name, n=1: got.append((name, n)))
    coord = fs.coordinator(fs.EVEN, {})
    learned = []
    coord.engine.data["padspan_ha"]["adaptive"] = SimpleNamespace(
        record_bounce=lambda a, b: learned.append("flicker"), record_transition=lambda a, b: learned.append("moved"),
        async_save_periodic=lambda: None)
    from padspan_engine.const import DATA_ADAPTIVE
    coord.engine.data["padspan_ha"][DATA_ADAPTIVE] = coord.engine.data["padspan_ha"]["adaptive"]
    monkeypatch.setattr(coord, "_room_corroborated", lambda room: None)

    def at(t, room, since):
        coord._room_dwell_start["k"] = since
        coord._adaptive_move("k", room, t)
    at(1000.0, "Den", 100.0)            # settled in the Den
    at(1010.0, "Loft", 1010.0)          # the Loft for a moment
    at(1020.0, "Den", 100.0)            # and back: a flicker
    at(1600.0, "Den", 100.0)
    at(1610.0, "Loft", 1610.0)
    at(1800.0, "Loft", 1610.0)          # gone to the Loft for good
    assert learned == ["flicker", "moved"]
    coord._count_stay_put()
    assert got == [("adaptive:moved", 1), ("adaptive:flicker", 1)]
    coord._count_stay_put()
    assert len(got) == 2, "each is handed over once"
