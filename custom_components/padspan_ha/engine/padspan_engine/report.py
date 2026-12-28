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
    persist_counters(engine) marks that the counters changed, where the legacy code asked for a save of them

The engine keeps each count in `engine.counts`. The bridge takes the counts
when it builds a report. It keeps the list of the event names that a report
may carry, so it drops a name that is not on that list, as the legacy `bump`
did before it counted.

The last part of this module holds the report's words that an engine rule needs: a word list or a band that makes
an event's name, or that a stored record checks a value against. The legacy `telemetry.py` and `plan_ai.py` held
them, and each imports its names from here now, so both sides read one definition. The engine has no module with
the name `telemetry`: the test splitter takes a legacy test that names a module of the engine package as a test of
the engine, and the tests of the bridge's report name `telemetry`.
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


DATA_SAVE_DUE = "report_save_due"


def persist_counters(engine: Any, now: bool = False) -> None:
    """Marks that the report's counters changed, so the bridge saves them soon.

    The legacy `telemetry._persist_counters` saved the report's window in Home Assistant's storage, at once or
    within its delay. The store of the usage counters stays with the bridge. So the engine sets a mark in its data,
    and the bridge reads the mark when it takes the counts. `now` says that the legacy call asked for a save at
    once.
    """
    marks = engine.data.setdefault(DOMAIN, {})
    marks[DATA_SAVE_DUE] = "now" if now or marks.get(DATA_SAVE_DUE) == "now" else "soon"


# ── The report's words that an engine rule needs ─────────────────────────────

# The Open edges tool (2026-11-02, Mapping → Edit → Signal walls, ws_fabric.py
# ws_fabric_open_edges_apply), once per use: open_edge:tap (a stretch tapped
# open), :all (Open all edges on a room), :replaced (a signal wall gave way to
# an open edge, the one use that changes positioning) or :removed (Remove open
# edges). And how many Open edges from before had the railing they showed
# made their own word, after a Save: rail_stamped:glass or :none (ws_fabric.py
# ws_fabric_rf_barrier_rails_stamp). Never which room, wall or where.
OPEN_EDGE_ACTIONS: tuple[str, ...] = ("tap", "all", "replaced", "removed")

# The steps of the room drawing helper. The helper's record keeps the step where a person left it (ai_wizard.py),
# and the report names a step by the same word.
AI_WIZARD_STEPS: tuple[str, ...] = ("intro", "trial", "connect", "consent", "scale_read", "scale_check", "scale_guided",
                                    "floor_pick", "rooms_read", "rooms_check", "saved", "next_floor", "handoff")


# The bands of a correction of a plan from a room scan (scan_correct.py, _band). An event's name is the band's kind and
# one of its words, such as size_5_15.
SCAN_CORRECT_BANDS: dict[str, tuple[str, ...]] = {
    "rooms": ("1", "2", "3up"),                       # rooms the automatic fit learnt from
    "size": ("lt5", "5_15", "15_30", "gt30"),         # how far off the plan's overall size was, %
    "stretch": ("lt3", "3_10", "gt10"),               # how far off its proportions were, %
    "match": ("lt85", "85_95", "gt95"),               # how much of the traced room the scan shared, %
    "miss": ("lt10", "10_30", "gt30"),                # the worst tie point's miss, cm
}


def rooms_band(n: int) -> str:
    """ROOMS_BANDS for a count of rooms."""
    return "0" if n <= 0 else "1" if n == 1 else "2_3" if n <= 3 else "4_6" if n <= 6 else "7_12" if n <= 12 else "gt12"


def _scale_band(pct: float) -> str:
    return "lt1" if pct < 1 else "1_3" if pct < 3 else "3_10" if pct < 10 else "gt10"
