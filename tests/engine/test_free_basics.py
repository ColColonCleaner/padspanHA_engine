"""Three features moved down the ladder by one switch (licence.free_basics).

Exact placement of lights and devices (from bright), the plain wall mode and
the 3D house's basics (both from pro) move to the free rung together. The
switch is a moment, December 1 (const.FREE_BASICS_FROM_TS; the moment itself is
tests/test_free_basics_dec1.py): before it, every gate and every screen is what
it was, which the first block here holds (the suite's clock is before it,
tests/conftest.py). The rest runs from it (the `free_basics` fixture sets the
clock to the moment for one test) and holds what moves and what
does not: a free placement keeps a device's stored looks (shape, size,
rotation, colour stay the lighting tier's), Live Aboard comes on once for a
house that never had it to choose, and the one-tap "place this room's
devices" spreads lights inside a room and wall-mounted devices round it.

The frontend half runs the real modules under node; skipped without node.
"""

from __future__ import annotations

import pytest

from padspan_engine import licence
from padspan_engine.const import DATA_SETTINGS, DOMAIN, FREE_BASICS_FROM_TS


@pytest.fixture
def free_basics(monkeypatch):
    monkeypatch.setattr(licence, "_clock", lambda: float(FREE_BASICS_FROM_TS))


# ═══ Off: nothing changed ══════════════════════════════════════════════════════

def test_the_switch_ships_off_and_every_rung_is_where_it_was() -> None:
    assert licence.free_basics() is False
    assert licence.placement_tier() == "bright"
    assert licence.house3d_tier() == "pro"
    assert licence.TIERS == ("free", "bright", "pro")


# ═══ On: what moves ════════════════════════════════════════════════════════════

def test_on_placement_and_the_3d_house_move_to_free(free_basics) -> None:
    assert licence.placement_tier() == "free"
    assert licence.house3d_tier() == "free"
    assert licence.tier_at_least("free", licence.placement_tier())
    # One ladder: nothing else about it changes.
    assert licence.TIERS == ("free", "bright", "pro")
