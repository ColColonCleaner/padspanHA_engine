# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The floor by more than the loudest receivers (floor_choice.py, positioning_floor_choice): only where a house's own
test finds it clearly better, on spots it had not seen."""

from __future__ import annotations


def test_the_report_has_its_closed_words():
    from custom_components.padspan_ha import telemetry as T
    from custom_components.padspan_ha.settings_store import DEFAULT_SETTINGS
    assert DEFAULT_SETTINGS["positioning_floor_choice"] is False and T._FEATURE_ON_ONLY["positioning_floor_choice"] == "floor_choice"
    assert all(T.event_allowed(f"floor_choice:{w}") for w in ("better", "kept", "too_few")) and not T.event_allowed("floor_choice:upper")
