# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each device's own strength, solved beside its place (tx_scale.py, radio model kind "scale", T0389).

The owner, 2026-12-16: "a loud beacon in the same location as a quiet beacon should get the exact same location if the
model has learned enough", and "The ones I have use differing power levels." ESPresense Companion solves a distance
scale beside the place (NelderMeadMultilateralizer.cs); kind "scale" does the same, chosen by the house's own test.
Run through the real live solver (presence_coordinator._smooth_room) on tests/test_honest_accuracy.py's house.
"""

from __future__ import annotations

import math
import random

from custom_components.padspan_ha import fabric_judge as fj
from custom_components.padspan_ha import tx_scale as ts
from tests.test_honest_accuracy import S2A, S2F, ROOMS, make_coord, rssi_at
from tests.test_radio_model import ROOMS as RM_ROOMS, _site, _walked

SPOT = (9.0, 2.5)


def _placed(kind: str, loud_db: float, seed: int = 4) -> tuple[float, float]:
    """Where the live solver puts a tag at SPOT that reads loud_db louder than the usual tag, after 30 polls."""
    coord = make_coord()
    coord._radio_kind = kind
    rng = random.Random(seed)
    key, addr = "tag", "AA:00:00:00:00:09"
    for t in range(30):
        r = {s: v + loud_db for s, v in rssi_at(*SPOT, rng, sd=1.0).items()}
        coord._smooth_room(key, addr, {addr: r}, S2A, 3, 2, S2F, ROOMS, 1000.0 + 10.0 * t)
    p = coord._spatial_position[key]
    return p["x_m"], p["y_m"]


def test_a_loud_and_a_quiet_tag_at_one_spot_are_placed_nearer_alike_under_kind_scale():
    """The scale corrects part of a strength difference, not all of it: Companion bounds it to 0.5 to 1.5 and pulls it
    toward 1, so a tag 6dB quiet (a scale of 1.74 at slope 2.5) stays partly off. Measured on this house: 12dB apart
    were 2.67m apart with one strength for all, 1.60m apart with the scale, and both nearer the spot."""
    off = {d: _placed("", d) for d in (-6.0, 6.0)}
    on = {d: _placed("scale", d) for d in (-6.0, 6.0)}
    apart_off = math.dist(off[-6.0], off[6.0])
    apart_on = math.dist(on[-6.0], on[6.0])
    err_on = max(math.dist(p, SPOT) for p in on.values())
    err_off = max(math.dist(p, SPOT) for p in off.values())
    assert apart_off > 2.0 and apart_on < 0.7 * apart_off, (off, on)
    assert err_on < 0.7 * err_off, (err_on, err_off)


def test_the_scale_is_carried_from_one_solve_to_the_next_and_kept_in_bounds():
    coord = make_coord()
    coord._radio_kind = "scale"
    rng = random.Random(2)
    for t in range(12):
        r = {s: v + 6.0 for s, v in rssi_at(*SPOT, rng, sd=1.0).items()}
        coord._smooth_room("tag", "AA:00:00:00:00:09", {"AA:00:00:00:00:09": r}, S2A, 3, 2, S2F, ROOMS, 1000.0 + 10.0 * t)
    k = coord._tx_k["tag"]
    # 6dB louder at slope 2.5 reads every distance shorter by 10^(6/25) = 1.74, a scale of 0.57: the penalty toward 1
    # holds it higher, and it stays inside the bounds.
    assert ts.SCALE_MIN <= k <= 0.8
    coord._evict_object("tag")
    assert "tag" not in coord._tx_k
    plain = make_coord()
    plain._smooth_room("tag", "AA:00:00:00:00:09", {"AA:00:00:00:00:09": rssi_at(*SPOT, rng)}, S2A, 3, 2, S2F, ROOMS, 1000.0)
    assert plain._tx_k == {}                                    # any other kind: no scale at all


def test_the_house_test_judges_scale_as_itself():
    res = fj.judge(_walked(), _site(), fj.rooms(RM_ROOMS))
    assert "scale" in res["own"] and "pins" not in res["own"]
    # The made-up house's beacons differ by 18dB (keys -50, bag -68): their own strength helps over one for all.
    assert res["own"]["scale"]["loss"] < res["own"]["default"]["loss"], res["own"]
