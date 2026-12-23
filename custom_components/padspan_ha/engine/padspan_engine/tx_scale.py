# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Each device's own transmit strength, solved beside its place (pure: no Home Assistant object, no I/O, no clock).

Tags send at different strengths, so one strength for every sender puts a loud tag nearer every receiver than a quiet
one at the same spot. ESPresense Companion's locators solve a fourth unknown beside the place: a scale k on every
distance, between 0.5 and 1.5, with the error  sum((k * geometric distance - measured distance)^2) / receivers  plus
25 * (1 - k)^2, which keeps k near 1 where the readings do not say otherwise (ESPresense-companion
src/Locators/NelderMeadMultilateralizer.cs, branch main at 056d625c). A scale on every distance is an offset of
-10 * n * log10(k) dB on the sender's strength. Here k is tried on a grid, each k placing the device with the strength
it implies (Projects T0389).
"""

from __future__ import annotations

import math
from typing import Callable

SCALE_MIN, SCALE_MAX, SCALE_STEP = 0.5, 1.5, 0.05
PENALTY = 25.0                                   # Companion's weight on (1 - k)^2
SCALES = tuple(round(SCALE_MIN + SCALE_STEP * i, 2) for i in range(int(round((SCALE_MAX - SCALE_MIN) / SCALE_STEP)) + 1))


def offset_db(k: float, n: float) -> float:
    """The strength offset (dB) that scale k means for a receiver of slope n."""
    return -10.0 * n * math.log10(k)


def error(k: float, pairs: list[tuple[float, float]]) -> float:
    """Companion's error for scale k: pairs are (geometric distance, measured distance) in metres, one per receiver."""
    return sum((k * g - m) ** 2 for g, m in pairs) / len(pairs) + PENALTY * (1.0 - k) ** 2


def best(solve: Callable[[float], tuple[tuple[float, float] | None, list[tuple[float, float]]]],
         scales: tuple[float, ...] = SCALES) -> tuple[tuple[float, float] | None, float]:
    """The place and scale with the least error. solve(k) -> (place or None, its pairs); a place with fewer than three
    pairs is not scored. Where none is scored: the place at k = 1."""
    found = None
    for k in scales:
        xy, pairs = solve(k)
        if xy is None or len(pairs) < 3:
            continue
        e = error(k, pairs)
        if found is None or e < found[0]:
            found = (e, xy, k)
    if found is None:
        return solve(1.0)[0], 1.0
    return found[1], found[2]


def near(k: float) -> tuple[float, ...]:
    """The scales a live solve tries next to its last one: one step either side, inside the bounds."""
    return tuple(sorted({max(SCALE_MIN, round(k - SCALE_STEP, 2)), round(k, 2), min(SCALE_MAX, round(k + SCALE_STEP, 2))}))
