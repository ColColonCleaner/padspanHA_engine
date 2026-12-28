# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Tests for TracebackStore: the history is the rows of the table `traceback_frames` of the engine's database.

The cases from the legacy file tests/test_traceback_store.py keep their rules, and each one that read a daily
segment file reads the rows of that day's segment. The store runs on a real database file under `tmp_path`, so each
read runs in a worker thread on its own read-only connection. The cases after the legacy ones are new: a second
store object on the same file, the retention by days, a read of more rows than one page, a read while frames wait,
the rows that the import of the legacy segment files wrote, a database in memory, and the engine's start and stop.

One legacy case has no form here: `test_legacy_store_migrates_once`, the move of the older single store
`padspan_ha.traceback` into the segment files at a start. The plan file's decision D8 carries no older repair into
the rebuild (CONVERSION_PLAN.md, section 11): the importer takes the segment files, which the last legacy build
writes, and a home on an older version starts that build once.

Every frame here is made up.
"""

from __future__ import annotations

import calendar
import json
import sqlite3
import time
from typing import Any

import pytest

from padspan_engine import traceback_store as tb_mod
from padspan_engine.const import DATA_TRACEBACK, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.storage import db, folders
from padspan_engine.traceback_store import TracebackStore


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    connection.close()


def _make_store(database, tmp_path) -> TracebackStore:
    return TracebackStore(Engine(database=database, data_dir=tmp_path / "data"))


def _rows(database) -> list[tuple[str, int, float, str]]:
    return database.execute("SELECT segment, ord, ts, doc FROM traceback_frames ORDER BY segment, ord").fetchall()


def _obj(key: str = "ble:AA:BB", room: str = "Office") -> dict[str, Any]:
    return {"key": key, "room": room, "identified": True, "rssi": -60}


def test_a_recorded_frame_holds_a_place_in_metres_and_no_fraction_and_no_map(database, tmp_path) -> None:
    """Replaying yesterday must not depend on where a photo hangs today.

    History used to store the k-NN answer in whichever map's fraction space
    it came from, plus that map's id — so re-placing the photo silently moved
    the past. Metres mean the same thing on every future startup.
    """
    tb = _make_store(database, tmp_path)
    on_a_photo = {"x_frac": 0.25, "y_frac": 0.75, "knn_x_frac": 0.25, "knn_y_frac": 0.75, "map_id": "plan_1", "knn_map_id": "plan_1"}
    tb.record_frame([{**_obj(key="ble:PHONE", room="Den"), **on_a_photo, "x_m": 1.23456, "y_m": 2.0, "floor_id": "main"},
                     {**_obj(key="ble:KEYS", room="Hall"), **on_a_photo}])
    assert tb.frames[-1]["o"] == [{"k": "ble:PHONE", "r": "Den", "x_m": 1.235, "y_m": 2.0, "f": "main", "rssi": -60},
                                  {"k": "ble:KEYS", "r": "Hall", "rssi": -60}]


async def test_a_replay_counts_and_gives_the_same_frames_of_the_last_week_while_the_clock_moves(database, tmp_path, monkeypatch) -> None:
    """The count and the sample use one retention floor. A frame older than the week is in neither of them, and a
    frame that crosses the floor between the two passes is in both of them."""
    tb = _make_store(database, tmp_path)
    base = time.time() - tb_mod.MAX_AGE_S + 5
    _seed(tb, 1, base - 60)
    ts = _seed(tb, 10, base)
    real = time.time
    calls = {"n": 0}

    def clock():
        calls["n"] += 1
        return real() + 10 * max(0, calls["n"] - 2)      # every later read of the clock is 10 s on
    monkeypatch.setattr(tb_mod.time, "time", clock)
    got, n = await tb.async_get_frames(start_ts=base - 100, end_ts=ts[-1], max_frames=100, with_count=True)
    assert [f["ts"] for f in got] == ts and n == len(ts)


async def test_flush_appends_only_pending(database, tmp_path, monkeypatch) -> None:
    tb = _make_store(database, tmp_path)
    await tb.async_load()

    monkeypatch.setattr(tb_mod, "MIN_FRAME_INTERVAL_S", 0)
    tb.record_frame([_obj()])
    await tb.async_flush()

    first = _rows(database)
    assert len(first) == 1
    assert not tb._pending

    tb._last_frame_ts = 0  # bypass min frame gap
    tb.record_frame([_obj(room="Kitchen")])
    await tb.async_flush()

    # Second flush appended one row; the first row was not rewritten.
    rows = _rows(database)
    assert len(rows) == 2
    assert rows[0] == first[0]
    assert json.loads(rows[0][3])["o"][0]["r"] == "Office"
    assert json.loads(rows[1][3])["o"][0]["r"] == "Kitchen"


async def test_reload_from_segments(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    await tb.async_load()
    tb.record_frame([_obj()])
    await tb.async_flush()

    tb2 = _make_store(database, tmp_path)
    await tb2.async_load()
    assert len(tb2.frames) == 1
    assert tb2.frames[0]["o"][0]["r"] == "Office"


async def test_torn_segment_line_is_skipped(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    await tb.async_load()
    tb.record_frame([_obj()])
    await tb.async_flush()

    # A row whose text is no JSON, with a time inside the window, so the parse is what leaves it out. The window ends
    # at the time of the load, so the row's time is before the good frame's time.
    (segment, place, ts, _doc), = _rows(database)
    with database:
        database.execute("INSERT INTO traceback_frames (segment, ord, ts, doc) VALUES (?, ?, ?, ?)",
                         (segment, place + 1, ts - 1, '{"ts": %r, "o": [{"k"' % (ts - 1)))

    tb2 = _make_store(database, tmp_path)
    await tb2.async_load()
    assert tb2.frames == tb.frames and len(tb2.frames) == 1  # torn row ignored, good frame kept


def _add_rows_that_hold_no_frame(tb, database, ts: float) -> None:
    """Two rows at one time: a text that is no JSON and names the object of `_seed`, and a JSON text that is a list."""
    segment = tb._seg_name(ts)
    (place,), = database.execute("SELECT COALESCE(MAX(ord), -1) + 1 FROM traceback_frames WHERE segment = ?", (segment,))
    with database:
        database.executemany("INSERT INTO traceback_frames (segment, ord, ts, doc) VALUES (?, ?, ?, ?)",
                             [(segment, place, ts, '{"ts":%r,"o":[{"k":"ble:AA:BB"' % ts), (segment, place + 1, ts, "[]")])


async def test_a_replay_leaves_out_a_row_that_holds_no_frame_and_gives_the_good_ones(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    ts = _seed(tb, 3, time.time() - 600)
    _add_rows_that_hold_no_frame(tb, database, ts[1])
    assert [f["ts"] for f in await tb.async_get_frames(start_ts=ts[0], end_ts=ts[-1])] == ts
    one_object = await tb.async_get_frames(start_ts=ts[0], end_ts=ts[-1], obj_key="ble:AA:BB")
    assert [f["ts"] for f in one_object] == ts


async def test_the_object_list_and_the_range_leave_out_a_row_that_holds_no_frame(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    ts = _seed(tb, 3, time.time() - 600)
    _add_rows_that_hold_no_frame(tb, database, ts[1])
    assert await tb.async_get_object_keys() == [{"key": "ble:AA:BB", "name": "ble:AA:BB", "kind": ""}]
    assert await tb.async_get_time_range() == {"start": ts[0], "end": ts[-1], "count": 3}


async def test_old_segment_files_are_deleted(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    await tb.async_load()

    old_ts = time.time() - tb_mod.MAX_AGE_S - 2 * 86400
    old_segment = tb._seg_name(old_ts)
    with database:
        database.execute("INSERT INTO traceback_frames (segment, ord, ts, doc) VALUES (?, 0, ?, ?)",
                         (old_segment, old_ts, json.dumps({"ts": old_ts, "o": []})))

    await tb.async_flush()
    assert database.execute("SELECT COUNT(*) FROM traceback_frames WHERE segment = ?", (old_segment,)).fetchone() == (0,)


async def test_maybe_save_respects_interval(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    await tb.async_load()
    tb.record_frame([_obj()])

    # _last_save_ts was just set by async_load — within SAVE_INTERVAL_S.
    await tb.async_maybe_save()
    assert tb._pending  # nothing flushed yet
    assert _rows(database) == []

    tb._last_save_ts = time.time() - tb_mod.SAVE_INTERVAL_S - 1
    await tb.async_maybe_save()
    assert not tb._pending
    assert _rows(database)


def _seed(tb, n: int, base: float, key: str = "ble:AA:BB") -> list[float]:
    """n frames 10 s apart from base, written to the table."""
    frames = [{"ts": base + i * 10.0, "o": [{"k": key, "r": "Office"}]} for i in range(n)]
    tb._append_sync(frames)
    return [f["ts"] for f in frames]


async def test_a_long_range_is_downsampled_across_the_whole_window_not_cut_short(database, tmp_path) -> None:
    """get_frames stopped collecting at max_frames, so a 7-day range replayed
    only its oldest ~9 hours (review 2026-09-23, found through Traceback's
    Full house activity). It must sample the whole window evenly."""
    tb = _make_store(database, tmp_path)
    ts = _seed(tb, 10_000, time.time() - 200_000)
    got = await tb.async_get_frames(start_ts=ts[0], end_ts=ts[-1], max_frames=100)
    assert len(got) == 100
    assert got[0]["ts"] == ts[0]
    assert got[-1]["ts"] == ts[-1]         # the window's last frame is kept


async def test_get_frames_reports_how_many_the_window_held(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    ts = _seed(tb, 1000, time.time() - 20_000)
    frames, matched = await tb.async_get_frames(start_ts=ts[0], end_ts=ts[-1], max_frames=100, with_count=True)
    assert len(frames) == 100 and matched == 1000
    frames, matched = await tb.async_get_frames(start_ts=ts[0], end_ts=ts[10], max_frames=100, with_count=True)
    assert matched == len(frames) == 11


# ── The week lives in the database, not in memory ────────────────────────────
# A week of frames read back into Python was ~1 KB per tracked object per
# frame: ~600 MB for ten devices at home. Since 0.38.112 every install records
# around the clock, so every install filled it.

async def test_memory_holds_only_the_recent_window(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    ts = _seed(tb, 5000, time.time() - 50_000)
    await tb.async_load()
    assert all(f["ts"] > time.time() - tb_mod.MEM_WINDOW_S for f in tb.frames)
    assert len(tb.frames) < 100
    frames, matched = await tb.async_get_frames(start_ts=ts[0], end_ts=ts[-1], max_frames=6000, with_count=True)
    assert matched == 5000 and len(frames) == 5000


async def test_one_object_and_unflushed_frames_counted_once(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    base = time.time() - 1000
    _seed(tb, 20, base, key="ble:ONE")
    _seed(tb, 20, base + 5, key="ble:TWO")
    await tb.async_load()
    tb.record_frame([_obj(key="ble:ONE")])
    got, n = await tb.async_get_frames(start_ts=base, end_ts=time.time() + 1, obj_key="ble:ONE", with_count=True)
    assert n == 21 and all(o["k"] == "ble:ONE" for f in got for o in f["o"])
    await tb.async_flush()
    _got, n2 = await tb.async_get_frames(start_ts=base, end_ts=time.time() + 1, obj_key="ble:ONE", with_count=True)
    assert n2 == 21


async def test_a_restore_joins_the_history_instead_of_erasing_since(database, tmp_path) -> None:
    """Restoring a backup replaced the history, so every movement recorded
    after the backup was gone."""
    tb = _make_store(database, tmp_path)
    now = time.time()
    _seed(tb, 3, now - 3000, key="ble:SINCE")
    await tb.async_load()
    backup = [{"ts": now - 90_000 + i, "o": [{"k": "ble:OLD", "r": "Garage"}]} for i in range(2)]
    await tb.async_merge(backup)
    got = await tb.async_get_frames(start_ts=now - 100_000, end_ts=now)
    assert [o["k"] for f in got for o in f["o"]] == ["ble:OLD", "ble:OLD", "ble:SINCE", "ble:SINCE", "ble:SINCE"]
    await tb.async_merge(backup)          # restoring twice adds nothing
    assert len(await tb.async_get_frames(start_ts=now - 100_000, end_ts=now)) == 5


async def test_a_backup_carries_the_last_day(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    now = time.time()
    _seed(tb, 2, now - 3 * 86400)
    _seed(tb, 2, now - 3600)
    await tb.async_load()
    out = await tb.async_export()
    assert len(out) == 2 and all(f["ts"] > now - 86400 for f in out)


async def test_object_list_and_range_come_from_the_files(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    now = time.time()
    _seed(tb, 3, now - 5 * 86400, key="ble:OLDER")
    _seed(tb, 3, now - 600, key="ble:NEWER")
    await tb.async_load()
    keys = [o["key"] for o in await tb.async_get_object_keys()]
    assert keys == ["ble:NEWER", "ble:OLDER"]
    rng = await tb.async_get_time_range()
    assert rng["count"] == 6 and abs(rng["start"] - (now - 5 * 86400)) < 1
    tb.record_frame([_obj(key="ble:LIVE")])
    assert (await tb.async_get_object_keys())[0]["key"] == "ble:LIVE"
    assert (await tb.async_get_time_range())["count"] == 7


async def test_insights_stream_matches_the_in_memory_answer(database, tmp_path) -> None:
    from padspan_engine.dwell_analytics import compute_dwell_stats
    tb = _make_store(database, tmp_path)
    now = time.time()
    frames = [{"ts": now - 7200 + i * 10.0, "o": [{"k": "ble:A", "r": "Office" if i < 300 else "Kitchen"}]}
              for i in range(600)]
    tb._append_sync(frames)
    await tb.async_load()
    assert await tb.async_dwell(now - 86400, now, "UTC") == compute_dwell_stats(frames, tz_name="UTC")


async def test_range_end_is_the_newest_frame_on_disk_with_nobody_home_now(database, tmp_path) -> None:
    """Memory holds ten minutes; with nobody home in them the end fell back to
    the start and a filtered replay's auto-expand searched [start, start]."""
    tb = _make_store(database, tmp_path)
    ts = _seed(tb, 50, time.time() - 7200)
    await tb.async_load()
    assert tb.frames == []
    rng = await tb.async_get_time_range()
    assert rng["end"] == ts[-1] and rng["start"] == ts[0]


