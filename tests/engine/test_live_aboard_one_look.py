# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""One look: Live Aboard looks like the Atlas.

atlas_3d_look: "atlas" (the default) — Live Aboard wears whatever the Atlas
shows (its Showcase theme, or the plain Atlas): the same page, rooms drawn in
the Atlas's language, the floors' numbers and colours, the Atlas's words for
each reading; "own" — Live Aboard's own look, exactly as before. The older
atlas_3d_showcase switch stays valid (old backups, Bright) but nothing reads
it any more. tests/js/live_aboard_one_look.mjs draws it under the DOM shim.
"""

from __future__ import annotations

import pytest

from padspan_engine import ws_settings as WS


@pytest.mark.parametrize("raw,want", [("atlas", "atlas"), ("own", "own"), ("OWN ", "own"), ("", "atlas"), (None, "atlas"),
                                      ("dark", "atlas"), (1, "atlas"), ("studio", "studio"), (" Studio", "studio")])
def test_anything_but_own_or_studio_is_the_atlas_s_look(raw, want) -> None:
    assert WS._atlas_3d_look(raw) == want
