"""Room location runs with the robot vacuum (vacuum_run.py, ws_vacuum.py's robot and run commands).

2026-11-24, the owner: the robot as an optional room-location tool, its points
"Added, with undo". What matters most here: calibration is backed up before a
run moves the robot, a run's points are exactly the ones undo takes away (the
owner's own points never), nothing is added where the tag was heard too
little, and the robot is sent home whatever way the run ends.

The robot is a fake Valetudo: vacuum_run.robot_call stubbed by a small class
that answers the four REST paths the way Valetudo 2026.10.0 does (and, for
robot_call itself, a real aiohttp server on this machine).
"""

from __future__ import annotations

import asyncio
import math
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


class _Cal:
    def __init__(self, points=None):
        self.points = [dict(p) for p in (points or [])]
        self.added = []
        self.made = len(self.points)                  # ids never reused, as calibration_store's random ones

    def list_points(self):
        return list(self.points)

    async def async_add_point(self, point, auto_cap=None):
        self.made += 1
        p = {**point, "id": f"cp_{self.made}"}
        self.points.append(p)
        self.added.append(p)
        return p

    async def async_delete_points(self, ids):
        before = len(self.points)
        self.points = [p for p in self.points if p["id"] not in ids]
        return before - len(self.points)

    async def async_set_weights(self, weights):
        n = 0
        for p in self.points:
            if p["id"] in weights:
                p["weight"] = max(1e-3 if p.get("robot_spot") else 0.1, min(10.0, float(weights[p["id"]])))   # calibration_store's
                n += 1
        return n


OWNER_POINT = {"id": "cp_owner", "label": "Kitchen table", "x_m": 1.0, "y_m": 1.0}


def _cal_store(points):
    from padspan_engine.calibration_store import CalibrationStore
    cs = CalibrationStore.__new__(CalibrationStore)
    cs.data = {"points": points}
    cs.store = SimpleNamespace(async_save=AsyncMock())
    cs.rf_points_changed = lambda: None
    return cs

from padspan_engine import vacuum_use as vu  # noqa: E402


def _stop(x, y, rssi, room="Kitchen", map_id="m1", floor="main"):
    return vu.stop_record(x, y, floor, room, "2026-11-27T10:00:00+00:00", "2026-11-27T10:00:20+00:00",
                          [{"source": s, "rssi_samples": [v] * 10} for s, v in rssi.items()], map_id=map_id)


def _robot_pts(cal):
    return [p for p in cal.points if str(p.get("label") or "").startswith("[robot]")]


def _spot_sums(cal, runs):
    """Each spot group's live visits: (sum of weights, the run weight each stands for)."""
    live = {r["id"] for r in runs if not r.get("undone")}
    out: dict = {}
    for p in _robot_pts(cal):
        if p.get("robot_spot") and vu.owner_of(p) in live:
            w, base = out.get(p["robot_spot"], (0.0, set()))
            out[p["robot_spot"]] = (w + p["weight"], base | {p["robot_weight"]})
    return out


def _sums_hold(cal, runs):
    for g, (w, base) in _spot_sums(cal, runs).items():
        assert len(base) == 1 and w == pytest.approx(next(iter(base)), abs=1e-9), (g, w, base)


# ── how two stops compare, and the watch ──

BASE = {"a": -60.0, "b": -70.0, "c": -75.0, "d": -82.0}


def _moved(k):
    """Readings 6 dB apart a step: the tag riding the robot."""
    return {"a": -60.0 - 6 * k, "b": -70.0 + 6 * k, "c": -75.0 - 3 * k, "d": -82.0 + 3 * k}


