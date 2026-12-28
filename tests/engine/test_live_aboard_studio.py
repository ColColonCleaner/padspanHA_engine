# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The Studio look: atlas_3d_look "studio".

A third look beside "atlas" (the default) and "own": Live Aboard's own
colours under a sky from the sun, a stage under the house and soft light
(views/live_aboard_studio.js). Off unless picked; with "atlas" or "own" the
view draws exactly as before (every Studio call in live_aboard.js waits on
the Studio object, made only while Studio is picked).
tests/js/live_aboard_studio.mjs draws it under the DOM shim.
"""

from __future__ import annotations

import pytest
from padspan_engine import ws_settings as WS
from padspan_engine.settings_store import DEFAULT_SETTINGS


# ── the setting ──────────────────────────────────────────────────────────────

def test_the_default_look_is_still_the_atlas_s() -> None:
    assert DEFAULT_SETTINGS["atlas_3d_look"] == "atlas"
    assert WS._ATLAS_3D_LOOK == ("atlas", "own", "studio")


@pytest.mark.parametrize("raw,want", [("studio", "studio"), ("STUDIO ", "studio"), ("studios", "atlas"), ("", "atlas")])
def test_studio_is_kept_and_nothing_else_new(raw, want) -> None:
    assert WS._atlas_3d_look(raw) == want
