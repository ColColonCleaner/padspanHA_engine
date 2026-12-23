# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The pinned beacons teach the radio model (pure: no Home Assistant object, no I/O, no clock).

A pinned beacon's place is declared: an owner's pin, or a receiver's own beacon at its receiver (receiver_beacons.py).
The live solver places it all the same, so the distance between the two, the dotted line on the maps, is the model's
error, measured at every pin all the time. Kind "pins" of the radio model (fabric_judge.KINDS) is the settings' numbers
with one offset and one slope per receiver, chosen so that the pins' mean error is smallest. It is judged by the one test of
the fabric like every other kind, and made again as the pins' readings change, with adaptive learning on only
(fabric_refresh.py). Projects T0389.

A pin's visit (radio_model.visits, "auto") is the median of its newest automatic points, so the offsets follow the
radio as it is now, while the pins themselves stay where they are.

Measured on the owner's house (2026-12-16, 26 pins, 93 test spots, each pin left out of its own tuning): offsets on a
2dB grid, then one pass of slopes, took the test's loss from 0.296 to 0.268 and the rooms right from 56 to 61; offsets
alone gave 0.283, inside the test's margin, and a 1dB grid gave 0.296 (it fitted the pins' noise).
"""

from __future__ import annotations

import math
from typing import Any

GRID_DB = tuple(float(v) for v in range(-12, 13, 2))   # the offsets tried per receiver
ROUNDS = 3                                              # passes over the receivers; fewer when one moves nothing
SLOPES = (1.8, 2.0, 2.2, 2.5, 2.8, 3.1, 3.5)            # the slopes tried per receiver, after the offsets
ERR_CAP_M = 10.0                                        # one pin the solver cannot place counts this much, no more
MIN_PINS = 3                                            # fewer pins than this teach nothing


def pin_visits(visits: list[dict]) -> list[dict]:
    """The visits of pinned beacons: their automatic points, never the robot's."""
    return [v for v in visits if v.get("auto") and not v.get("robot")]


def fits(site: Any, tuned: dict[str, tuple[float, float]]) -> dict[str, tuple[float, float]]:
    """{receiver: (dBm at 1 m, n)} for every placed receiver: the settings' numbers, with its tuned offset and slope."""
    out = {}
    for rx in site.positions:
        off, n = tuned.get(rx, (0.0, site.n_exp))
        out[rx] = (round(site.ref + off, 1), n)
    return out


def _error(site: Any, v: dict, f: dict[str, tuple[float, float]]) -> float:
    # Kind "pins" reads every sender at the house's strength: no scale (tx_scale.py) in its tuning.
    got = site.place(v["rx"], v["floor_id"], f)[0]
    return ERR_CAP_M if got is None else min(ERR_CAP_M, math.hypot(got[0] - v["x_m"], got[1] - v["y_m"]))


def errors(site: Any, pins: list[dict], tuned: dict[str, tuple[float, float]]) -> list[float]:
    """Each pin's distance from its solved place, in metres, ERR_CAP_M at most and where it cannot be placed."""
    f = fits(site, tuned)
    return [_error(site, v, f) for v in pins]


def tune(site: Any, pins: list[dict], memo: dict | None = None) -> dict[str, tuple[float, float]]:
    """{receiver: (offset in dB, slope)} that makes the pins' mean error smallest: coordinate descent over GRID_DB,
    then one pass over SLOPES. Only receivers that hear a pin move; none moves with fewer than MIN_PINS pins. A receiver
    left at (0, the settings' slope) is left out.

    memo: a dict that several tunings on one site share, such as fabric_judge's tunings with a few pins left out each.
    It keeps each pin's error by the pin dict's id and the (offset, slope) of each receiver its fix uses, so it must
    live no longer than the pin dicts it saw. The tunings start alike, so about two thirds of their solves repeat."""
    if len(pins) < MIN_PINS:
        return {}
    heard = sorted({s for v in pins for s in v["rx"] if s in site.positions})
    start = (0.0, site.n_exp)
    now = {rx: start for rx in heard}
    # A pin's fix reads the fits of the receivers it uses only (SpatialSite.uses), so a try that moves one receiver
    # solves again only the pins that use it, and every other pin keeps its error: the same errors in the same order,
    # so the same tuning in less time. The remake runs 32 tunings on the owner's house (Projects T0389).
    uses = [tuple(sorted(site.uses(v["rx"], v["floor_id"]))) for v in pins]
    users: dict[str, list[int]] = {rx: [] for rx in heard}
    for j, u in enumerate(uses):
        for rx in u:
            users[rx].append(j)

    def error(j: int, f: dict[str, tuple[float, float]]) -> float:
        if memo is None:
            return _error(site, pins[j], f)
        key = (id(pins[j]), tuple(now.get(rx, start) for rx in uses[j]))
        got = memo.get(key)
        if got is None:
            got = memo[key] = _error(site, pins[j], f)
        return got

    f0 = fits(site, now)
    err = [error(j, f0) for j in range(len(pins))]

    def best_of(rx: str, tries: list[tuple[float, float]], best: float) -> tuple[float, bool]:
        nonlocal err
        keep, keep_err, moved = now[rx], err, False
        for t in tries:
            if t == keep:
                continue
            now[rx] = t
            f = fits(site, now)
            e = list(err)       # the pins that do not use rx: their error does not depend on it
            for j in users[rx]:
                e[j] = error(j, f)
            val = sum(e) / len(e)
            if val < best - 1e-6:
                best, keep, keep_err, moved = val, t, e, True
        now[rx] = keep
        err = keep_err
        return best, moved

    best = sum(err) / len(err)
    for _ in range(ROUNDS):
        moved = False
        for rx in heard:
            best, m = best_of(rx, [(g, now[rx][1]) for g in GRID_DB], best)
            moved = moved or m
        if not moved:
            break
    for rx in heard:
        best, _m = best_of(rx, [(now[rx][0], s) for s in SLOPES], best)
    return {rx: t for rx, t in now.items() if t != start}
