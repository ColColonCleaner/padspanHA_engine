# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Yesterday at home: the figures of the morning message are the frames Traceback replays for that day.

The case came from the legacy file tests/test_yesterday_home.py, where it built the store on a temporary folder. The
store is now TracebackStore of the engine package, on a database file under `tmp_path`. The other cases of that file
test the message, which the bridge sends, and they stay there. The house is a demo one (Alex, Sam), in
America/Vancouver.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from padspan_engine import traceback_store as TS
from padspan_engine.context import Engine
from padspan_engine.storage import db

TZ = ZoneInfo("America/Vancouver")
NOW = datetime(2026, 11, 24, 9, 0, tzinfo=TZ).timestamp()        # the morning after
DAY_START = datetime(2026, 11, 23, 0, 0, tzinfo=TZ).timestamp()
DAY_END = datetime(2026, 11, 24, 0, 0, tzinfo=TZ).timestamp()
SAM_WATCH = "02:00:00:5A:5A:02"


def at(h: int, m: int = 0, day: int = 23) -> float:
    return datetime(2026, 11, day, h, m, tzinfo=TZ).timestamp()


def _alex_room(ts: float) -> str | None:
    """Alex's phone: Bedroom, Kitchen at breakfast, out 08:10-17:40, then the Living room."""
    if at(7, 30) <= ts < at(8, 10):
        return "Kitchen"
    if at(8, 10) <= ts < at(17, 40):
        return None
    if at(17, 40) <= ts < at(23, 0):
        return "Living room"
    return "Bedroom"


def _sam_room(ts: float) -> str:
    return "Office" if at(9, 0) <= ts < at(17, 0) else "Bedroom"


def _frames() -> list[dict[str, Any]]:
    """A frame a minute from the evening before to the morning after, as
    TracebackStore records them (only who is in; one frame per poll)."""
    out = []
    ts = at(20, 0, day=22)
    while ts < NOW:
        o = []
        r = _alex_room(ts)
        if r:
            o.append({"k": "irk:alex", "r": r, "pid": "p_alex", "n": "Alex's phone"})
        o.append({"k": SAM_WATCH, "r": _sam_room(ts), "pid": "p_sam", "n": "Sam's watch"})
        out.append({"ts": ts, "o": o})
        ts += 60
    return out


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(time, "time", lambda: NOW)
    return NOW


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    connection.close()


async def test_the_figures_agree_with_what_traceback_replays_for_that_day(database, tmp_path, clock) -> None:
    """The message's comings and goings and its rooms are the frames
    Traceback's replay returns for the link's window."""
    tb = TS.TracebackStore(Engine(database=database, data_dir=tmp_path / "data"))
    tb._write_files_sync(_frames())
    summary = await tb.async_day_summary(DAY_START, DAY_END)
    frames, matched = await tb.async_get_frames(DAY_START, DAY_END, max_frames=4000, with_count=True)
    assert matched == len(frames)      # a day is never thinned
    # Traceback's window takes the frame at midnight itself; the day is up to it.
    frames = [f for f in frames if f["ts"] < DAY_END]
    assert len(frames) == summary["frames"]
    # Alex in Traceback's replay: the last frame before the gap and the first after it.
    alex = [f["ts"] for f in frames if any(o["k"] == "irk:alex" for o in f["o"])]
    gaps = [(a, b) for a, b in zip(alex, alex[1:]) if b - a > TS.COMING_GAP_S]
    assert len(gaps) == 1
    people = {p["name"]: p["events"] for p in summary["people"]}
    assert people == {"Alex's phone": [("left", gaps[0][0]), ("back", gaps[0][1])]}
    # One object's replay (Traceback filtered on Alex) says the same.
    only, _n = await tb.async_get_frames(DAY_START, DAY_END, obj_key="irk:alex", max_frames=4000, with_count=True)
    assert [f["ts"] for f in only if f["ts"] < DAY_END] == alex
    # Every room someone was in, in the replay, is occupied in the summary at that time, and only then.
    for f in frames:
        for o in f["o"]:
            assert any(s <= f["ts"] <= e for s, e in summary["occupied"][o["r"]]), (o, f["ts"])
    kitchen = [f["ts"] for f in frames if any(o["r"] == "Kitchen" for o in f["o"])]
    assert summary["occupied"]["Kitchen"] == [(min(kitchen), max(kitchen))]
    assert "Garage" not in summary["occupied"]
