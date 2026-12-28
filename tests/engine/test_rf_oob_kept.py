# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The forest's out-of-bag accuracy is worked out in the executor and kept for the forest in use (Projects T0389).

The Calibration page's model command (calibration_compute_model) ran CalibrationStore._rf_oob_accuracy on Home
Assistant's event loop, once for each plan and once for the house: a block of 1.24s on the owner's house with the
learned positioning on. async_prepare_model now works the answers out in the executor, and compute_model finds them
kept. A training puts a new forest object in place, so an answer is kept for one object only.
"""

from __future__ import annotations

from types import SimpleNamespace

from padspan_engine.calibration_store import CalibrationStore
from padspan_engine.random_forest import RandomForestLocator
from tests.engine.test_rf_process import _points


def _forest(seed: int = 1) -> RandomForestLocator:
    rf = RandomForestLocator()
    rf.train(_points(120, seed), frozenset())
    return rf


def _store(rf, algo="rf", stale=False):
    jobs = []

    async def _exec(fn, *a):
        jobs.append(fn)
        return fn(*a)

    st = SimpleNamespace(_rf=rf, data={"points": _points(120)}, rf_stale=stale,
                         engine=SimpleNamespace(async_add_executor_job=_exec), jobs=jobs)
    st._active_algorithm = lambda: algo
    st._async_rf_oob = lambda mid: CalibrationStore._async_rf_oob(st, mid)
    return st


def test_the_kept_answer_is_the_computed_one_and_a_new_forest_computes_again(monkeypatch):
    st = _store(_forest())
    want = CalibrationStore._rf_oob_compute(st._rf, None)
    assert want and want["algorithm"] == "rf" and want["point_count"] > 50
    calls = []
    real = CalibrationStore._rf_oob_compute
    monkeypatch.setattr(CalibrationStore, "_rf_oob_compute", staticmethod(lambda rf, mid=None: (calls.append(mid), real(rf, mid))[1]))
    assert CalibrationStore._rf_oob_accuracy(st, None) == want
    assert CalibrationStore._rf_oob_accuracy(st, None) == want
    assert calls == [None]
    st._rf = _forest(2)
    CalibrationStore._rf_oob_accuracy(st, None)
    assert calls == [None, None]


async def test_the_model_s_preparation_works_the_forest_s_answers_out_in_the_executor(monkeypatch):
    st = _store(_forest())
    await CalibrationStore.async_prepare_model(st)
    assert st.jobs and all(fn is CalibrationStore._rf_oob_compute for fn in st.jobs)
    assert set(st._rf_oob_kept) == {"m", None}
    calls = []
    monkeypatch.setattr(CalibrationStore, "_rf_oob_compute", staticmethod(lambda rf, mid=None: calls.append(mid)))
    CalibrationStore._rf_oob_accuracy(st, "m")
    CalibrationStore._rf_oob_accuracy(st, None)
    assert calls == []          # compute_model, on the event loop next, finds both kept


async def test_an_out_of_date_forest_is_not_worked_out():
    st = _store(_forest(), stale=True)
    await CalibrationStore.async_prepare_model(st)
    assert st.jobs == [] and "_rf_oob_kept" not in vars(st)
