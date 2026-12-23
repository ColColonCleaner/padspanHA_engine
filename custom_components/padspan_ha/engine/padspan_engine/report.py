# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's side of the opt-in usage report: whether it is on, and a count (CONVERSION_PLAN.md, section 4).

The legacy module `telemetry.py` builds the report and sends it, so it stays
with the bridge. The engine-bound code calls two of its functions at many
places: `enabled(hass)` and `bump(hass, event, n)`. This module gives both
with the same call form, so a moved line changes only the module's name in
its import.

    enabled(engine)          the setting `telemetry_enabled`, as the legacy function reads it
    bump(engine, event, n)   counts an occurrence while the report is on

The engine keeps each count in `engine.counts`. The bridge takes the counts
when it builds a report. It keeps the list of the event names that a report
may carry, so it drops a name that is not on that list, as the legacy `bump`
did before it counted.
"""
from __future__ import annotations

from typing import Any

from .const import DATA_SETTINGS, DOMAIN


def enabled(engine: Any) -> bool:
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    return bool((st.data if st else {}).get("telemetry_enabled", False))


def bump(engine: Any, event: str, n: int = 1) -> bool:
    """Count one occurrence. Silently ignored when off.

    Cheap enough to call from any write path: a dict increment when on, one
    lookup when off. Returns whether it counted.
    """
    if not enabled(engine):
        return False
    engine.bump(event, n)
    return True