def test_two_stops_compare_three_ways():
    cmp = lambda a, b: vu.compare(_stop(1, 1, a), _stop(4, 1, b))[0]       # noqa: E731
    near = {k: v + 1.5 for k, v in BASE.items()}
    assert cmp(BASE, near) == vu.UNCHANGED
    assert cmp(BASE, {**near, "c": -77.5}) == vu.UNSURE                     # one of four off: it cannot tell
    assert cmp(BASE, {**near, "c": -77.0}) == vu.UNSURE                     # exactly 2.0 dB is not "within" (fourth review)
    assert vu.compare(_stop(1, 1, BASE), _stop(4, 1, {**BASE, "c": -77.0}))[2] == 1
    assert cmp(BASE, {**near, "c": -77.5, "d": -85.0}) == vu.MOVED          # two of four: moved
    five = {**BASE, "e": -78.0}
    assert cmp(five, {**five, "c": -79.0}) == vu.UNCHANGED                  # one in five may be shadowed
    assert cmp(five, {**five, "c": -79.0, "d": -85.0}) == vu.UNSURE
    assert cmp(five, {**five, "a": -66.0, "c": -79.0, "d": -85.0}) == vu.MOVED
    two = {"a": -60.0, "b": -70.0}
    assert cmp(two, two) == vu.UNCHANGED                                    # two receivers: both stayed, suspect
    assert cmp(two, {"a": -64.0, "b": -66.0}) == vu.MOVED                   # both moved
    assert cmp(two, {"a": -64.0, "b": -70.5}) == vu.UNSURE
    assert cmp(two, {"a": -60.0}) is None                                   # one receiver in common: no comparison
    assert cmp({**two, "c": -70.0, "d": -71.0}, {**two, "x": -70.0, "y": -71.0}) is None   # two of six: not comparable
    # A short stop: receivers it heard too few times to compare on are no sign of another place (2026-12-14).
    short = _stop(4, 1, two)
    short["readings"] += [{"source": s, "rssi_samples": [-70.0] * 3, "median": -70.0, "se": 1.0, "n": 3} for s in "cd"]
    assert vu.compare(_stop(1, 1, {**two, "c": -70.0, "d": -71.0}), short)[0] == vu.UNCHANGED
    assert vu.compare(_stop(1, 1, BASE), _stop(4, 1, near))[1] == 4


def test_the_watch_lets_a_stop_in_only_once_two_later_chains_moved_from_it():
    w = vu.TagWatch()
    a, b, c, d = (_stop(1.5 * k, 1.0, _moved(k)) for k in range(4))
    assert w.add(a) == ([], [], False) and w.add(b) == ([], [], False)
    assert w.add(c) == ([a], [], False) and w.add(d) == ([b], [], False)
    assert w.rest() == [c, d] and w.pending == []                           # never confirmed: in at the end, the tag counting as on


def test_cannot_tell_neither_links_nor_confirms():
    """Second review: "cannot tell" counted as "moved", so stops only two receivers heard went in."""
    w = vu.TagWatch()
    a = _stop(0.0, 1.0, BASE)
    w.add(a)
    for k in range(1, 4):                                                   # each shares one receiver with a: no comparison
        good, out, off = w.add(_stop(1.5 * k, 1.0, {f"x{k}": -60.0, f"y{k}": -70.0, "a": -60.0 - 6 * k}))
        assert a not in good
    assert a in w.rest()                                                    # never shown either way: in at the end, as on


def test_one_shadowed_receiver_never_confirms_and_one_chain_confirms_once():
    """Second review: a lying stop with one receiver 2.5 dB off differed from the two lying stops after it, and
    those two (one chain) let it in."""
    lie = {"a": -66.0, "b": -64.0, "c": -71.0, "d": -69.0}
    w = vu.TagWatch()
    s6 = _stop(6.0, 0.5, {**lie, "b": -66.5})                               # one receiver shadowed
    s7, s8 = _stop(6.0, 2.0, lie), _stop(7.5, 2.0, lie)
    w.add(s6)
    assert w.add(s7)[0] == [] and w.add(s8)[0] == []                        # "unsure": no confirmation
    # Even two receivers off: s7 and s8 are one chain, so they confirm s6 once.
    w = vu.TagWatch()
    s6 = _stop(6.0, 0.5, {**lie, "b": -66.5, "d": -71.5})
    w.add(s6)
    w.add(_stop(6.0, 1.0, lie))
    good, out, off = w.add(_stop(6.0, 1.5, lie))
    assert s6 not in good and not off and s6 in w.rest()                    # unconfirmed: in at the end, as on


