# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's acts, writes and undos in a short form, for each test about the configuration changes.

The engine's own functions run. Here each one has made-up authors and a time that the test need not name.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager

from padspan_engine.storage import configuration_changes
from padspan_engine.storage import undo as engine_undo
from padspan_engine.storage.configuration_changes import Author
from schema_db import SCHEMA

# The authors by their `id`. `schema_db` creates the first one.
AUTHORS = {1: Author("user", "made-up-user"), 2: Author("engine"), 3: Author("user", "other-made-up-user")}


def lists() -> dict[str, list[str]]:
    """The three lists of tables in the comment of part 1, by the first words of each list."""
    part = (
        SCHEMA.read_text(encoding="utf-8")
        .partition("-- Each table of the database is in one of three lists:")[2]
        .partition("CREATE TABLE")[0]
    )
    found: dict[str, list[str]] = {}
    for line in part.splitlines():
        if start := re.match(r"--   (needs an act|recorded with an act|never recorded)", line):
            tables = found.setdefault(start[1], [])
        elif re.fullmatch(r"--     [a-z0-9_ ]+", line):
            tables += line[2:].split()
    return found


@contextmanager
def write(db: sqlite3.Connection, *, author: int, now: int):
    """A write that is not an act, such as one of the engine's own."""
    with configuration_changes.write(db, AUTHORS[author], now) as opened:
        yield opened


@contextmanager
def act(db: sqlite3.Connection, word: str, *, first: int | None = None, author: int = 1, now: int = 1):
    """One act in one transaction. It gives the act's key."""
    with configuration_changes.act(db, word, AUTHORS[author], now, first_act_id=first) as opened:
        yield opened.act_id


def undo(db: sqlite3.Connection, acts: list[int], *, author: int = 1, now: int = 1) -> list[tuple[str, str, str]]:
    """Undo these acts. Give the table, the key and the reason of each row that is not as it was before."""
    return [(row.table, row.row_key, row.reason) for row in engine_undo.undo(db, acts, AUTHORS[author], now)]


def undo_to(db: sqlite3.Connection, number: int) -> list[tuple[str, str, str]]:
    """Undo each act after this one."""
    return undo(db, engine_undo.acts_after(db, number))
