"""The radio model (radio_model.py), the one test (fabric_judge.py) and the one place that makes the model again
(fabric_refresh.py): the owner, 2026-12-11: "Make sure we are not patching everywhere, and that we have a cohesive
strategy around enhancing the location fabric", "You keep not using beacons that are portable properly", "in general
all beacons are portable, except the tv of course".

A made-up house of four rooms and six receivers; beacons of different strengths carried through it. One line per
receiver through all of them cannot say how far a reading is; the stays, each once and with its sender's own strength,
can. The same test judges every change, and the model is made again by itself when the points, a receiver or a wall
changed, and only then.
"""

from __future__ import annotations
import math
import random
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from padspan_engine import radio_model as rm
from padspan_engine.calibration_store import CalibrationStore
from padspan_engine.const import DATA_CALIBRATION, DATA_MODEL, DOMAIN
from padspan_engine.heldout import SpatialSite, evaluate

RX = {"a": (0.5, 0.5), "b": (11.5, 0.5), "c": (0.5, 8.5), "d": (11.5, 8.5), "e": (6.0, 4.5), "f": (6.0, 0.5)}
OFF = {"a": 0.0, "b": -6.0, "c": 4.0, "d": 0.0, "e": -3.0, "f": 2.0}
STRENGTH = {"keys": -50.0, "bag": -68.0, "phone": -59.0, "robot": -56.0}
ROOMS = {n: {"type": "poly", "floor_id": "main", "points_m": [[x, y], [x + 6, y], [x + 6, y + 4.5], [x, y + 4.5]]}
         for n, (x, y) in {"Kitchen": (0, 0), "Hall": (6, 0), "Office": (0, 4.5), "Bedroom": (6, 4.5)}.items()}


def _site(**moved):
    pos = {s: (*xy, "main") for s, xy in RX.items()}
    pos.update({s: (*xy, "main") for s, xy in moved.items()})
    return SpatialSite(positions=pos, fit_sources=set(pos), ref=-59.0, n_exp=2.5, stack_idx={"main": 0},
                       abs_z={s: 2.0 for s in pos}, floor_bases={"main": 0.0}, dev_h=1.0, max_range_m=40.0)


def _pt(i, who, x, y, rng, label=None, n=2.2, **kw):
    reads = []
    for s, (rx, ry) in RX.items():
        d = math.sqrt((x - rx) ** 2 + (y - ry) ** 2 + 1.0)
        v = STRENGTH.get(who, -59.0) + OFF[s] - 10 * n * math.log10(d) + rng.gauss(0, 1.2)
        if v > -93:
            reads.append({"source": s, "name": s, "mean_rssi": round(v, 1), "rssi_samples": [v] * 3, "sample_count": 3})
    return {"id": f"{who}{i}", "device_id": who, "label": label or who, "x_m": x, "y_m": y, "floor_id": "main", "room": "",
            "weight": 1.0, "collected_at": f"2026-11-{1 + i % 28:02d}T00:00:00+00:00", "scanner_readings": reads, **kw}


def _walked(seed=3, n=14):
    """Three portable beacons of their own strengths, each carried to spots of its own part of the house."""
    rng = random.Random(seed)
    part = {"keys": (0.6, 5.5), "bag": (6.5, 11.4), "phone": (0.6, 11.4)}
    return [_pt(i, who, rng.uniform(lo, hi), rng.uniform(0.6, 8.4), rng) for who, (lo, hi) in part.items() for i in range(n)]


def test_each_beacon_has_its_own_strength_and_one_line_for_all_has_none():
    pts, site = _walked(), _site()
    vs = rm.visits(pts)
    model = rm.solve(rm.cells(vs, rm.terms(vs, site)), site)
    lv = model["level"]
    # Strengths apart as they are (the model leans each a little on the usual one).
    assert 10 < lv["keys"] - lv["bag"] < 20 and lv["keys"] > lv["phone"] > lv["bag"]
    assert set(model["rx"]) == set(RX) and all(rm.N_MIN <= n <= rm.N_MAX for _o, n, _c in model["rx"].values())
    assert model["rx"]["c"][0] - model["rx"]["b"][0] > 6.0                   # 10 dB apart in truth
    assert rm.r_squared(vs, rm.terms(vs, site), model, "e") > 0.7
    assert rm.fits(model)["a"][0] == pytest.approx(model["house"] + model["rx"]["a"][0], abs=0.06)


def _wrong(n=12, who="keys", pinned=(2.0, 2.0), really=(10.5, 8.0), label="[auto] Keys"):
    """A pinned beacon's own points, read while it was somewhere else: keys pinned in one place and carried to another."""
    rng = random.Random(21)
    return [{**_pt(i, who, *really, rng, label=label), "id": f"auto_{who}{i}", "x_m": pinned[0], "y_m": pinned[1]} for i in range(n)]


def test_automatic_points_go_with_their_pin_and_only_those():
    """The owner's house, 2026-12-11: 513 of 690 points were the automatic points of keys, a phone and two cars,
    unpinned weeks before and still believed. With its pin gone nothing says a beacon was ever at that spot."""
    mine, robot = _walked(), [_pt(1, "robot", 3.0, 3.0, random.Random(1), label="[robot] r1 Kitchen")]
    keys, tv = _wrong(), _wrong(4, "tv", label="[auto] [TV] Samsung 8 Series")
    cs = CalibrationStore.__new__(CalibrationStore)
    cs.data, cs.store = {"points": mine + keys + robot + tv, "model": {}}, SimpleNamespace(async_save=AsyncMock())
    assert cs.unpinned_auto({"tv": {}}) == {"keys": 12} and cs.unpinned_auto({"keys": {}, "tv": {}}) == {}
    assert cs.unpinned_auto(None) == {"keys": 12, "tv": 4}

    async def go():
        assert await cs.async_remove_auto({"keys"}) == 12 and cs.data["points"] == mine + robot + tv
        assert await cs.async_remove_auto({"keys", "phone", "robot"}) == 0       # never the owner's own, or the robot's
        assert cs.store.async_save.await_count == 1
    import asyncio
    asyncio.run(go())


def test_a_receiver_the_model_has_not_heard_is_read_at_the_houses_strength():
    """Beside the receivers of the model at the settings' own number, it sat a house's whole difference off."""
    pts, site = _walked(), _site(z=(3.0, 3.0))                          # "z": placed, and in no point
    vs = rm.visits(pts)
    model = rm.solve(rm.cells(vs, rm.terms(vs, site)), site)
    got = rm.fits(model, site)
    assert got["z"] == (model["house"], site.n_exp) and set(rm.fits(model)) == set(RX) and rm.fits(None, site) == {}
    cs = CalibrationStore.__new__(CalibrationStore)
    cs.engine = SimpleNamespace(data={DOMAIN: {}})
    cs.data = {"points": pts, "radio": {"kind": "visits", "why": "better", "house": model["house"],
                                         "rx": {s: [*v, 0.9] for s, v in model["rx"].items()}}}
    cs._model = SimpleNamespace(scanner_positions_m=lambda: {**{s: {} for s in RX}, "z": {}})
    live = cs.path_loss_by_source()
    assert live["z"] == {"rssi_1m": model["house"], "n": 2.5, "points": 0}
    assert {s: (v["rssi_1m"], v["n"]) for s, v in live.items()} == got
