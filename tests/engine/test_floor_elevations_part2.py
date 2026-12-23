"""Unit tests for ModelStore floor elevations (issue #54 groundwork)."""

from __future__ import annotations

import pytest


# ---------------------------------------------------------------------------
# Slant→horizontal projection (presence coordinator)
# ---------------------------------------------------------------------------


def test_slant_projection() -> None:
    from padspan_engine.presence_coordinator import _slant_to_horizontal

    assert _slant_to_horizontal(5.0, 0.0) == pytest.approx(5.0)      # 2D legacy
    assert _slant_to_horizontal(5.0, 1.4) == pytest.approx(4.8, abs=0.01)
    # Ceiling scanner directly overhead: slant 2.4, dz 2.4 → horizontally ~0
    assert _slant_to_horizontal(2.4, 2.4) == pytest.approx(0.3)
    # Noise: slant reading SHORTER than the vertical offset → floor, not NaN
    assert _slant_to_horizontal(1.0, 2.4) == pytest.approx(0.3)
    # Sign of dz is irrelevant (scanner below the device plane)
    assert _slant_to_horizontal(5.0, -1.4) == pytest.approx(4.8, abs=0.01)
