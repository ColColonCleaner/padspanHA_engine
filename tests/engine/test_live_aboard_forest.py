# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""West Coast Forest's trees in Live Aboard (views/live_aboard_forest.js).

Only when Live Aboard follows the Atlas (atlas_3d_look "atlas") with Showcase on and
this theme: no setting of its own, the file fetched only then, every other look as
before. tests/js/live_aboard_forest.mjs runs the plan on the fixture house, the
estate and, with PADSPAN_FOREST_DUMP=<model_get.json>, a real house (dumps stay out
of the repo).
"""

from __future__ import annotations
from padspan_engine.settings_store import DEFAULT_SETTINGS


# ── only with that look, fetched only then ───────────────────────────────────

def test_no_setting_of_its_own() -> None:
    assert not [k for k in DEFAULT_SETTINGS if "forest" in k or "trees" in k]
