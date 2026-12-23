"""Light placements are fabric, in metres — not points on a photo.

A light's position used to live inside a map: {map_id, x, y} in that photo's
fraction space. Re-placing the photo moved the light, and a floor with no
floor plan could not have placed lights at all.
"""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_a_lights_appearance_is_normalised_on_the_way_in() -> None:
    """Colour, shape, rotation and footprint validation moved here from the
    per-photo list: a bad colour falls back, an unknown shape is a circle, a
    legacy 'square' is a rect, rotation folds, size clamps, default 15 cm."""
    from padspan_engine.model_store import light_appearance
    a = light_appearance(color="not-a-colour", shape="bar", rotation=405, width_cm=5000, height_cm=None)
    assert a == {"color": "#fbbf24", "shape": "bar", "rotation": 45.0, "width_cm": 1000.0,
                 "height_cm": 15.0, "margin_cm": 15.0}
    b = light_appearance(color="#12ab34", shape="pendant", rotation=0, width_cm=0, height_cm=0.2)
    assert b["color"] == "#12ab34" and b["shape"] == "pendant"
    assert b["width_cm"] == 1.0 and b["height_cm"] == 1.0   # explicit zero clamps, not defaults
    assert light_appearance(shape="warp-core")["shape"] == "hex"
    # margin_cm reads the opposite way round from width/height: zero is a
    # real answer (the perimeter shape's trace sits right on the wall), so
    # it must NOT bounce up to the minimum the way size does.
    assert light_appearance(margin_cm=None)["margin_cm"] == 15.0
    assert light_appearance(margin_cm=0)["margin_cm"] == 0.0
    assert light_appearance(margin_cm=9999)["margin_cm"] == 500.0
    assert light_appearance(margin_cm=-5)["margin_cm"] == 0.0
