# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Showcase's West Coast Forest: a theme like any other, with trees behind the flat map.

The theme is one more row in SHOWCASE_THEMES (iso_lights.js), _SHOWCASE_THEMES
(ws_settings.py) and SHOWCASE_LOOKS (live_aboard_showcase.js); there is no setting
of its own. While it is the theme showing, views/atlas_forest.js, fetched only
then, paints one picture for one plain box first in the stage: behind the drawing,
cut out where the rain's mask is, painted again only when the layout changes. Every other theme
draws as before. tests/js/atlas_forest.mjs runs it under the DOM shim.

PADSPAN_FOREST_DUMP=<model_get.json> runs the keep-clear check on a real house too
(house dumps stay out of the repo).
"""

from __future__ import annotations

import pytest
from padspan_engine import ws_settings as WS
_KEY = "west_coast_forest"


@pytest.mark.parametrize("raw,want", [(_KEY, _KEY), (" West_Coast_Forest ", _KEY), ("west_coast", "classic"), ("forest", "classic")])
def test_the_theme_name_is_kept_and_nothing_near_it(raw, want) -> None:
    assert WS._normalize_showcase_theme(raw) == want