async def test_the_poll_does_not_wait_behind_a_reader(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    await tb.async_load()
    tb.record_frame([_obj()])
    tb._last_save_ts = 0
    async with tb._io_lock:          # a replay or Insights reading the rows
        await tb.async_maybe_save()
    assert tb._pending, "the poll flushed (it would have waited) while a reader held the rows"


async def test_a_thinned_replay_keeps_its_newest_frame_when_the_clock_moves(database, tmp_path, monkeypatch) -> None:
    """Each pass took its own "now" for the retention floor, so a frame
    crossing it between the passes shifted every kept index by one and the
    newest frame was lost."""
    tb = _make_store(database, tmp_path)
    base = time.time() - tb_mod.MAX_AGE_S + 5
    ts = _seed(tb, 10, base)
    real = time.time
    calls = {"n": 0}

    def clock():
        calls["n"] += 1
        return real() + 10 * max(0, calls["n"] - 2)      # every later read of the clock is 10 s on
    monkeypatch.setattr(tb_mod.time, "time", clock)
    got, n = await tb.async_get_frames(start_ts=base - 100, end_ts=ts[-1], max_frames=5, with_count=True)
    assert got[-1]["ts"] == ts[-1]


def test_a_pinned_beacon_is_not_recorded(database, tmp_path) -> None:
    """A fixed reference sat in its room every frame and counted towards
    every hour's occupancy in Insights and Busy Times."""
    tb = _make_store(database, tmp_path)
    tb.record_frame([{**_obj(key="ble:BEACON"), "_pinned": True}, _obj(key="ble:PHONE")])
    assert [o["k"] for o in tb.frames[-1]["o"]] == ["ble:PHONE"]


def test_a_device_followed_by_its_key_is_recorded(database, tmp_path) -> None:
    """followed_addrs is uppercase; an object key is lowercase ("irk:...")."""
    tb = _make_store(database, tmp_path)
    tb.record_frame([{"key": "irk:abc", "room": "Office"}], followed_set={"IRK:ABC"})
    assert tb.frames and tb.frames[-1]["o"][0]["k"] == "irk:abc"


# ── The engine's form: the database file, its pages and its import ───────────

async def test_a_flushed_frame_is_read_by_a_new_store_on_a_new_connection_to_the_same_file(database, tmp_path) -> None:
    tb = _make_store(database, tmp_path)
    await tb.async_load()
    tb.record_frame([_obj(key="ble:KEPT", room="Hall")])
    await tb.async_flush()
    other = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    try:
        tb2 = TracebackStore(Engine(database=other, data_dir=tmp_path / "data"))
        await tb2.async_load()
        assert [o["k"] for f in tb2.frames for o in f["o"]] == ["ble:KEPT"]
        got, n = await tb2.async_get_frames(start_ts=time.time() - 60, end_ts=time.time() + 1, with_count=True)
        assert n == 1 and got[0]["o"][0]["r"] == "Hall"
        assert (await tb2.async_get_time_range())["count"] == 1
    finally:
        other.close()


async def test_a_day_goes_only_when_it_ended_more_than_a_week_ago(database, tmp_path) -> None:
    """The legacy rule removed a whole daily file when its day ended before the cutoff. A frame older than the
    cutoff stays while the rest of its day is newer than the cutoff, and the counts hold it as they did."""
    tb = _make_store(database, tmp_path)
    cutoff = time.time() - tb_mod.MAX_AGE_S
    day_of_cutoff = calendar.timegm(time.gmtime(cutoff)[:3] + (0, 0, 0))
    assert day_of_cutoff <= cutoff
    gone = day_of_cutoff - 3600                 # in the day before: that day ended an hour before the cutoff
    kept = day_of_cutoff                        # older than the cutoff, in a day that ends after it
    tb._append_sync([{"ts": gone, "o": [{"k": "ble:GONE", "r": "Hall"}]},
                     {"ts": kept, "o": [{"k": "ble:KEPT", "r": "Hall"}]}])
    await tb.async_flush()
    assert [row[0] for row in _rows(database)] == [tb._seg_name(kept)]
    assert (await tb.async_get_time_range())["count"] == 1
    assert await tb.async_recorded_before(time.time()) is True


async def test_a_window_of_more_rows_than_one_page_is_read_whole_and_in_order(database, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(tb_mod, "PAGE_ROWS", 7)
    tb = _make_store(database, tmp_path)
    ts = _seed(tb, 50, time.time() - 3000)
    frames, n = await tb.async_get_frames(start_ts=ts[0], end_ts=ts[-1], max_frames=4000, with_count=True)
    assert n == 50 and [f["ts"] for f in frames] == ts
    thinned = await tb.async_get_frames(start_ts=ts[0], end_ts=ts[-1], max_frames=5)
    assert [f["ts"] for f in thinned] == [ts[0], ts[12], ts[24], ts[37], ts[49]]
    assert len(await tb.async_export(window_s=3600)) == 50
    assert (await tb.async_get_time_range())["count"] == 50


async def test_a_restored_frame_at_a_time_the_day_holds_leaves_the_held_frame_and_the_day_stays_in_time_order(database, tmp_path) -> None:
    """The legacy rewrite of a day merged by timestamp: a line that the day already held won, and the file came out
    in time order. The engine rewrites that day's rows in one transaction with the same result."""
    tb = _make_store(database, tmp_path)
    now = time.time()
    held = [{"ts": now - 300 + 60 * i, "o": [{"k": "ble:HELD", "r": "Office"}]} for i in range(3)]
    tb._append_sync(held)
    restored = [{"ts": held[1]["ts"], "o": [{"k": "ble:RESTORED", "r": "Garage"}]},
                {"ts": held[0]["ts"] - 30, "o": [{"k": "ble:EARLIER", "r": "Hall"}]}]
    await tb.async_merge(restored)
    got = await tb.async_get_frames(start_ts=now - 400, end_ts=now)
    assert [o["k"] for f in got for o in f["o"]] == ["ble:EARLIER", "ble:HELD", "ble:HELD", "ble:HELD"]
    rows = [row for row in _rows(database) if row[0] == tb._seg_name(held[1]["ts"])]
    assert [row[1] for row in rows] == list(range(len(rows)))
    assert [row[2] for row in rows] == sorted(row[2] for row in rows)


async def test_a_read_while_frames_wait_gives_them(database, tmp_path) -> None:
    from padspan_engine.dwell_analytics import compute_dwell_stats
    tb = _make_store(database, tmp_path)
    base = time.time() - 600
    saved = [{"ts": base + i * 10.0, "o": [{"k": "ble:SAVED", "r": "Office"}]} for i in range(3)]
    tb._append_sync(saved)
    await tb.async_load()
    tb.record_frame([_obj(key="ble:WAITING")])
    (waiting,) = tb._pending
    frames, n = await tb.async_get_frames(start_ts=base, end_ts=time.time() + 1, with_count=True)
    assert n == 4 and frames == [*saved, waiting]
    assert await tb.async_export() == [*saved, waiting]
    assert await tb.async_dwell(base - 1, time.time() + 1, "UTC") == compute_dwell_stats([*saved, waiting], tz_name="UTC")
    assert tb._pending == [waiting] and len(_rows(database)) == 3      # the reads wrote nothing


async def test_frames_that_the_import_of_a_segment_file_wrote_are_read_with_the_legacy_answers(database, tmp_path) -> None:
    """A legacy daily file, imported by storage/folders.py: the store gives its frames in line order, its count,
    its first and last time and its objects, as the legacy store read them from the file. A torn line is left out
    by the import, and the legacy reader left it out too."""
    tb = _make_store(database, tmp_path)
    now = time.time()
    frames = [{"ts": now - 900 + 60 * i, "o": [{"k": "02:00:00:5A:5A:0%d" % (1 + i % 2), "r": "Hall", "n": "Tag %d" % (1 + i % 2)}]}
              for i in range(6)]
    by_day: dict[str, list[str]] = {}
    for f in frames:
        # The legacy store wrote each line with "ts" first and no spaces (_dump), and a replay of one object finds
        # its lines by that text.
        by_day.setdefault(tb._seg_name(f["ts"]), []).append(json.dumps(f, separators=(",", ":")))
    storage = tmp_path / "config" / ".storage" / folders.TRACEBACK_FOLDER
    storage.mkdir(parents=True)
    for day, lines in by_day.items():
        (storage / f"{day}.jsonl").write_text("\n".join(lines) + '\n{"ts": 1, "o": [{"k"\n', encoding="utf-8")
    outcomes = folders.import_traceback_segments(database, storage.parent)
    assert [o.action for o in outcomes] == ["imported"] * len(by_day)

    await tb.async_load()
    got, n = await tb.async_get_frames(start_ts=now - 1000, end_ts=now, with_count=True)
    assert n == 6 and got == frames
    assert await tb.async_export() == frames
    assert await tb.async_get_time_range() == {"start": frames[0]["ts"], "end": frames[-1]["ts"], "count": 6}
    assert await tb.async_get_object_keys() == [
        {"key": "02:00:00:5A:5A:02", "name": "Tag 2", "kind": ""}, {"key": "02:00:00:5A:5A:01", "name": "Tag 1", "kind": ""}]
    only = await tb.async_get_frames(start_ts=now - 1000, end_ts=now, obj_key="02:00:00:5A:5A:01")
    assert [f["ts"] for f in only] == [f["ts"] for f in frames[0::2]]
    # A new frame of the same day goes after the imported rows of that day.
    tb.record_frame([_obj(key="ble:NEW")])
    await tb.async_flush()
    last = database.execute("SELECT segment, ord FROM traceback_frames ORDER BY segment DESC, ord DESC LIMIT 1").fetchone()
    assert last[0] == tb._seg_name(time.time())
    assert last[1] == len(by_day.get(last[0], []))


async def test_a_read_of_a_database_file_runs_off_the_loop_on_a_read_only_connection(database, tmp_path, monkeypatch) -> None:
    import threading
    opened: list[tuple[int, sqlite3.Connection]] = []
    real = tb_mod._open_reader

    def _recording(path):
        conn = real(path)
        opened.append((threading.get_ident(), conn))
        return conn
    monkeypatch.setattr(tb_mod, "_open_reader", _recording)
    tb = _make_store(database, tmp_path)
    ts = _seed(tb, 3, time.time() - 60)
    assert [f["ts"] for f in await tb.async_get_frames(start_ts=ts[0], end_ts=ts[-1])] == ts
    ((thread, conn),) = opened
    assert thread != threading.get_ident()
    with pytest.raises(sqlite3.ProgrammingError):         # the job closed its connection
        conn.execute("SELECT 1")
    reader = real(tmp_path / "data" / db.DATABASE_NAME)
    try:
        with pytest.raises(sqlite3.OperationalError):     # read-only
            reader.execute("DELETE FROM traceback_frames")
    finally:
        reader.close()


async def test_a_database_in_memory_is_read_on_the_engines_connection(tmp_path) -> None:
    memory = sqlite3.connect(":memory:")
    memory.executescript(db.FOLDER_DDL)
    try:
        tb = TracebackStore(Engine(database=memory, data_dir=tmp_path / "replay"))
        assert tb._database_file() is None
        ts = _seed(tb, 12, time.time() - 600)
        await tb.async_load()
        frames, n = await tb.async_get_frames(start_ts=ts[0], end_ts=ts[-1], with_count=True)
        assert n == 12 and [f["ts"] for f in frames] == ts
        assert (await tb.async_get_time_range())["count"] == 12
    finally:
        memory.close()


async def test_the_engines_start_makes_the_store_and_its_stop_flushes_it(database, tmp_path) -> None:
    from padspan_engine import start as engine_start
    assert (DATA_TRACEBACK, engine_start._traceback) in engine_start.STORES
    engine = Engine(database=database, data_dir=tmp_path / "data")
    store = await engine_start._traceback(engine)
    assert isinstance(store, TracebackStore) and store.engine is engine
    engine.data[DOMAIN] = {DATA_TRACEBACK: store}
    store.record_frame([_obj(key="ble:AT_STOP")])
    assert _rows(database) == []
    await engine_start.stop(engine)
    assert [json.loads(row[3])["o"][0]["k"] for row in _rows(database)] == ["ble:AT_STOP"]