def test_a_chain_waits_for_the_end_and_only_a_fall_leaves_it_out():
    """2026-12-15, the tag counts as on: a chain of unchanged readings is no proof the tag lies still, so its stops wait
    for the run's end and go in then, as a clean's readings do (until then they were left out). Only a fall leaves stops
    out: the chain that shows one, and every stop after the last one known to be taken with the tag on."""
    five = {**BASE, "e": -78.0}
    w = vu.TagWatch()
    a, b = _stop(1.0, 1.0, five), _stop(3.5, 1.0, {**five, "c": -79.0})    # 2.5 m apart, one in five off: a chain
    w.add(a)
    w.add(b)
    c, d = _stop(1.0, 4.0, {**_moved(3), "e": -66.0}), _stop(3.5, 4.0, {**_moved(5), "e": -90.0})
    assert w.add(c) == ([], [], False)
    assert w.add(d) == ([], [], False) and w.waiting() == [c, d]            # two chains moved from them: still waiting
    assert w.rest() == [a, b, c, d]                                         # no fall shown: in at the end
    w = vu.TagWatch()
    first = _stop(1.0, 1.0, BASE)
    w.add(first)
    w.add(_stop(2.5, 1.0, BASE))
    good, out, off = w.add(_stop(3.1, 1.0, BASE))                           # 2 m: the tag came off
    assert off and good == [] and len(out) == 3 and out[0] is first and w.pending == []
    # A fall after stops known to be taken with the tag on: they still go in, as a clean keeps them (robot_beacon._known).
    w = vu.TagWatch()
    on = [_stop(1.5 * k, 3.0, _moved(k)) for k in range(4)]
    let_in = []
    for st in on:
        let_in += w.add(st)[0]
    assert let_in == on[:2]
    lying = [_stop(1.5 * k, 1.0, BASE) for k in range(4, 7)]
    w.add(lying[0])
    w.add(lying[1])
    good, out, off = w.add(lying[2])
    assert off and on[2] not in good and lying[0] in out and w.rest() == []


def test_the_same_readings_close_together_are_no_chain():
    """2026-12-14: a tag riding the robot reads alike at two spots close together; a still beside a pause chained it
    and left it out for good. Only far apart is "unchanged" a sign of a tag lying still."""
    w = vu.TagWatch()
    a, b = _stop(1.0, 1.0, BASE), _stop(2.5, 1.0, BASE)                     # 1.5 m apart
    w.add(a)
    w.add(b)
    c, d = _stop(1.0, 4.0, _moved(3)), _stop(2.5, 4.0, _moved(5))
    assert w.add(c) == ([], [], False)
    assert w.add(d) == ([a, b], [], False)                                  # two later stops moved from both: in


def test_a_receiver_drifting_never_lets_a_lying_tag_in():
    on = _stop(0.0, 1.0, _moved(4))
    lying = {"a": -60.0, "b": -70.0, "c": -75.0}
    let_in, off = [], False
    w = vu.TagWatch()
    for s in (on, _stop(1.5, 1.0, lying), _stop(3.0, 1.0, {**lying, "b": -72.1}), _stop(3.0, 3.2, {**lying, "b": -71.0})):
        good, out, off = w.add(s)
        let_in += good
    # Not even the stop before the fall: its two confirmers both read the lying tag, only "unsure" about each
    # other (third review), so they are not two pieces of evidence. Left out, never a lying one in.
    assert off and let_in == [] and on in out
    w = vu.TagWatch()
    let_in, left = [], []
    for k in range(6):
        good, out, off = w.add(_stop(1.5 * k, 1.0, {**lying, "a": -60.0 - 1.1 * k}))
        let_in += good
        left += out
        if off:
            break
    # A slow drift no longer ends the run (stops 3 m apart differ 2.2 dB: not unchanged directly), and stops 1.5 m
    # apart are no chain (2026-12-14): nothing confirms one as it goes, and nothing shows a fall, so at the end every one
    # goes in, the tag counting as on (2026-12-15), as a clean's readings do.
    assert let_in == [] and left == [] and len(w.rest()) == 6


def test_confirmation_spots_are_far_heard_well_and_not_one_chain():
    waiting = [_stop(3.5, 3.5, _moved(0))]
    near = (_stop(3.5, 2.0, _moved(1)), {"x": 1})
    loud = (_stop(0.5, 0.5, {**_moved(2), "e": -80.0}), {"x": 2})
    same = (_stop(0.5, 3.0, {**_moved(2), "e": -80.0}), {"x": 3})          # reads as loud does: one chain with it
    other = (_stop(6.0, 0.5, _moved(5)), {"x": 4})
    assert vu.confirm_spots(waiting, [near, loud, same, other]) == [loud, other]
    assert vu.confirm_spots([], [near, loud, same, other]) == []           # nothing waiting: nowhere to go


