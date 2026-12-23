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

import pytest
from padspan_engine import robot_beacon_score as S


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


def test_the_scores_read_no_clock_and_write_nothing():
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(S))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not names & {"time", "monotonic", "open", "hass", "async_add_executor_job", "datetime"}
