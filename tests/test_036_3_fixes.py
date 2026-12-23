# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Cover the three fixes going into 0.36.3.

Each was obvious enough to make without argument, which is exactly the kind of
change that ships untested. The crash that froze a live install this week was
one line in a diagnostic string.
"""

from __future__ import annotations

import math
from pathlib import Path

from custom_components.padspan_ha.presence_coordinator import (
    _POSITION_MAX_SIGMA_M,
    _position_sigma_m,
)

_SRC = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"


def _dists(scanners, x, y, w=1.0):
    """Exact ranges to (x, y) — a perfectly consistent set of measurements."""
    return [(sx, sy, math.hypot(x - sx, y - sy), w) for sx, sy in scanners]


class TestTheGateIsObservable:
    """A gate that fires invisibly is a gate nobody can diagnose.

    `wls_undetermined` was written to _spatial_debug and then overwritten by
    the unconditional `computed:` assignment a few statements later, so it
    could fire on every poll of every device and never appear anywhere.
    """

    def test_the_note_is_folded_into_the_published_line(self):
        src = (_SRC / "presence_coordinator.py").read_text(encoding="utf-8")
        assert "_sigma_note" in src
        # It must be appended to the line the poll actually publishes...
        assert '+ (_sigma_note if len(_all_scanners) >= 3 else "")' in src
        # ...and must no longer be written to a key that gets reassigned.
        assert 'self._spatial_debug[key] = (\n                                        f"wls_undetermined' not in src