def test_a_repeat_visit_is_the_same_spot_room_floor_and_map():
    run1 = {"id": "rr_one", "tag": "T", "points": ["cp_1"], "stops": [], "undone": False}
    s1 = {**_stop(2.0, 2.0, {"a": -60.0, "b": -70.0}), "point_id": "cp_1", "weight": 1.0, "spot": "m1#aaaa"}
    run1["stops"].append(s1)
    p1 = {**vu.stop_point("rr_one", s1, 1.0, "T", 0.1, 20), "id": "cp_1", "robot_spot": "m1#aaaa", "robot_weight": 1.0}
    cal = _Cal([OWNER_POINT, p1])
    run2 = {"id": "rr_two", "tag": "T", "points": [], "stops": [], "undone": False}
    runs = [run1, run2]
    for stop, joined in ((_stop(2.6, 2.0, {"a": -66.0}), False),                 # 0.6 m away
                         (_stop(2.3, 2.0, {"a": -66.0}, room="Hall"), False),    # another room
                         (_stop(2.3, 2.0, {"a": -66.0}, floor="upper"), False),  # another floor
                         (_stop(2.3, 2.0, {"a": -66.0}, map_id="m2"), False),    # a map imported again
                         (_stop(2.3, 2.0, {"a": -66.0}, map_id=""), False),      # a stop from before map ids
                         (_stop(2.4, 2.0, {"a": -66.0}), True)):                 # 0.4 m: the same spot
        run2["stops"].append(stop)
        assert asyncio.run(vu.async_add_stop(cal, runs, run2, stop, 1.0, 0.1, 20)) is joined, stop
    assert next(p for p in cal.points if p["id"] == "cp_1")["weight"] == pytest.approx(0.5)
    assert [p for p in cal.points if p["id"] == run2["points"][-1]][0]["weight"] == pytest.approx(0.5)
    assert next(p for p in cal.points if p["id"] == run2["points"][4]).get("robot_spot") is None   # no map id: no spot
    assert all(p["label"].startswith("[robot] rr_two ") for p in cal.points if p["id"] in run2["points"])
    # A point relabelled by hand is the owner's now: never a visit to share a spot with.
    cal2 = _Cal([{**p1, "label": "By the fridge"}])
    run3 = {"id": "rr_three", "tag": "T", "points": [], "stops": [], "undone": False}
    s3 = _stop(2.0, 2.0, {"a": -66.0})
    run3["stops"].append(s3)
    assert asyncio.run(vu.async_add_stop(cal2, [run1, run3], run3, s3, 1.0, 0.1, 20)) is False
    assert cal2.points[0]["label"] == "By the fridge" and cal2.points[0]["weight"] == 1.0


def _monte_carlo(runs=200, sigma=0.75, shadow_db=2.5, shadowed=2, seed=20261127):
    """A fallen tag in a 15-stop serpentine, 1.5 m steps, four corner receivers: each receiver's median off by
    Gaussian noise, two receivers shadowed at the first stop heard from the fallen tag, the drives back at the
    end. (runs whose readings showed the fall and still let a stop heard from the fallen tag in, falls never shown:
    their stops all go in, the tag counting as on, 2026-12-15)."""
    import random
    rng = random.Random(seed)
    rx = {"a": (0.5, 0.5), "b": (8.5, 0.5), "c": (0.5, 5.5), "d": (8.5, 5.5)}
    cols, rows = [1.0, 2.5, 4.0, 5.5, 7.0], [1.0, 2.5, 4.0]
    path = [(x, y) for j, y in enumerate(rows) for x in (cols if j % 2 == 0 else cols[::-1])]

    def stop(x, y, src, shadow, i):
        vals = {k: -45 - 25 * math.log10(max(0.3, math.hypot(src[0] - a, src[1] - b))) + rng.gauss(0, sigma)
                + shadow.get(k, 0.0) for k, (a, b) in rx.items()}
        s = _stop(x, y, vals)
        s["i"] = i
        return s
    leaks = missed = 0
    for _ in range(runs):
        f = rng.randrange(2, len(path))
        t = rng.random()
        (x0, y0), (x1, y1) = path[f - 1], path[f]
        lie = (x0 + t * (x1 - x0), y0 + t * (y1 - y0))
        sh = {k: -shadow_db for k in rng.sample(sorted(rx), shadowed)}
        w, let_in, visited, off = vu.TagWatch(), [], [], False
        for i, (x, y) in enumerate(path):
            s = stop(x, y, (x, y) if i < f else lie, sh if i == f else {}, i)
            visited.append((s, {}))
            good, out, off = w.add(s)
            let_in += good
            if off:
                break
        if not off:
            for prev, _at in vu.confirm_spots(w.waiting(), visited):
                good, out, off = w.probe(stop(prev["x_m"], prev["y_m"], lie, {}, -1))
                let_in += good
                if off:
                    break
        let_in += w.rest()
        leaks += off and any(s["i"] >= f for s in let_in)
        missed += not off
    return leaks, missed


