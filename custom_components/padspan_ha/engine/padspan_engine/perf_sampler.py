# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""How hard the machine is working, for the opt-in usage report.

The engine's part of the legacy module `perf_sampler.py`: PadSpan's own cost.
Each live snapshot build and each presence poll gives its time to
`record_duration`, and the window keeps it in a bounded histogram. The code
below is the legacy code as it was, with the engine's context in place of the
Home Assistant object.

The legacy file holds what has not moved yet. PadSpan's own sizes and the run
log on disk follow into this file, because they measure the engine's data.
The bridge keeps the timer that samples the host's load, memory and loop lag,
the hardware class and the send. It takes the engine's window when it sends a
report.

  * O(1) memory: each metric is a _Hist — counts in log-spaced bins 2% wide
    (a sparse dict: a few hundred ints at most, however long the window)
    plus exact min/max. A day of one-a-minute samples or ten thousand
    snapshot builds cost the same. Percentiles read off the bins are good to
    about ±1%, finer than the two significant figures they are reported at.
  * Every entry point is wrapped: nothing here raises into its caller.
"""

from __future__ import annotations

import math
import time
from typing import Any

from .const import DOMAIN
from .report import enabled
from .quiet_errors import note as _quiet_error

_DATA_WINDOW = "_perf_window"       # stats since the last report — survives a reload
_DATA_SETTLE = "_perf_settle"       # start-up grace (see _settling) — survives a reload

# Started with Home Assistant: nothing is sampled until this long after it is
# running. A start-up (every integration loading, the recorder catching up)
# pegs a Pi for minutes; sampled, every restart would read as a max-out.
STARTUP_GRACE_S = 300.0

METRICS: tuple[str, ...] = ("load", "cpu", "rss", "mem", "swap", "lag", "snap", "cycle", "loop",
                            # the snapshot build by phase (snapshot_builder), and HA's state count
                            "snap_ble", "snap_ha", "snap_objects", "snap_enrich", "states",
                            # inside "ha": its CPU time, and its three parts (0.38.133)
                            "snap_ha_cpu", "snap_ha_areas", "snap_ha_tags", "snap_ha_radios",
                            # how steady identified objects sit (presence_coordinator
                            # _note_steadiness), and the occupancy estimate (ws_occupancy)
                            "pos_n", "pos_unk", "pos_heard", "pos_chg", "occ_unk", "occ_conf",
                            # addresses the corrected wearable numbers added to or took
                            # from an estimate (ws_occupancy), when they did
                            "occ_wear_gain", "occ_wear_lost", "occ_wear_more", "occ_wear_fewer",
                            # positioning_unsure's share and fusion's room changes (0.38.165)
                            "pos_unsure", "fusion_chg",
                            # HA's device and entity registries, the most same-named devices
                            "ha_devices", "ha_entities", "dev_dup",
                            # readings the receivers' minimum signal kept out of positioning, per poll
                            "floor_drop",
                            # Bermuda: its entities and devices, and what the "ha" phase
                            # works through for them (raw_counts in the snapshot)
                            "bermuda_ents", "bermuda_rcv", "tag_cands", "saved_missing",
                            # objects merged by their HA device this build (0.38.109)
                            "dev_merged",
                            # the guessing merges this build: same name, same maker data, and
                            # devices the guard kept out of one; ble objects whose address type
                            # is known (snapshot_builder, raw_counts)
                            "merge_name", "merge_data", "merge_held", "type_known_pc",
                            # object history rows on a throwaway address (#91, raw_counts)
                            "nrpa_hist",
                            # a big crowd's strangers left out of the live update (#91, raw_counts)
                            "obj_held",
                            # the poll's object counts, and Lost & Found (padspan_sizes)
                            "smoothed", "background", "lostfound",
                            # PadSpan's size (padspan_sizes)
                            "objects", "history", "obj_kb", "history_mb",
                            "ble_addrs", "ble_mb", "ble_new", "ble_old", "esp_addrs",
                            # the live snapshot as held between builds, as JSON, and how often it goes
                            "snap_mb", "snap_json_mb", "snap_req",
                            # Home Assistant while each kind of view is on a screen (VIEW_CLASSES)
                            *(f"{m}@{c}" for c in ("atlas", "sim", "other", "none") for m in ("cpu", "lag", "rss")))
OVER: tuple[str, ...] = ("load", "cpu", "mem", "lag")

_LOG_R = math.log(1.02)      # bin width: 2%


class _Hist:
    """A bounded histogram: log-spaced bins 2% wide, exact min/max/count.

    Values <= 0 (an idle CPU, no swap) count in `zeros`; negatives are
    clamped to 0, non-finite values dropped.
    """

    __slots__ = ("n", "zeros", "bins", "lo", "hi")

    def __init__(self) -> None:
        self.n = 0
        self.zeros = 0
        self.bins: dict[int, int] = {}
        self.lo = math.inf
        self.hi = -math.inf

    def add(self, v: float) -> None:
        try:
            v = float(v)
        except (TypeError, ValueError):
            return
        if not math.isfinite(v):
            return
        v = max(0.0, v)
        self.n += 1
        self.lo = min(self.lo, v)
        self.hi = max(self.hi, v)
        if v <= 0.0:
            self.zeros += 1
            return
        k = math.floor(math.log(v) / _LOG_R)
        self.bins[k] = self.bins.get(k, 0) + 1

    def quantile(self, q: float) -> float | None:
        """Nearest-rank quantile (q in 0..1), from the bins, kept in [min, max]."""
        if not self.n:
            return None
        rank = max(1, math.ceil(q * self.n))
        if rank <= self.zeros:
            return 0.0
        if rank >= self.n:
            return self.hi
        seen = self.zeros
        for k in sorted(self.bins):
            seen += self.bins[k]
            if seen >= rank:
                return min(max(math.exp((k + 0.5) * _LOG_R), self.lo), self.hi)
        return self.hi

    def merge(self, other: "_Hist") -> None:
        self.n += other.n
        self.zeros += other.zeros
        for k, c in other.bins.items():
            self.bins[k] = self.bins.get(k, 0) + c
        self.lo = min(self.lo, other.lo)
        self.hi = max(self.hi, other.hi)


class PerfWindow:
    """Everything measured since the last report."""

    def __init__(self, started: float | None = None) -> None:
        self.started = time.monotonic() if started is None else started
        self.samples = 0
        self.hists: dict[str, _Hist] = {m: _Hist() for m in METRICS}
        self.over: dict[str, int] = {k: 0 for k in OVER}
        # The RunLog's counts a send took with it (take_window) — handed back
        # with the window when the send fails.
        self.runs: dict[str, Any] | None = None

    def add(self, metric: str, v: float) -> None:
        h = self.hists.get(metric)
        if h is not None:
            h.add(v)

    def hours(self, now: float | None = None) -> float:
        now = time.monotonic() if now is None else now
        return max(0.0, now - self.started) / 3600.0

    def merge(self, other: "PerfWindow") -> None:
        """A send that failed: its window goes back under this one."""
        self.started = min(self.started, other.started)
        self.samples += other.samples
        for m, h in other.hists.items():
            self.hists.setdefault(m, _Hist()).merge(h)
        for k, c in other.over.items():
            self.over[k] = self.over.get(k, 0) + c


# ── the window ───────────────────────────────────────────────────────────────

def window(engine: Any) -> PerfWindow:
    dom = engine.data.setdefault(DOMAIN, {})
    w = dom.get(_DATA_WINDOW)
    if not isinstance(w, PerfWindow):
        w = dom[_DATA_WINDOW] = PerfWindow()
    return w


def _settling(engine: Any) -> bool:
    """Home Assistant is still starting, or has run for under STARTUP_GRACE_S.

    Set by the sampler that started with Home Assistant (math.inf until it is
    running, then the grace's end) and kept in hass.data, so a reload in the
    first minutes does not start sampling mid start-up.
    """
    dom = engine.data.get(DOMAIN, {})
    until = dom.get(_DATA_SETTLE)
    if until is None:
        return False
    if until == math.inf:
        if not getattr(engine, "is_running", True):
            return True
        until = dom[_DATA_SETTLE] = engine.loop.time() + STARTUP_GRACE_S
    if engine.loop.time() < until:
        return True
    dom.pop(_DATA_SETTLE, None)
    return False


def record_duration(engine: Any, metric: str, ms: float) -> None:
    """One snapshot build ("snap") or presence poll ("cycle") took `ms`.

    Called on the event loop from the code being timed: a dict lookup when
    the report is off, one bin increment when it is on. Not during the
    start-up grace. Never raises.
    """
    try:
        if enabled(engine) and not _settling(engine):
            window(engine).add(metric, ms)
    except Exception:
        _quiet_error("perf_sampler:record_duration")
        pass
