# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The legacy data that is a folder of files and no store (CONVERSION_PLAN.md, section 8).

    .storage/padspan_ha.traceback_segments/YYYYMMDD.jsonl   the Traceback history, one frame for each line
    .storage/padspan_ha.capture_sessions/<file>             the capture sessions, one file for each session

The Traceback frames become rows of the table `traceback_frames`. The
engine's Traceback store reads and writes that table, and it keeps a day for a
week by the legacy rule (traceback_store.py). The capture sessions stay files:
the importer copies each one into the engine's data folder. Each file follows the rule of the table
`imports`, as a store does, and no original changes.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path

from .importer import CHANGED, FAILED, IMPORTED, UNCHANGED, Outcome

TRACEBACK_FOLDER = "padspan_ha.traceback_segments"
CAPTURE_FOLDER = "padspan_ha.capture_sessions"
CAPTURE_TARGET = "captures"


def _known_hash(conn: sqlite3.Connection, name: str) -> str | None:
    row = conn.execute("SELECT sha256 FROM imports WHERE name = ?", (name,)).fetchone()
    return row[0] if row else None


def _record(conn: sqlite3.Connection, name: str, raw: bytes, digest: str, result: str) -> None:
    conn.execute("INSERT INTO imports (name, sha256, size, store_version, imported_at, result) VALUES (?, ?, ?, ?, ?, ?)",
                 (name, digest, len(raw), "file", time.time(), result))


def _frame_time(line: str) -> float | None:
    """The `ts` of one frame's line, or None for a line that is no frame."""
    try:
        frame = json.loads(line)
    except ValueError:
        return None
    ts = frame.get("ts") if isinstance(frame, dict) else None
    return float(ts) if isinstance(ts, (int, float)) and not isinstance(ts, bool) else None


def import_traceback_segments(conn: sqlite3.Connection, storage_dir: Path) -> list[Outcome]:
    """Imports each daily segment file once. A line that is no frame is left out, and the outcome counts it."""
    outcomes: list[Outcome] = []
    folder = storage_dir / TRACEBACK_FOLDER
    for path in sorted(folder.glob("*.jsonl")) if folder.is_dir() else []:
        name = f"{TRACEBACK_FOLDER}/{path.name}"
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        known = _known_hash(conn, name)
        if known is not None:
            outcomes.append(Outcome(name, UNCHANGED if known == digest else CHANGED))
            continue
        try:
            lines = [line for line in raw.decode("utf-8").splitlines() if line.strip()]
        except UnicodeDecodeError:
            outcomes.append(Outcome(name, FAILED, "the file is no UTF-8 text"))
            continue
        frames = [(ts, line) for ts, line in ((_frame_time(line), line) for line in lines) if ts is not None]
        notes = [f"{len(lines) - len(frames)} lines that are no frame"] if len(frames) < len(lines) else []
        with conn:
            held = conn.execute("SELECT ts, doc FROM traceback_frames WHERE segment = ? ORDER BY ord", (path.stem,)).fetchall()
            if held:
                # The engine's Traceback store wrote rows of this day before the importer met the day's file. The
                # file's frames join the day by their time, as a restore's frames do in the store: a row that the
                # day holds wins, and the day's rows are written again in time order from the place 0.
                merged = {ts: doc for ts, doc in held if ts is not None}
                for ts, line in frames:
                    merged.setdefault(ts, line)
                frames = [(ts, merged[ts]) for ts in sorted(merged)]
                conn.execute("DELETE FROM traceback_frames WHERE segment = ?", (path.stem,))
                notes.append(f"joined {len(held)} rows that the day held, by time")
            conn.executemany("INSERT INTO traceback_frames (segment, ord, ts, doc) VALUES (?, ?, ?, ?)",
                             [(path.stem, place, ts, line) for place, (ts, line) in enumerate(frames)])
            _record(conn, name, raw, digest, IMPORTED)
        outcomes.append(Outcome(name, IMPORTED, "; ".join(notes)))
    return outcomes


def export_traceback_segment(conn: sqlite3.Connection, segment: str) -> list[dict]:
    """The frames of one day's segment, in their order."""
    rows = conn.execute("SELECT doc FROM traceback_frames WHERE segment = ? ORDER BY ord", (segment,)).fetchall()
    return [json.loads(doc) for (doc,) in rows]


def copy_capture_sessions(conn: sqlite3.Connection, storage_dir: Path, data_dir: Path) -> list[Outcome]:
    """Copies each capture session file into `<data_dir>/captures/` once. The original stays in place."""
    outcomes: list[Outcome] = []
    folder = storage_dir / CAPTURE_FOLDER
    for path in sorted(p for p in folder.iterdir() if p.is_file()) if folder.is_dir() else []:
        name = f"{CAPTURE_FOLDER}/{path.name}"
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        known = _known_hash(conn, name)
        if known is not None:
            outcomes.append(Outcome(name, UNCHANGED if known == digest else CHANGED))
            continue
        target = data_dir / CAPTURE_TARGET
        target.mkdir(parents=True, exist_ok=True)
        (target / path.name).write_bytes(raw)
        with conn:
            _record(conn, name, raw, digest, IMPORTED)
        outcomes.append(Outcome(name, IMPORTED))
    return outcomes