def test_a_seeded_monte_carlo_of_clean_medians_lets_no_lying_tag_in_after_a_fall_it_shows():
    """Third review: readings with little spread each (every packet counted: a standard error near the whole-dB
    floor) but medians off by 0.75 dB of noise, a 2.5 dB shadow: about 2 in 100 falls let a lying stop in with
    confirmers merely "moved" from each other; with them clearly apart, none in 200 (nor at 1.0 dB, nor with a 4 dB
    shadow). Since 2026-12-15 the tag counts as on: a fall the readings never show lets its stops in at the run's end, as
    a clean's (here about 1 in 15 at 0.75 dB, 1 in 8 at 1.0 dB)."""
    for kw, most in (({}, 20), ({"sigma": 1.0}, 35), ({"shadow_db": 4.0}, 20), ({"shadowed": 1}, 25)):
        leaks, missed = _monte_carlo(**kw)
        assert leaks == 0 and missed <= most, (kw, leaks, missed)


SIM_RX = {
    3: {"a": (0.5, 0.5), "b": (8.5, 0.5), "c": (0.5, 5.5)},
    4: {"a": (0.5, 0.5), "b": (8.5, 0.5), "c": (0.5, 5.5), "d": (8.5, 5.5)},
    5: {"a": (0.5, 0.5), "b": (8.5, 0.5), "c": (0.5, 5.5), "d": (8.5, 5.5), "e": (4.5, 3.0)},
    8: {"a": (0.5, 0.5), "b": (8.5, 0.5), "c": (0.5, 5.5), "d": (8.5, 5.5), "e": (4.5, 0.5), "f": (4.5, 5.5),
        "g": (0.5, 3.0), "h": (8.5, 3.0)},
}


def tagwatch_sim(runs, nrx, seed, fall=True, sigma=(3.0, 7.0), adverts=(6, 30)):
    """Runs of a 15-stop serpentine (1.5 m steps) in a 9 x 6 m house, as the run engine drives the tag watch (stops,
    then the drives back, then the end). Every advert is heard with its receiver's own noise (sigma drawn from 3 to 7
    dB per receiver and run), 6 to 30 adverts a receiver at each stop (sigma, adverts), in whole dB. With fall, the tag falls between
    two stops and lies there, 1 or 2 receivers shadowed 2.5 to 4 dB at the first stop heard from it. Returns (runs
    that showed the fall and still let a stop heard from the fallen tag in, stops kept from before the fall, stops before
    the fall, runs that ended "come off"). A fall never shown lets its stops in at the run's end: the tag counts as on
    (2026-12-15)."""
    import random
    rng = random.Random(seed)
    rx = SIM_RX[nrx]
    cols, rows = [1.0, 2.5, 4.0, 5.5, 7.0], [1.0, 2.5, 4.0]
    path = [(x, y) for j, y in enumerate(rows) for x in (cols if j % 2 == 0 else cols[::-1])]
    leaks = kept = before = offs = 0
    for _ in range(runs):
        sig = {k: rng.uniform(*sigma) for k in rx}
        f, lie, sh = len(path) + 1, None, {}
        if fall:
            f = rng.randrange(2, len(path))
            t = rng.random()
            (x0, y0), (x1, y1) = path[f - 1], path[f]
            lie = (x0 + t * (x1 - x0), y0 + t * (y1 - y0))
            sh = {k: -rng.uniform(2.5, 4.0) for k in rng.sample(sorted(rx), rng.choice((1, 2)))}

        def stop(x, y, src, shadow, i):
            reads = []
            for k, (a, b) in rx.items():
                true = -45 - 25 * math.log10(max(0.3, math.hypot(src[0] - a, src[1] - b))) + shadow.get(k, 0.0)
                reads.append({"source": k, "rssi_samples": [float(round(true + rng.gauss(0, sig[k])))
                                                            for _ in range(rng.randint(*adverts))]})
            s = vu.stop_record(x, y, "main", "Kitchen", "", "", reads, map_id="m1")
            s["i"] = i
            return s
        w, let_in, visited, off = vu.TagWatch(), [], [], False
        for i, (x, y) in enumerate(path):
            s = stop(x, y, (x, y) if i < f else lie, sh if i == f else {}, i)
            visited.append((s, {}))
            good, out, off = w.add(s)
            let_in += good
            if off:
                break
        if not off:
            for prev, _at in vu.confirm_spots(w.waiting(), visited):
                good, out, off = w.probe(stop(prev["x_m"], prev["y_m"], lie if fall else (prev["x_m"], prev["y_m"]), {}, -1))
                let_in += good
                if off:
                    break
        let_in += w.rest()
        leaks += off and any(s["i"] >= f for s in let_in)
        kept += sum(1 for s in let_in if s["i"] < f)
        before += min(f, len(path))
        offs += off
    return leaks, kept, before, offs


