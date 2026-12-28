# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The Beacon improvement program's scores (robot_beacon_score.py, contracts §21.2.2).

- Wilson intervals and quantiles, written out (no numpy);
- PadSpan's published answer: from 40 s, fresh inputs only (age_s), never a
  repeat poll, cut to any length;
- the raw fingerprint from 5 s and its nearest-neighbour answer, which never
  leans on a survey record or one at the same spot;
- the quality gates and the tag check;
- the scoreboard: survey cells only, each cell's most recent scorable visit,
  rooms with too few cells, the mean of the rooms, the room core, EvAAL;
- results() in the shape both builders share (beacon_results.json), and the
  empty answer byte for byte;
- the owner's dwell tour scored the same way (skipped unless PADSPAN_P10_DATA is set).
"""

from __future__ import annotations

import copy

import pytest

from padspan_engine import robot_beacon_score as S
from tests.engine.test_robot_beacon_plan import public_functions, refuse_clocks_and_files


# ── numbers ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("k, n, lo, hi", [
    (0, 0, 0, 100), (1, 2, 9, 91), (3, 4, 30, 95), (4, 4, 51, 100), (6, 6, 61, 100), (0, 5, 0, 43),
    (5, 6, 44, 97), (4, 6, 30, 90), (3, 3, 44, 100), (1, 3, 6, 79), (4, 5, 38, 96),     # beacon_results.json
])
def test_wilson_in_whole_percents(k, n, lo, hi):
    assert S.wilson(k, n) == (lo, hi)


def test_quantiles_are_linear_between_order_statistics():
    assert S.quantile([], 0.5) is None
    assert S.quantile([3.0], 0.9) == 3.0
    assert S.quantile([4.0, 1.0, 3.0, 2.0], 0.5) == 2.5
    assert S.quantile([1.0, 2.0, 3.0, 4.0], 0.75) == pytest.approx(3.25)
    assert S.quantile([1.0, 2.0, 3.0, 4.0], 0.0) == 1.0 and S.quantile([1.0, 2.0, 3.0, 4.0], 1.0) == 4.0


# ── no clock and no file ─────────────────────────────────────────────────────

_ROOMS = {"Den": {"type": "poly", "floor_id": "main", "points_m": [[0, 0], [4, 0], [4, 4], [0, 4]]},
          "Hall": {"type": "circle", "floor_id": "main", "cx_m": 7.0, "cy_m": 2.0, "r_m": 2.0}}


def _record(n: int, kind: str, x: float, stream: str) -> dict:
    """A made-up reading in the den, with four receivers that hear the tag and with a position from PadSpan each 10 s."""
    return {"id": f"r{n}", "kind": kind, "outing": "o1", "stream": stream, "cell": f"main:{n}:2", "ts": 1_790_000_000.0 + n,
            "robot": {"settled": 1.0, "status0": "paused", "status1": "docked" if kind == "dock" else "paused"},
            "truth": {"x_m": x, "y_m": 1.25, "floor_id": "main", "room": "Den", "drift_m": 0.02 + n / 1000, "spread_m": 0.03,
                      "positions": 5, "frame": "ok", "dock_m": 0.1 if kind == "dock" else 2.5, "edge_m": 0.5},
            "readings": {"rx": {f"receiver_{r}": [[10.0, 9, -50.0 - 5 * r - n], [60.0, 9, -52.0 - 5 * r - n]] for r in range(4)}},
            "polls": [[10.0 * p, x + 1.0 / p, 1.25, "main", "Den", None, None, 1.0] for p in range(1, 10)],
            "versions": {"poll_s": 10.0}}


def _calls(records: list[dict], survey: list[dict]) -> dict:
    """One call or more of each public function of the scores."""
    data, outings, answers = S.split(records)
    pause, dock = data[0], data[-1]
    refs = S.refs_of(data, outings, answers, survey)
    manifest = {"rev": 3, "months": {"2026-10": {"bytes": 120}}}
    return {
        "wilson": lambda: S.wilson(3, 4),
        "quantile": lambda: S.quantile([4.0, 1.0, 3.0, 2.0], 0.5),
        "wobble_m": lambda: S.wobble_m(data),
        "still_m": lambda: [S.still_m(None), S.still_m(0.2)],
        "gates": lambda: [S.gates(r) for r in data],
        "tag_ok": lambda: S.tag_ok(pause, outings, answers),
        "scorable": lambda: [S.scorable(r, outings, answers) for r in data],
        "why_not": lambda: [S.why_not(r, outings, answers) for r in data],
        "split": lambda: S.split(records),
        "published": lambda: [S.published(pause), S.published(pause, 20)],
        "fingerprint": lambda: S.fingerprint(pause),
        "raw_answer": lambda: S.raw_answer(pause, refs, _ROOMS),
        "score": lambda: S.score(pause, S.published(pause)),
        "settle_s": lambda: S.settle_s(pause),
        "refs_of": lambda: S.refs_of(data, outings, answers, survey),
        "room_rw": lambda: S.room_rw(data, outings, answers, survey, "main"),
        "scoreboard": lambda: S.scoreboard(data, outings, answers, survey, "main", _ROOMS),
        "dock_ok": lambda: S.dock_ok(dock),
        "results": lambda: S.results(data, outings, answers, survey, "main", _ROOMS, (0.2, 0.2), manifest),
        "empty": lambda: S.empty("main", ["main", "upper"]),
        "edge_m": lambda: S.edge_m(_ROOMS, "Den", 1.0, 1.5),
    }


def test_each_function_of_the_scores_gives_its_result_with_no_clock_and_no_file_and_leaves_the_records(monkeypatch):
    """The scores measure only. A call with each clock and each file refused gives the result of a plain call, and no
    call changes a record."""
    records = [{"kind": "outing", "id": "o1", "robot_id": "1", "frame": "ok", "judged": 2},
               {"kind": "answer", "outing": "o1", "on": True, "ts": 1_790_000_100.0},
               *(_record(n, "pause", 0.75 + n / 2, "survey" if n < 3 else "probe") for n in range(6)),
               _record(6, "dock", 0.25, ""), _record(7, "dock", 0.25, "")]
    survey = [{"id": f"main:{n}:2", "x_m": 0.75 + n / 2, "y_m": 1.25, "room": "Den", "seq": n + 1} for n in range(3)]
    before = copy.deepcopy((records, survey, _ROOMS))
    calls = _calls(records, survey)
    assert set(calls) == public_functions(S)
    plain = {name: call() for name, call in calls.items()}
    assert plain["results"]["survey"] == {"total": 3, "visited": 3, "scored": 3} and plain["results"]["dock"]["n"] == 2
    assert plain["raw_answer"] and plain["room_rw"] and plain["wobble_m"], "each part of the scores has data"
    with monkeypatch.context() as patch:
        refuse_clocks_and_files(patch)
        refused = {name: call() for name, call in calls.items()}
    assert refused == plain
    assert (records, survey, _ROOMS) == before
