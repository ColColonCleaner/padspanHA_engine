# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The radio model's remake costs less and gives the same answer (Projects T0389 A187).

On the owner's house the remake took 371.6s, almost all of it kind "pins": fabric_judge tunes the pins once per set of
pins a test spot leaves out (32 tunings), each tuning solves the pins about 31,000 times, and each solve tested every
line against the walls through two nested calls per wall segment. Three changes, each giving the same numbers:
solve_geometry.walls_attenuation tests the walls inline; pin_tune.tune solves again only the pins whose fix uses the
receiver that moved (SpatialSite.uses); and the judge's tunings share one memo of the pins' errors.

The site here has two floors and walls on both, so each pin's fix uses its own floor's receivers only, and the walls
change the fixes.
"""

from __future__ import annotations
import random
from padspan_engine.solve_geometry import _barrier_attenuation, walls_attenuation, walls_on
WALLS = [{"floor_id": "main", "points": [(6.0, 0.0), (6.0, 3.5)], "attenuation_dbm": 5.0},
         {"map_id": "main", "points": [(0.0, 4.5), (3.0, 4.5), (3.0, 6.0)], "attenuation_dbm": 3.0},
         {"floor_id": "up", "points": [(4.0, 0.0), (4.0, 9.0)], "attenuation_dbm": 4.0}]


def test_the_inline_wall_test_gives_the_same_number_on_every_line():
    rng = random.Random(5)
    lines = [(rng.uniform(-1, 13), rng.uniform(-1, 10), rng.uniform(-1, 13), rng.uniform(-1, 10)) for _ in range(3000)]
    # Lines that touch a wall's end, run along a wall, or stop on one: the crossing test's edge cases.
    lines += [(6.0, -1.0, 6.0, 5.0), (5.0, 3.5, 7.0, 3.5), (6.0, 2.0, 8.0, 2.0), (2.0, 4.5, 4.0, 4.5),
              (3.0, 6.0, 3.0, 9.0), (0.0, 0.0, 6.0, 3.5), (5.0, 1.0, 6.0, 1.0), (1.0, 4.0, 1.0, 5.0)]
    crossed = 0
    for fl in ("main", "up", "attic"):
        walls = walls_on(WALLS, fl)
        for ax, ay, bx, by in lines:
            want = _barrier_attenuation(ax, ay, fl, bx, by, fl, WALLS)
            assert walls_attenuation(ax, ay, bx, by, walls) == want, (fl, ax, ay, bx, by)
            crossed += want > 0
    assert crossed > 500          # the walls are crossed often, so the comparison means something
    assert walls_on(WALLS, "attic") == []