def test_a_seeded_monte_carlo_of_noisy_adverts_keeps_every_stop_of_a_tag_riding_along():
    """The coordinator, 2026-11-27: per-advert noise of 3 to 7 dB over 6 to 30 adverts, a 2.5 to 4 dB shadow on one or
    two receivers at the first stop heard from the fallen tag, 3, 4, 5 and 8 receivers: no stop heard from it goes in
    after a fall the readings show. Since 2026-12-15 the tag counts as on: with this much noise a fall is seldom shown,
    and then every stop goes in at the run's end, as a clean's; a tag riding the whole way keeps every stop.
    (The full sweep, 500 runs a setting and the riding runs: scripts/robot_tagwatch_sweep.py.)"""
    for nrx in (3, 4, 5, 8):
        leaks, kept, before, _offs = tagwatch_sim(90, nrx, seed=nrx)
        assert leaks == 0 and kept == before, (nrx, leaks, kept, before)
        # And a tag riding the whole way keeps every stop and seldom ends its run "come off" (2 m alone, with this noise:
        # two runs in three).
        _l, kept, before, offs = tagwatch_sim(40, nrx, seed=100 + nrx, fall=False)
        assert offs <= 2 and kept == before, (nrx, offs, kept, before)
    # Every packet counted (60 to 200 adverts a receiver), three receivers: exactly 2.0 dB, common in whole-dB medians,
    # counted "within" ended about 8 riding runs in 100 "come off" (fourth review); counted off, about 1 in 200.
    _l, _k, _b, offs = tagwatch_sim(60, 3, seed=103, fall=False, adverts=(60, 200))
    assert offs <= 2, offs


