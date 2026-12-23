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

import math
import random

from custom_components.padspan_ha import fabric_judge as fj
from custom_components.padspan_ha import pin_tune as pt
from custom_components.padspan_ha.heldout import SpatialSite
from custom_components.padspan_ha.solve_geometry import _barrier_attenuation, walls_attenuation, walls_on
from tests.test_radio_model import OFF, RX

UP = {"g": (1.0, 1.0), "h": (11.0, 1.0), "i": (6.0, 8.0), "j": (3.0, 7.5)}
WALLS = [{"floor_id": "main", "points": [(6.0, 0.0), (6.0, 3.5)], "attenuation_dbm": 5.0},
         {"map_id": "main", "points": [(0.0, 4.5), (3.0, 4.5), (3.0, 6.0)], "attenuation_dbm": 3.0},
         {"floor_id": "up", "points": [(4.0, 0.0), (4.0, 9.0)], "attenuation_dbm": 4.0}]
SPOTS = [("main", 2.0, 2.0), ("main", 9.0, 2.0), ("main", 2.0, 7.0), ("main", 9.5, 7.0), ("main", 6.0, 6.5),
         ("main", 4.0, 4.0), ("main", 10.5, 4.5), ("up", 2.0, 2.0), ("up", 9.0, 7.0), ("up", 5.0, 4.0),
         ("up", 10.0, 2.0), ("up", 2.5, 6.0)]


def _site() -> SpatialSite:
    pos = {s: (*xy, "main") for s, xy in RX.items()}
    pos.update({s: (*xy, "up") for s, xy in UP.items()})
    return SpatialSite(positions=pos, fit_sources=set(pos), ref=-59.0, n_exp=2.5, stack_idx={"main": 0, "up": 1},
                       abs_z={s: 2.0 if s in RX else 4.8 for s in pos}, floor_bases={"main": 0.0, "up": 2.8},
                       dev_h=1.0, max_range_m=40.0, barriers=WALLS)


def _pins(seed: int = 11) -> list[dict]:
    """A pin at each spot, heard by every receiver, 10dB lower through the floor, with each receiver's own offset."""
    rng = random.Random(seed)
    out = []
    for k, (fl, x, y) in enumerate(SPOTS):
        rx = {}
        for s, (px, py) in {**RX, **UP}.items():
            through = 0.0 if (s in UP) == (fl == "up") else 10.0
            d = math.sqrt((x - px) ** 2 + (y - py) ** 2 + 1.0)
            rx[s] = round(-59.0 + OFF.get(s, 2.0) - 25.0 * math.log10(d) - through + rng.gauss(0, 1.5), 1)
        out.append({"rx": rx, "floor_id": fl, "x_m": x, "y_m": y, "sender": f"tag{k}", "auto": True, "robot": False})
    return out


def _tune_on_the_whole_loss(site, pins):
    """pin_tune.tune as it was before T0389 A187: every try solves every pin."""
    if len(pins) < pt.MIN_PINS:
        return {}
    heard = sorted({s for v in pins for s in v["rx"] if s in site.positions})
    now = {rx: (0.0, site.n_exp) for rx in heard}

    def loss():
        e = pt.errors(site, pins, now)
        return sum(e) / len(e)

    def best_of(rx, tries, best):
        keep, moved = now[rx], False
        for t in tries:
            if t == keep:
                continue
            now[rx] = t
            val = loss()
            if val < best - 1e-6:
                best, keep, moved = val, t, True
        now[rx] = keep
        return best, moved

    best = loss()
    for _ in range(pt.ROUNDS):
        moved = False
        for rx in heard:
            best, m = best_of(rx, [(g, now[rx][1]) for g in pt.GRID_DB], best)
            moved = moved or m
        if not moved:
            break
    for rx in heard:
        best, _m = best_of(rx, [(now[rx][0], s) for s in pt.SLOPES], best)
    return {rx: t for rx, t in now.items() if t != (0.0, site.n_exp)}


def test_a_fix_changes_only_with_the_receivers_it_uses():
    site = _site()
    for v in _pins():
        uses = site.uses(v["rx"], v["floor_id"])
        assert uses == (set(RX) if v["floor_id"] == "main" else set(UP))
        base = site.place(v["rx"], v["floor_id"], {})[0]
        for rx in site.positions:
            moved = site.place(v["rx"], v["floor_id"], {rx: (-50.0, 2.0)})[0]
            assert (moved != base) == (rx in uses), (v["floor_id"], rx)


def test_the_tuning_is_the_same_as_on_the_whole_loss():
    site, pins = _site(), _pins()
    want = _tune_on_the_whole_loss(site, pins)
    assert want                     # some receivers move, so the comparison means something
    assert pt.tune(site, pins) == want


def test_tunings_that_share_a_memo_are_the_same_and_solve_less(monkeypatch):
    site, pins = _site(), _pins()
    sets = [pins] + [[p for i, p in enumerate(pins) if i != drop] for drop in (0, 4, 9)]
    want = [_tune_on_the_whole_loss(site, s) for s in sets]
    calls = [0]
    real = pt._error

    def counted(*a):
        calls[0] += 1
        return real(*a)

    monkeypatch.setattr(pt, "_error", counted)
    alone = []
    for s in sets:
        alone.append(pt.tune(site, s))
    solves_alone, calls[0] = calls[0], 0
    memo: dict = {}
    shared = [pt.tune(site, s, memo) for s in sets]
    assert alone == want and shared == want
    assert calls[0] < 0.75 * solves_alone, (calls[0], solves_alone)


def test_the_judge_tunes_kind_pins_with_one_memo(monkeypatch):
    """fabric_judge passes every tuning of one judge the same memo, and no other judge's."""
    memos = []
    real = pt.tune

    def seen(site, pins, memo=None):
        memos.append(memo)
        return real(site, pins, memo)

    monkeypatch.setattr(pt, "tune", seen)
    site = _site()
    points = []
    for k, v in enumerate(_pins()):
        for c in range(3):
            points.append({"id": f"p{k}-{c}", "device_id": f"tag{k}", "label": f"[auto] tag{k}",
                           "floor_id": v["floor_id"], "x_m": v["x_m"],
                           "y_m": v["y_m"], "room": "", "scanner_readings": [{"source": s, "mean_rssi": r}
                                                                             for s, r in v["rx"].items()]})
    for _ in range(2):
        fj.judge(points, site, lambda x, y, fl: "", kinds=("pins",))
    assert len(memos) >= 4 and all(isinstance(m, dict) for m in memos)
    first = memos[0]
    n_first = sum(1 for m in memos if m is first)
    assert 2 <= n_first < len(memos) and all(m is first for m in memos[:n_first])
    assert all(m is not first for m in memos[n_first:])
