# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The file of one capture: its name, its identity and its tables (storage/capture.sql, docs/04_DATABASE.md, 4.4.5)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import database_file
from .connection import connect, transaction

FOLDER = "captures"
SCRIPT = Path(__file__).with_name("capture.sql")
# The form that `capture.sql` creates has this version.
FORM_VERSION = 1
# The four bytes `PdCp` in the file's head. They say that the file is a capture of PadSpan.
APPLICATION_ID = 0x50644370


def capture_path(data_dir: Path, start_ms: int) -> Path:
    """The file of a capture, by the time of its start. Two captures never start in one second, because only one runs."""
    time = datetime.fromtimestamp(start_ms // 1000, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return data_dir / FOLDER / f"capture-{time}.db"


def write_capture(path: Path, fill: Callable[[sqlite3.Connection], None]) -> None:
    """Creates a whole capture file in one transaction. It replaces a file with the same name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = database_file.new_part(path)
    with closing(connect(part, create=True)) as db:
        with transaction(db):
            db.executescript(SCRIPT.read_text(encoding="utf-8"))
            db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            db.execute(f"PRAGMA user_version = {FORM_VERSION}")
            fill(db)
        database_file.full_check(db)
    database_file.finish_part(part, path)
