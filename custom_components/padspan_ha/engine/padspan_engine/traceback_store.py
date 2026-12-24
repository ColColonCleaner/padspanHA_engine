# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
from __future__ import annotations

"""
Persistent traceback store — 7 days of object position snapshots.

Every ~10 s the coordinator records a compact position record for each
tracked object (identified or followed).  The store keeps 7 days.

The rows of the engine's table `traceback_frames` ARE the history: one row for
each frame, `segment` the frame's UTC day (YYYYMMDD, the name of the legacy
daily segment file), `ord` its place in that day, `ts` its time and `doc` its
line of JSON (CONVERSION_PLAN.md, section 8). storage/folders.py imports the
legacy files `.storage/padspan_ha.traceback_segments/YYYYMMDD.jsonl` into the
same rows. New frames are appended every 30 s.  Memory holds only the last few
minutes: a full week read back into Python objects was about 1 KB per tracked
object per frame — some 600 MB for ten devices at home — and since 0.38.112
records with no panel open, every install filled it.  A replay, Insights and
the object list read the rows on demand, off the loop, streaming: a replay
counts the window's frames, then parses only the ones it keeps.

A write runs on the engine's own connection, `engine.database`, as the other
stores of the engine write. A long read runs in a worker thread on a read-only
connection of its own to the database's file, in pages of PAGE_ROWS rows by
the key (segment, ord), each page its own short read. A database with no file
(in memory, in a test or a replay) is read on `engine.database` itself.

Row `doc` format (one frame, "ts" first):
  {"ts": ..., "o": [{k, r, x_m, y_m, f, c, rssi, n, t, src, pid}]}
"""

import asyncio
import calendar
import json
import logging
import sqlite3
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Iterator

from .context import Engine

_LOGGER = logging.getLogger(__name__)

MAX_FRAMES = 60480          # 7 days at ~10 s interval (what a week holds)
MAX_AGE_S = 86400 * 7       # 7 days
SAVE_INTERVAL_S = 30         # flush to disk every 30 s
MIN_FRAME_INTERVAL_S = 8     # min gap between recorded frames
MEM_WINDOW_S = 600           # recent frames kept in memory (diagnostics)
BACKUP_WINDOW_S = 86400      # a backup carries the last day, not the week
PAGE_ROWS = 1000             # rows in one page of a read: each page is its own short read
_TS_PREFIX = '{"ts":'


def _line_ts(line: str) -> float | None:
    """A segment line's timestamp without parsing the whole frame."""
    if line.startswith(_TS_PREFIX):
        end = line.find(",", len(_TS_PREFIX))
        if end > 0:
            try:
                return float(line[len(_TS_PREFIX):end])
            except ValueError:
                pass
    try:
        f = json.loads(line)
    except ValueError:
        return None
    if isinstance(f, dict) and f.get("ts"):
        try:
            return float(f["ts"])
        except (TypeError, ValueError):
            return None
    return None


def _dump(frame: dict[str, Any]) -> str:
    # "ts" first, so _line_ts can read it from the line's start.
    out = {"ts": frame.get("ts"), **{k: v for k, v in frame.items() if k != "ts"}}
    return json.dumps(out, separators=(",", ":"))


def _open_reader(path: Path) -> sqlite3.Connection:
    """A read-only connection to the database's file, for one read in a worker thread. Each statement is its own
    transaction, so a page holds no transaction after its rows are fetched."""
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, isolation_level=None)


class TracebackStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.frames: list[dict[str, Any]] = []     # the last MEM_WINDOW_S only
        self._pending: list[dict[str, Any]] = []   # recorded but not yet in the table
        self._last_save_ts: float = 0
        self._last_frame_ts: float = 0
        # Held around every read and write of the table: a replay counting a
        # window while a flush appends to it would count frames twice. A
        # reader takes the pending frames as `extra` and then reads the rows,
        # so no flush may run between the two.
        self._io_lock = asyncio.Lock()
        # Object list and frame counts, built from the rows on first use
        # and kept up to date after (None = not built yet). The counts and
        # the first times are by segment (the day, YYYYMMDD).
        self._keys: OrderedDict[str, dict[str, Any]] | None = None
        self._file_counts: dict[str, int] = {}
        self._file_first: dict[str, float] = {}

    # ── rows ─────────────────────────────────────────────────────────────

    @staticmethod
    def _seg_name(ts: float) -> str:
        """The segment (UTC day, YYYYMMDD) of a frame's time: the stem of the legacy segment file's name."""
        return time.strftime("%Y%m%d", time.gmtime(ts))

    @staticmethod
    def _seg_day_start(segment: str) -> float | None:
        """UTC timestamp of the segment's day, or None if not a segment name."""
        try:
            return calendar.timegm(time.strptime(segment, "%Y%m%d"))
        except ValueError:
            return None

    def _database_file(self) -> Path | None:
        """The file of the engine's database, or None for a database in memory."""
        for _seq, name, file in self.engine.database.execute("PRAGMA database_list").fetchall():
            if name == "main":
                return Path(file) if file else None
        return None

    async def _async_read(self, func: Callable[..., Any], *args: Any) -> Any:
        """Runs `func(conn, *args)` for a read, and gives its result. With a database file, the read runs in a
        worker thread on a read-only connection that it opens and closes. A database in memory has no other
        connection, and its connection belongs to the loop's thread, so the read runs there on it."""
        path = self._database_file()
        if path is None:
            return func(self.engine.database, *args)

        def _job() -> Any:
            conn = _open_reader(path)
            try:
                return func(conn, *args)
            finally:
                conn.close()
        return await self.engine.async_add_executor_job(_job)

    def _segments(self, conn: sqlite3.Connection, start_ts: float = 0.0,
                  end_ts: float = float("inf")) -> list[str]:
        """Segments whose UTC day overlaps [start_ts, end_ts], oldest first. Each segment is one seek on the key,
        so the list reads no frame."""
        out = []
        segments: list[str] = []
        while (row := conn.execute("SELECT segment FROM traceback_frames WHERE segment > ? ORDER BY segment LIMIT 1",
                                   (segments[-1] if segments else "",)).fetchone()) is not None:
            segments.append(row[0])
        for segment in segments:
            day = self._seg_day_start(segment)
            if day is None or day + 86400 < start_ts or day > end_ts:
                continue
            out.append(segment)
        return out

    @staticmethod
    def _rows(conn: sqlite3.Connection, segment: str, start_ts: float | None = None,
              end_ts: float | None = None) -> Iterator[tuple[float | None, str]]:
        """The (ts, doc) of each row of one segment in its order, with a time in [start_ts, end_ts] when a bound is
        given. Pages of PAGE_ROWS rows by the key (segment, ord), each page its own short read."""
        where, bounds = "", []
        if start_ts is not None:
            where += " AND ts >= ?"
            bounds.append(start_ts)
        if end_ts is not None and end_ts != float("inf"):
            where += " AND ts <= ?"
            bounds.append(end_ts)
        after = -1
        while True:
            page = conn.execute(
                f"SELECT ord, ts, doc FROM traceback_frames WHERE segment = ? AND ord > ?{where} ORDER BY ord LIMIT ?",
                (segment, after, *bounds, PAGE_ROWS)).fetchall()
            for _ord, ts, doc in page:
                yield ts, doc
            if len(page) < PAGE_ROWS:
                return
            after = page[-1][0]

    def _iter_lines_sync(self, conn: sqlite3.Connection, start_ts: float, end_ts: float,
                         clamp: bool = True) -> Iterator[tuple[float, str]]:
        # A caller that reads twice clamps once and passes clamp=False
        # (_get_frames_sync), or each pass took its own "now".
        if clamp:
            start_ts = max(start_ts, time.time() - MAX_AGE_S)
        for segment in self._segments(conn, start_ts, end_ts):
            for ts, line in self._rows(conn, segment, start_ts, end_ts):
                if ts is None or ts < start_ts or ts > end_ts:
                    continue
                yield ts, line

    def _iter_frames_sync(self, conn: sqlite3.Connection, start_ts: float, end_ts: float,
                          extra: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
        """Every frame in the window, oldest first: the rows, then the
        recorded frames not yet written."""
        for _ts, line in self._iter_lines_sync(conn, start_ts, end_ts):
            try:
                f = json.loads(line)
            except ValueError:
                continue  # a row whose text is no JSON
            if isinstance(f, dict):
                yield f
        for f in extra:
            if start_ts <= f.get("ts", 0) <= end_ts:
                yield f

    def _read_segments_sync(self) -> list[dict[str, Any]]:
        """The whole week as frames, for tests; everything else streams."""
        return list(self._iter_frames_sync(self.engine.database, 0.0, float("inf"), []))

    def _append_sync(self, pending: list[dict[str, Any]]) -> None:
        """Appends frames to their day's segments in one transaction. A new row takes the next place in its day."""
        conn = self.engine.database
        by_file: dict[str, list[dict[str, Any]]] = {}
        for f in pending:
            by_file.setdefault(self._seg_name(f.get("ts") or time.time()), []).append(f)
        with conn:
            for name, fs in by_file.items():
                (place,) = conn.execute("SELECT COALESCE(MAX(ord), -1) + 1 FROM traceback_frames WHERE segment = ?",
                                        (name,)).fetchone()
                for f in fs:
                    line = _dump(f)
                    conn.execute("INSERT INTO traceback_frames (segment, ord, ts, doc) VALUES (?, ?, ?, ?)",
                                 (name, place, _line_ts(line), line))
                    place += 1
        for name, fs in by_file.items():
            self._file_counts[name] = self._file_counts.get(name, 0) + len(fs)
            self._file_first.setdefault(name, fs[0].get("ts") or 0.0)

    def _write_files_sync(self, frames: list[dict[str, Any]]) -> None:
        """Rewrite the days these frames fall on, merged with what each
        already holds (by timestamp), in time order. Each day's rows are
        rewritten in one transaction."""
        conn = self.engine.database
        by_file: dict[str, dict[float, str]] = {}
        for f in frames:
            ts = f.get("ts")
            if ts:
                by_file.setdefault(self._seg_name(ts), {})[float(ts)] = _dump(f)
        for name, incoming in by_file.items():
            with conn:
                merged: dict[float, str] = {}
                for ts, line in conn.execute("SELECT ts, doc FROM traceback_frames WHERE segment = ? ORDER BY ord",
                                             (name,)).fetchall():
                    if ts is not None:
                        merged[ts] = line
                for ts, line in incoming.items():
                    merged.setdefault(ts, line)
                conn.execute("DELETE FROM traceback_frames WHERE segment = ?", (name,))
                conn.executemany("INSERT INTO traceback_frames (segment, ord, ts, doc) VALUES (?, ?, ?, ?)",
                                 [(name, place, ts, merged[ts]) for place, ts in enumerate(sorted(merged))])

    def _delete_all_sync(self) -> None:
        with self.engine.database as conn:
            conn.execute("DELETE FROM traceback_frames")

    def _prune_segment_files_sync(self) -> None:
        conn = self.engine.database
        cutoff = time.time() - MAX_AGE_S
        old = [segment for segment in self._segments(conn)
               if (day := self._seg_day_start(segment)) is not None and day + 86400 < cutoff]
        if not old:
            return
        with conn:
            conn.executemany("DELETE FROM traceback_frames WHERE segment = ?", [(segment,) for segment in old])
        for segment in old:
            self._file_counts.pop(segment, None)
            self._file_first.pop(segment, None)

    def _build_index_sync(self, conn: sqlite3.Connection) -> None:
        """The object list and per-segment counts, from one pass over the rows."""
        keys: OrderedDict[str, dict[str, Any]] = OrderedDict()
        counts: dict[str, int] = {}
        first: dict[str, float] = {}
        for segment in self._segments(conn, time.time() - MAX_AGE_S):
            n = 0
            for _ts, line in self._rows(conn, segment):
                try:
                    f = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(f, dict) or not f.get("ts"):
                    continue
                n += 1
                first.setdefault(segment, float(f["ts"]))
                self._index_frame(keys, f)
            counts[segment] = n
        self._keys, self._file_counts, self._file_first = keys, counts, first

    @staticmethod
    def _index_frame(keys: OrderedDict[str, dict[str, Any]], f: dict[str, Any]) -> None:
        for o in f.get("o", []):
            k = o.get("k", "")
            if not k:
                continue
            keys[k] = {"key": k, "name": o.get("n", k), "kind": o.get("t", ""), "ts": f.get("ts", 0)}
            keys.move_to_end(k)

    # ── lifecycle ────────────────────────────────────────────────────────

    async def async_load(self) -> None:
        # The older single store padspan_ha.traceback is not read here: the
        # legacy build moves it into the segment files at its start, and the
        # engine imports those (CONVERSION_PLAN.md, section 8).
        now = time.time()
        async with self._io_lock:
            self.frames = await self._async_read(
                lambda conn: list(self._iter_frames_sync(conn, now - MEM_WINDOW_S, now, [])))
        self._last_save_ts = time.time()
        _LOGGER.debug("TracebackStore loaded: %d recent frames in memory", len(self.frames))

    def record_frame(self, objects: list[dict[str, Any]], followed_set: set[str] | None = None) -> None:
        """Record a position snapshot for identified/followed objects only.

        Called from the snapshot builder (~every 10 s).  Only records
        objects that are identified (labelled/known) or followed — matching
        what overview actually displays.  Raw unidentified BLE noise is excluded.
        """
        now = time.time()
        if now - self._last_frame_ts < MIN_FRAME_INTERVAL_S:
            return
        self._last_frame_ts = now

        _fset = followed_set or set()

        compact: list[dict[str, Any]] = []
        for o in objects:
            room = o.get("room")
            if not room or room in ("unknown", "not_home"):
                continue
            key = o.get("key") or o.get("address") or o.get("entity_id") or ""
            if not key:
                continue
            # A pinned beacon is a fixed reference, not something that moves:
            # recorded, it sat in its room every frame and counted towards
            # every hour's occupancy in Insights and Busy Times.
            if o.get("_pinned"):
                continue
            # Only record identified or followed objects (skip anonymous BLE noise)
            is_identified = o.get("identified") or o.get("user_label")
            is_followed = (str(key).upper() in _fset or str(o.get("address") or "").upper() in _fset
                           or str(o.get("entity_id") or "").upper() in _fset)
            if not is_identified and not is_followed:
                continue
            entry: dict[str, Any] = {
                "k": key,
                "r": room,
            }
            # Stable identity: include padspan_id if available
            pid = o.get("padspan_id")
            if pid:
                entry["pid"] = pid
            # Sub-room position, in metres. History used to be recorded in
            # whichever photo's fraction space the k-NN happened to answer in,
            # so replaying it meant resolving a map id and its transform —
            # and re-placing that photo silently moved the past. Metres are
            # the same yesterday as today.
            x_m = o.get("x_m")
            y_m = o.get("y_m")
            if x_m is not None and y_m is not None:
                entry["x_m"] = round(float(x_m), 3)
                entry["y_m"] = round(float(y_m), 3)
                fl = o.get("floor_id")
                if fl:
                    entry["f"] = str(fl)
            # Room confidence
            conf = o.get("room_confidence")
            if conf is not None:
                entry["c"] = round(float(conf), 2)
            # Optional enrichment (compact)
            rssi = o.get("rssi")
            if rssi is not None:
                entry["rssi"] = rssi
            label = o.get("best_name") or o.get("user_label") or o.get("name")
            if label and label != key:
                entry["n"] = label[:30]
            kind = o.get("kind")
            if kind:
                entry["t"] = kind  # type/kind
            # Best source scanner
            sources = o.get("sources") or []
            if sources:
                src = sources[0] if isinstance(sources[0], str) else (sources[0].get("source") if isinstance(sources[0], dict) else "")
                if src:
                    entry["src"] = src
            compact.append(entry)

        if not compact:
            return

        frame = {
            "ts": now,
            "o": compact,
        }
        self.frames.append(frame)
        self._pending.append(frame)
        if self._keys is not None:
            self._index_frame(self._keys, frame)
        self._prune()

    async def async_maybe_save(self) -> None:
        """Flush new frames to the table if enough time has elapsed. Not while a
        replay, Insights or the object list is reading the rows: the poll
        waited behind them (seconds on a Pi), delaying arrive/depart rules.
        Readers include the pending frames, so the next poll flushes."""
        if time.time() - self._last_save_ts < SAVE_INTERVAL_S or self._io_lock.locked():
            return
        await self.async_flush()

    async def async_flush(self) -> None:
        """Append pending frames to their daily segments and prune old days.

        Only the frames recorded since the last flush are written — the
        existing history is never rewritten.
        """
        self._prune()
        async with self._io_lock:
            pending, self._pending = self._pending, []
            if pending:
                self._append_sync(pending)
            self._prune_segment_files_sync()
        self._last_save_ts = time.time()

    async def async_replace(self, frames: Any) -> None:
        """Replace the whole history with these frames — a factory reset
        ([]). The rows of every day ARE the store: a reset that emptied
        only the old single file left every segment."""
        kept = self._valid(frames)
        async with self._io_lock:
            self._pending = []
            self._delete_all_sync()
            if kept:
                self._write_files_sync(kept)
            self._reset_index()
        self._reload_memory(kept, replace=True)

    async def async_merge(self, frames: Any) -> None:
        """A restore: the backup's frames join the history by timestamp.
        Replacing it erased every movement recorded since the backup."""
        kept = self._valid(frames)
        async with self._io_lock:
            pending, self._pending = self._pending, []
            if pending:
                self._append_sync(pending)
            if kept:
                self._write_files_sync(kept)
            self._prune_segment_files_sync()
            self._reset_index()
        self._reload_memory(kept, replace=False)

    async def async_export(self, window_s: float = BACKUP_WINDOW_S) -> list[dict[str, Any]]:
        """The frames a backup carries: the last day. A week was ~120 MB in
        every backup, and the backups file is read whole for every list."""
        now = time.time()
        async with self._io_lock:
            extra = list(self._pending)
            return await self._async_read(
                lambda conn: list(self._iter_frames_sync(conn, now - window_s, now, extra)))

    @staticmethod
    def _valid(frames: Any) -> list[dict[str, Any]]:
        if isinstance(frames, dict):
            frames = frames.get("frames")
        cutoff = time.time() - MAX_AGE_S
        return sorted((f for f in (frames or []) if isinstance(f, dict) and f.get("ts")
                       and f["ts"] > cutoff), key=lambda f: f["ts"])

    def _reset_index(self) -> None:
        self._keys = None
        self._file_counts, self._file_first = {}, {}

    def _reload_memory(self, frames: list[dict[str, Any]], replace: bool) -> None:
        cutoff = time.time() - MEM_WINDOW_S
        recent = [f for f in frames if f["ts"] > cutoff]
        if replace:
            self.frames = recent
        else:
            by_ts = {f["ts"]: f for f in self.frames + recent}
            self.frames = [by_ts[t] for t in sorted(by_ts)]

    # ── reads ────────────────────────────────────────────────────────────

    async def async_get_frames(
        self,
        start_ts: float | None = None,
        end_ts: float | None = None,
        obj_key: str | None = None,
        max_frames: int = 4000,
        with_count: bool = False,
    ) -> list[dict[str, Any]] | tuple[list[dict[str, Any]], int]:
        """Frames within the time window, optionally filtered to one object,
        evenly thinned to max_frames. with_count: also the number of frames
        the window held before thinning — how a replay tells a thinned list
        from a real absence."""
        now = time.time()
        start = now - 300 if start_ts is None else float(start_ts)
        end = now if end_ts is None else float(end_ts)
        async with self._io_lock:
            extra = list(self._pending)
            frames, n = await self._async_read(
                self._get_frames_sync, start, end, obj_key, max_frames, extra)
        return (frames, n) if with_count else frames

    def _get_frames_sync(self, conn: sqlite3.Connection, start: float, end: float, obj_key: str | None,
                         max_frames: int, extra: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
        needle = ('"k":' + json.dumps(obj_key, separators=(",", ":"))) if obj_key else None

        def _one(f: dict[str, Any]) -> dict[str, Any] | None:
            if not obj_key:
                return f
            objs = [o for o in f.get("o", []) if o.get("k") == obj_key]
            return {"ts": f.get("ts"), "o": objs} if objs else None

        # One retention floor for both passes: a frame crossing the cutoff
        # between them shifted every kept index by one, and a thinned 7-day
        # replay lost its newest frames.
        start = max(start, time.time() - MAX_AGE_S)
        extra = [f for f in extra if start <= f.get("ts", 0) <= end and _one(f) is not None]
        # Pass 1 counts; pass 2 parses only the frames kept. Downsampled
        # evenly, never cut short, so a replay spans the whole window (a
        # 7-day range once replayed only its oldest ~9 hours).
        n = sum(1 for _ts, line in self._iter_lines_sync(conn, start, end, clamp=False)
                if needle is None or needle in line) + len(extra)
        if n > max_frames:
            wanted = ({round(i * (n - 1) / (max_frames - 1)) for i in range(max_frames)}
                      if max_frames > 1 else {n - 1})
        else:
            wanted = None
        out: list[dict[str, Any]] = []
        i = 0
        for _ts, line in self._iter_lines_sync(conn, start, end, clamp=False):
            if needle is not None and needle not in line:
                continue
            if wanted is None or i in wanted:
                try:
                    f = json.loads(line)
                except ValueError:
                    f = None
                one = _one(f) if isinstance(f, dict) else None
                if one is not None:
                    out.append(one)
            i += 1
        for f in extra:
            if wanted is None or i in wanted:
                out.append(_one(f))
            i += 1
        return out, n

    async def async_dwell(self, start_ts: float, end_ts: float, tz_name: str) -> dict[str, Any]:
        """Insights' time-in-room, streamed over the rows off the loop
        (it ran on HA's event loop over the whole in-memory week)."""
        from .dwell_analytics import compute_dwell_stats  # noqa: PLC0415
        async with self._io_lock:
            extra = list(self._pending)
            return await self._async_read(
                lambda conn: compute_dwell_stats(self._iter_frames_sync(conn, start_ts, end_ts, extra),
                                                 tz_name=tz_name, presorted=True))

    async def async_day_summary(self, start_ts: float, end_ts: float,
                                guests: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Yesterday at home's figures for [start_ts, end_ts) (day_summary),
        streamed over the rows off the loop as Insights is: every frame,
        unthinned, from the frames Traceback replays for that window."""
        read_end = min(time.time(), end_ts + COMING_GAP_S)
        async with self._io_lock:
            extra = list(self._pending)
            return await self._async_read(
                lambda conn: day_summary(self._iter_frames_sync(conn, start_ts - COMING_GAP_S, read_end, extra),
                                         start_ts, end_ts, read_end, guests))

    async def async_recorded_before(self, ts: float) -> bool:
        """Whether Traceback holds a frame from before `ts`: it was recording
        then, so a time with nobody in its frames had nobody home (no frame is
        written while no one is in), not a PadSpan that was not running yet."""
        def _first(conn: sqlite3.Connection) -> float | None:
            for segment in self._segments(conn, time.time() - MAX_AGE_S, ts):
                row = conn.execute("SELECT ts FROM traceback_frames WHERE segment = ? AND ts IS NOT NULL ORDER BY ord LIMIT 1",
                                   (segment,)).fetchone()
                if row is not None:
                    return row[0]
            return None
        async with self._io_lock:
            first = await self._async_read(_first)
        return first is not None and first < ts

    async def _async_index(self) -> OrderedDict[str, dict[str, Any]]:
        async with self._io_lock:
            if self._keys is None:
                await self._async_read(self._build_index_sync)
                for f in self._pending:
                    self._index_frame(self._keys, f)
            return self._keys

    async def async_get_object_keys(self) -> list[dict[str, str]]:
        """Every object in the week's history with its latest label/kind,
        most recently seen first."""
        keys = await self._async_index()
        cutoff = time.time() - MAX_AGE_S
        out = []
        for k in reversed(keys):
            v = keys[k]
            if v.get("ts", 0) <= cutoff:
                continue
            out.append({"key": v["key"], "name": v["name"], "kind": v["kind"]})
            if len(out) > 500:
                break
        return out

    async def async_get_time_range(self) -> dict[str, float]:
        """The earliest and latest timestamp held, and how many frames."""
        await self._async_index()
        cutoff = time.time() - MAX_AGE_S
        firsts = [t for t in self._file_first.values() if t]
        count = sum(self._file_counts.values()) + len(self._pending)
        if not count:
            return {"start": 0, "end": 0, "count": 0}
        if firsts:
            start = max(min(firsts), cutoff)
        else:
            start = self._pending[0].get("ts", 0) if self._pending else 0
        # The newest frame anyone is in: memory holds only ten minutes, and
        # with nobody home in them the end fell back to the start, so a
        # filtered replay's auto-expand searched an empty range.
        end = max((v.get("ts", 0) for v in self._keys.values()), default=start)
        return {"start": start, "end": end, "count": count}

    def _prune(self) -> None:
        cutoff = time.time() - MEM_WINDOW_S
        if self.frames and self.frames[0].get("ts", 0) <= cutoff:
            self.frames = [f for f in self.frames if f.get("ts", 0) > cutoff]


# ── Yesterday at home (presence_coordinator.async_send_yesterday_home) ──────
# The morning message's figures, read from the same frames Traceback replays
# for that day, so the two always agree. Off by default (settings
# yesterday_home_enabled); nothing here runs while it is off.

# Out of Traceback for longer than this between two sightings is a "left" and
# a "back": a phone in a dead corner, or room unknown for a few minutes, is
# not someone going out.
COMING_GAP_S = 900.0


def _merge(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def empty_spans(occupied: list[tuple[float, float]], start: float, end: float) -> list[tuple[float, float]]:
    """The stretches of [start, end] outside every occupied span."""
    out, at = [], start
    for s, e in _merge([(max(s, start), min(e, end)) for s, e in occupied if e >= start and s <= end]):
        if s > at:
            out.append((at, s))
        at = max(at, e)
    if at < end:
        out.append((at, end))
    return out


def day_summary(frames: Iterator[dict[str, Any]] | list[dict[str, Any]], start: float, end: float,
                read_end: float, guests: list[dict[str, Any]] | None = None,
                gap_s: float = COMING_GAP_S) -> dict[str, Any]:
    """One day of Traceback, as the morning message tells it. Pure.

    frames: Traceback's frames in time order from start - gap_s to read_end
      (at most end + gap_s): the gap before the day says who was already in
      at midnight, the gap after it whether a last sighting was a leaving.
    guests: the stays that ran that day, [{id, pid, keys, label, name, start,
      end}]: a lent tag's comings and goings during a stay are that guest's;
      a guest tag is never in the people line.

    Returns:
      people: [{name, events: [(kind, ts)]}], kind "left" or "back";
        everything Traceback names (its "n"), one entry per device (its
        padspan id, else its key), in order of the first event.
      guests: [{name, tag, events: [(kind, ts)]}], kind "arrived" or "left".
      occupied: {room: [(from, to)]}: someone (anything Traceback holds, as
        Insights counts occupancy) in the room, from one sighting to the next
        when they are at most dwell_analytics.MAX_DWELL_GAP_S apart.
      frames: how many frames fall inside the day.
    """
    from .dwell_analytics import MAX_DWELL_GAP_S  # noqa: PLC0415
    stays = [(str(g.get("pid") or ""), {str(k) for k in (g.get("keys") or []) if k}, g) for g in (guests or [])]

    def _stays_of(o: dict[str, Any]) -> list[dict[str, Any]]:
        return [g for pid, keys, g in stays if (pid and o.get("pid") == pid) or o.get("k") in keys]

    names: dict[str, str] = {}
    last_seen: dict[str, float] = {}
    tag_stays: dict[str, list[dict[str, Any]]] = {}
    people_ev: dict[str, list[tuple[str, float]]] = {}
    guest_ev: dict[int, list[tuple[str, float]]] = {}
    last_room: dict[str, tuple[str, float]] = {}
    occupied: dict[str, list[tuple[float, float]]] = {}
    in_day = 0

    def _event(ident: str, kind: str, ts: float) -> None:
        if not (start <= ts < end):
            return
        if ident not in tag_stays:
            people_ev.setdefault(ident, []).append((kind, ts))
            return
        for g in tag_stays[ident]:   # a guest tag: the stay running then, if any
            if float(g.get("start") or 0) <= ts <= float(g.get("end") or float("inf")):
                guest_ev.setdefault(id(g), []).append(("arrived" if kind == "back" else kind, ts))
                return

    for f in frames:
        ts = f.get("ts")
        if not isinstance(ts, (int, float)) or ts > read_end:
            continue
        if start <= ts < end:
            in_day += 1
        seen_now: set[str] = set()
        for o in f.get("o", []):
            key = o.get("k")
            if not key:
                continue
            # Rooms: every object, as Insights counts occupancy.
            room = o.get("r")
            if room:
                prev = last_room.get(key)
                if prev is not None and 0 < ts - prev[1] <= MAX_DWELL_GAP_S:
                    occupied.setdefault(prev[0], []).append((prev[1], ts))
                occupied.setdefault(room, []).append((ts, ts))
                last_room[key] = (room, ts)
            # Comings and goings: named devices and guest tags, one per padspan id.
            ident = str(o.get("pid") or key)
            if ident in seen_now:
                continue
            mine = _stays_of(o)
            if not o.get("n") and not mine:
                continue
            seen_now.add(ident)
            if mine:
                tag_stays[ident] = mine
            names[ident] = str(o.get("n") or names.get(ident) or key)
            before = last_seen.get(ident)
            if before is None:
                if ts >= start:
                    _event(ident, "back", ts)
            elif ts - before > gap_s:
                _event(ident, "left", before)
                _event(ident, "back", ts)
            last_seen[ident] = ts
    for ident, before in last_seen.items():
        if read_end - before > gap_s:
            _event(ident, "left", before)

    people = [{"name": names[i], "events": sorted(ev, key=lambda e: e[1])}
              for i, ev in sorted(people_ev.items(), key=lambda kv: min(t for _k, t in kv[1]))]
    guest_rows = []
    for _pid, _keys, g in stays:
        ev = guest_ev.get(id(g))
        if ev:
            guest_rows.append({"name": str(g.get("name") or ""), "tag": str(g.get("label") or ""),
                               "events": sorted(ev, key=lambda e: e[1])})
    guest_rows.sort(key=lambda r: r["events"][0][1])
    return {"people": people, "guests": guest_rows,
            "occupied": {r: _merge(sp) for r, sp in occupied.items()}, "frames": in_day}
