"""The load sampler behind the opt-in report's env.hw / health.perf
(perf_sampler.py).

2026-09-29: "Add load numbers and CPU info to opt-in for this type of
decision in future", "need to watch the pi installs for max outs". A sampler
that measures load must not BE load, must not outlive its integration, must
not stack a second timer on a reload, must never raise into Home Assistant,
and must keep working — with fewer numbers — where there is no /proc or no
getloadavg. These tests hold it to each of those, the math it reports, and
the summary that reads it on the server.
"""

from __future__ import annotations
import math
import random

from padspan_engine import perf_sampler as ps


# ── the histogram and the rounding ──────────────────────────────────────────

def test_percentiles_are_nearest_rank_to_within_the_bin_width():
    h = ps._Hist()
    assert h.quantile(0.5) is None, "nothing measured is not zero"
    for v in range(1, 1001):
        h.add(v)
    assert h.n == 1000 and h.lo == 1 and h.hi == 1000
    assert abs(h.quantile(0.50) - 500) / 500 < 0.02
    assert abs(h.quantile(0.95) - 950) / 950 < 0.02
    assert h.quantile(1.0) == 1000 and h.quantile(0.0) >= 1
    # zeros (an idle CPU, no swap) and junk
    z = ps._Hist()
    for v in (0, 0, 0, -5, 10):
        z.add(v)
    for bad in (float("nan"), float("inf"), None, "x"):
        z.add(bad)
    assert z.n == 5 and z.zeros == 4 and z.lo == 0.0
    assert z.quantile(0.5) == 0.0 and z.quantile(1.0) == 10


def test_memory_is_bounded_however_long_the_window():
    h = ps._Hist()
    rnd = random.Random(7)
    vals = [10 ** rnd.uniform(-2, 6) for _ in range(200_000)]
    for v in vals:
        h.add(v)
    assert h.n == 200_000
    assert len(h.bins) < 1000, "a sparse bin per 2% of range, not a list of samples"
    vals.sort()
    exact = vals[math.ceil(0.95 * len(vals)) - 1]
    assert abs(h.quantile(0.95) - exact) / exact < 0.02


def test_a_merged_window_is_the_same_as_one_window():
    a, b, both = ps.PerfWindow(started=10.0), ps.PerfWindow(started=5.0), ps.PerfWindow(started=5.0)
    for i in range(1, 50):
        a.add("lag", i); both.add("lag", i)
    for i in range(50, 120):
        b.add("lag", i); both.add("lag", i)
    a.samples, b.samples = 3, 4
    a.over["lag"], b.over["lag"] = 1, 2
    a.merge(b)
    assert a.started == 5.0 and a.samples == 7 and a.over["lag"] == 3
    assert a.hists["lag"].bins == both.hists["lag"].bins and a.hists["lag"].n == both.hists["lag"].n
    assert (a.hists["lag"].lo, a.hists["lag"].hi) == (1, 119)
