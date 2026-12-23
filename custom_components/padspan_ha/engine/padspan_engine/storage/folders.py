# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The legacy data that is a folder of files and no store (CONVERSION_PLAN.md, section 8).

    .storage/padspan_ha.traceback_segments/YYYYMMDD.jsonl   the Traceback history, one frame for each line
    .storage/padspan_ha.capture_sessions/<file>             the capture sessions, one file for each session

The Traceback frames become rows of the table `traceback_frames`, with
retention by time. The capture sessions stay files: the importer copies each
one into the engine's data folder. Each file follows the rule of the table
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
TRACEBACK_KEEP_S = 7 * 86400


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
        skipped = 0
        with conn:
            place = 0
            for line in lines:
                ts = _frame_time(line)
                if ts is None:
                    skipped += 1
                    continue
                conn.execute("INSERT INTO traceback_frames (segment, ord, ts, doc) VALUES (?, ?, ?, ?)", (path.stem, place, ts, line))
                place += 1
            _record(conn, name, raw, digest, IMPORTED)
        outcomes.append(Outcome(name, IMPORTED, f"{skipped} lines that are no frame" if skipped else ""))
    return outcomes


def export_traceback_segment(conn: sqlite3.Connection, segment: str) -> list[dict]:
    """The frames of one day's segment, in their order."""
    rows = conn.execute("SELECT doc FROM traceback_frames WHERE segment = ? ORDER BY ord", (segment,)).fetchall()
    return [json.loads(doc) for (doc,) in rows]


def prune_traceback(conn: sqlite3.Connection, now: float, keep_s: float = TRACEBACK_KEEP_S) -> int:
    """Removes each frame that is older than the retention time, and gives the count."""
    with conn:
        return conn.execute("DELETE FROM traceback_frames WHERE ts < ?", (now - keep_s,)).rowcount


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
