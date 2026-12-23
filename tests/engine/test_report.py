# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's side of the opt-in usage report: its switch, a count and a duration (report.py, perf_sampler.py)."""
from __future__ import annotations

import asyncio
import math
from types import SimpleNamespace

import pytest

from padspan_engine import perf_sampler, report
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.storage import db


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    connection.close()


def _report(engine: Engine, on: bool) -> None:
    engine.data.setdefault(DOMAIN, {})[DATA_SETTINGS] = SimpleNamespace(data={"telemetry_enabled": on})


def test_nothing_is_counted_and_nothing_is_timed_while_the_report_is_off(engine) -> None:
    assert report.enabled(engine) is False                       # no settings yet
    _report(engine, False)
    assert report.bump(engine, "poll_skipped_busy") is False and engine.counts == {}
    perf_sampler.record_duration(engine, "cycle", 12.0)
    assert perf_sampler._DATA_WINDOW not in engine.data[DOMAIN]


def test_a_count_adds_up_and_a_duration_goes_into_its_metrics_histogram_while_the_report_is_on(engine) -> None:
    _report(engine, True)
    assert report.bump(engine, "stay_put:held", 3) is True and report.bump(engine, "stay_put:held") is True
    assert engine.counts == {"stay_put:held": 4}
    for ms in (10.0, 20.0, 30.0):
        perf_sampler.record_duration(engine, "cycle", ms)
    perf_sampler.record_duration(engine, "no such metric", 5.0)
    cycle = perf_sampler.window(engine).hists["cycle"]
    assert (cycle.n, cycle.lo, cycle.hi) == (3, 10.0, 30.0)
    assert cycle.quantile(0.5) == pytest.approx(20.0, rel=0.02)
    assert "no such metric" not in perf_sampler.window(engine).hists


def test_a_duration_is_left_out_during_the_start_up_grace(engine) -> None:
    _report(engine, True)

    async def run() -> tuple[int, int]:
        engine.data[DOMAIN][perf_sampler._DATA_SETTLE] = math.inf     # as the sampler sets it at its start
        perf_sampler.record_duration(engine, "snap", 40.0)
        during = perf_sampler.window(engine).hists["snap"].n
        engine.data[DOMAIN][perf_sampler._DATA_SETTLE] = engine.loop.time() - 1.0
        perf_sampler.record_duration(engine, "snap", 40.0)
        return during, perf_sampler.window(engine).hists["snap"].n

    assert asyncio.run(run()) == (0, 1)
    assert perf_sampler._DATA_SETTLE not in engine.data[DOMAIN]