def test_the_tagwatch_sweep():
    """The full sweep, run by scripts/robot_tagwatch_sweep.py (TAGWATCH_SWEEP=<runs a setting>); skipped otherwise."""
    import os
    runs = int(os.environ.get("TAGWATCH_SWEEP") or 0)
    if not runs:
        pytest.skip("the full sweep: scripts/robot_tagwatch_sweep.py")
    print()
    print("receivers | falls shown, a lying stop in | kept before the fall | ended 'come off' | riding: kept | ended 'come off'")
    for nrx in (3, 4, 5, 8):
        leaks, kept, before, offs = tagwatch_sim(runs, nrx, seed=nrx)
        _l, rkept, rbefore, roffs = tagwatch_sim(max(1, runs * 2 // 5), nrx, seed=100 + nrx, fall=False)
        print(f"{nrx:9} | {leaks:4}/{runs} | {kept / before:6.0%} | {offs:4}/{runs} | {rkept / rbefore:6.0%} | "
              f"{roffs:3}/{max(1, runs * 2 // 5)}")
        assert leaks == 0
    print("every packet counted: 60 to 200 adverts")
    for nrx in (3, 4, 5, 8):
        leaks, kept, before, offs = tagwatch_sim(runs, nrx, seed=400 + nrx, adverts=(60, 200))
        _l, rkept, rbefore, roffs = tagwatch_sim(max(1, runs * 2 // 5), nrx, seed=500 + nrx, fall=False, adverts=(60, 200))
        print(f"{nrx:9} | {leaks:4}/{runs} | {kept / before:6.0%} | {offs:4}/{runs} | {rkept / rbefore:6.0%} | "
              f"{roffs:3}/{max(1, runs * 2 // 5)}")
        assert leaks == 0
    print("the noisiest: sigma 6 to 7 dB an advert, 6 to 12 adverts")
    for nrx in (3, 4, 5, 8):
        leaks, kept, before, offs = tagwatch_sim(runs, nrx, seed=200 + nrx, sigma=(6.0, 7.0), adverts=(6, 12))
        _l, rkept, rbefore, roffs = tagwatch_sim(max(1, runs * 2 // 5), nrx, seed=300 + nrx, fall=False, sigma=(6.0, 7.0),
                                                 adverts=(6, 12))
        print(f"{nrx:9} | {leaks:4}/{runs} | {kept / before:6.0%} | {offs:4}/{runs} | {rkept / rbefore:6.0%} | "
              f"{roffs:3}/{max(1, runs * 2 // 5)}")
        assert leaks == 0


def test_each_receiver_keeps_its_median_and_standard_error_and_few_samples_sit_out():
    s = vu.stop_record(1, 1, "main", "Kitchen", "", "", [
        {"source": "a", "rssi_samples": [-60.0, -62.0, -58.0, -61.0, -59.0, -60.0, -63.0, -57.0, -60.0, -60.0]},
        {"source": "b", "rssi_samples": [-70.0] * 5}], map_id="m1")
    a, b = s["readings"]
    assert a["median"] == -60.0 and a["n"] == 10 and 0.5 < a["se"] < 1.0 and b["n"] == 5
    assert b["se"] == pytest.approx(1.253 * vu.SIGMA_MIN / math.sqrt(5), abs=1e-3)   # whole-dB floor, not 0
    assert vu.few_samples(s) == 1 and set(vu._stats(s)) == {"a"}
    # The same 3 dB: moved between two clean stops, within between two noisy ones.
    clean = lambda v: [{"source": k, "rssi_samples": [x] * 30} for k, x in v.items()]          # noqa: E731
    noisy = lambda v: [{"source": k, "rssi_samples": [x + d for d in (-8, 8, -6, 6, -4, 4, 0, 0)]} for k, x in v.items()]   # noqa: E731
    lo, hi = {"a": -60.0, "b": -70.0, "c": -75.0}, {"a": -63.0, "b": -73.0, "c": -78.0}
    st = lambda r: vu.stop_record(1, 1, "main", "K", "", "", r, map_id="m1")                  # noqa: E731
    assert vu.compare(st(clean(lo)), st(clean(hi)))[0] == vu.MOVED
    # Too noisy to have shown the change: no sign either way, never "unchanged" (2026-12-14, the owner's tag called
    # fallen off on readings like these).
    assert vu.compare(st(noisy(lo)), st(noisy(hi)))[0] == vu.UNSURE
    # 11 dB on every receiver (past twice the noisy pair's combined error, short of three times): moved and clearly
    # apart between clean stops; neither between noisy ones.
    far = {k: v - 11.0 for k, v in lo.items()}
    assert vu.compare(st(clean(lo)), st(clean(far)))[0] == vu.MOVED and vu.apart(st(clean(lo)), st(clean(far)))
    assert vu.compare(st(noisy(lo)), st(noisy(far)))[0] != vu.MOVED and not vu.apart(st(noisy(lo)), st(noisy(far)))


def test_a_spot_many_runs_stood_on_still_weighs_one_runs_weight():
    """Third review: calibration's 0.1 floor made a spot of eleven full visits weigh 1.1, six fill visits 0.6."""
    cal = _Cal([OWNER_POINT])
    runs = []
    for k, (x, w) in enumerate([(2.0, 1.0)] * 11 + [(3.5, 0.5)] * 6):
        r = {"id": f"rr_{k:02d}", "tag": "T", "points": [], "stops": [], "undone": False}
        runs.append(r)
        s = _stop(x, 2.0, {"a": -60.0, "b": -70.0})
        r["stops"].append(s)
        asyncio.run(vu.async_add_stop(cal, runs, r, s, w, 0.1, 20))
        _sums_hold(cal, runs)
    sums = sorted(round(w, 9) for w, _b in _spot_sums(cal, runs).values())
    assert sums == [0.5, 1.0] and min(p["weight"] for p in _robot_pts(cal)) == pytest.approx(0.5 / 6)
    asyncio.run(vu.async_take_out(cal, runs, runs[0]))
    runs[0]["undone"] = True
    _sums_hold(cal, runs)
    assert sorted(round(w, 9) for w, _b in _spot_sums(cal, runs).values()) == [0.5, 1.0]
    # Calibration keeps such a share; every other point keeps its floor of 0.1.
    cs = _cal_store([])
    cs._model = None
    cs.excluded_sources = lambda: set()
    small = cs._clean_point({"x_m": 1.0, "y_m": 1.0, "weight": 0.05, "robot_spot": "m1#ab", "robot_weight": 0.5})
    plain = cs._clean_point({"x_m": 1.0, "y_m": 1.0, "weight": 0.05})
    assert small["weight"] == 0.05 and plain["weight"] == 0.1
    cs.data["points"] = [small, plain]
    asyncio.run(cs.async_set_weights({small["id"]: 0.0005, plain["id"]: 0.05}))
    assert small["weight"] == 1e-3 and plain["weight"] == 0.1


def test_a_chain_whose_ends_moved_from_each_other_is_no_fall():
    """Third review: a chain was taken for a lying tag though its two ends compared "moved"."""
    base = {"a": -60.0, "b": -70.0, "c": -75.0, "d": -82.0}
    w = vu.TagWatch()
    stops = [_stop(1.5 * k, 1.0, {s: v + 1.5 * k for s, v in base.items()}) for k in range(3)]   # 1.5 dB a step
    offs = [w.add(s)[2] for s in stops]
    assert vu.compare(stops[0], stops[2])[0] == vu.MOVED and offs == [False, False, False]
    assert w.add(_stop(4.5, 1.0, {s: v + 4.5 for s, v in base.items()}))[2] is False



# ── the tag proven from the readings themselves (2026-12-14) ─────────────────

def test_a_tag_never_climbs_back_on_so_a_later_proof_proves_every_stop_before_it():
    """The owner: his tag "has never fallen off". A stop confirmed later shows the tag rode the robot then, so it rode
    for every stop before it too, the ones no two later stops happened to confirm among them."""
    w = vu.TagWatch()
    first = _stop(0.0, 1.0, _moved(0))
    w.add(first)
    lone = {"a": -60.0, "b": -70.0, "x": -80.0}                              # shares too little with what follows
    lonely = _stop(1.5, 6.0, lone)
    w.add(lonely)
    good = []
    for k in range(1, 4):
        good += w.probe(_stop(3.0 * k, 1.0, _moved(k)))[0]
    # first: two later readings moved from it, apart; lonely, never comparable with any: proven once the reading
    # after it was confirmed too.
    assert good == [first, lonely]
    assert w.rest() == []
    assert {id(s) for s in w.riding()} >= {id(first), id(lonely)}


def test_vouch_proves_every_stop_so_far_and_a_chain_still_waits():
    w = vu.TagWatch()
    a = _stop(0.0, 1.0, BASE)
    assert w.add(a)[0] == []
    w.vouch()
    assert w.on_until() == w.serial() == 1
    assert w._decide() == [a] and w.rest() == []                           # in as soon as it is vouched for
    five = {**BASE, "e": -78.0}
    w = vu.TagWatch()
    c1, c2 = _stop(1.0, 1.0, five), _stop(3.5, 1.0, {**five, "c": -79.0})  # a chain: never vouched for
    w.add(c1)
    w.add(c2)
    w.vouch()
    assert w._decide() == [] and w.riding() == []                           # it waits for a fall or the end
    assert w.rest() == [c1, c2]                                             # no fall: in at the end


def test_the_dock_check_needs_a_drop_no_day_at_the_dock_explains():
    """The owner's tag, on the robot every time, read up to 8 dB off its nightly dock reading after a clean."""
    night = _stop(0.0, 0.0, {"a": -72.0, "b": -81.0, "c": -90.0, "d": -90.0})
    day = _stop(0.0, 0.0, {"a": -67.5, "b": -74.0, "c": -82.0, "d": -89.0})   # 4.5, 7 and 8 dB: still on
    gone = _stop(0.0, 0.0, {"a": -88.0, "b": -95.0, "c": -91.0, "d": -90.0})  # 16 and 14 dB: lying elsewhere
    assert vu.apart(night, day) and not vu.dropped(night, day)
    assert vu.dropped(night, gone)


def test_the_live_check_proves_the_tag_riding_once_windows_are_clearly_apart_twice():
    lw = vu.LiveWatch()
    for k in range(3):
        lw.step({**_stop(3.0 * k, 1.0, _moved(k)), "serial": 10 * k})
    # W1 differs clearly from W0 before it and W2 after it: the tag rode through W1, so up to its serial, not W2's
    # (the tag may have fallen between W1 and W2).
    assert lw.rode and lw.rode_upto == 10
    lw = vu.LiveWatch()
    for k in range(4):                                                       # moved, but never clearly apart
        lw.step(_stop(3.0 * k, 1.0, {"a": -60.0 - 2.5 * k, "b": -70.0 + 2.5 * k, "c": -75.0, "d": -82.0}))
    assert not lw.rode
